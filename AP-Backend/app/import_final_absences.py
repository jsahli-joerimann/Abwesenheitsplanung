import argparse
import hashlib
import io
import json
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .directory import has_master_directory
from .import_absences import (
    Candidate, ImportRejected, Mappings, Source, backup_database, build_plan, report, save_entries, verify_entries,
)


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RELATIONSHIPS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FINAL_SHEET = "Absenzen final"
STATUS = {
    "Genehmigte Ferien": ("F", "APPROVED", "FULL_DAY", "1"),
    "Provisorische Ferien": ("PF", "PENDING", "FULL_DAY", "1"),
    "Halber Ferientag": ("HF", "APPROVED", "HALF_DAY", "0.5"),
    "Krankheit / Unfall": ("UK", "NOT_SPECIFIED", "FULL_DAY", "1"),
    "Kurzs / Schulung": ("KS", "NOT_SPECIFIED", "FULL_DAY", "1"),
    "Kurs / Schulung": ("KS", "NOT_SPECIFIED", "FULL_DAY", "1"),
    "Überzeitabbau": ("UA", "NOT_SPECIFIED", "FULL_DAY", "1"),
    "Feiertag": ("FT", "NOT_SPECIFIED", "FULL_DAY", "1"),
}
REQUIRED = {
    "Datum", "Neue Personalnummer", "Standort", "Status", "Tage", "Geltungsbereich", "Kalenderstandort",
    "Quelldatei", "Reiter", "Zelle", "Originaleintrag",
}


@dataclass(frozen=True)
class FinalWorkbook:
    personal: Source
    sites: list[Candidate]


def worksheet(archive: ZipFile) -> ElementTree.Element:
    book = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    sheets = [sheet for sheet in book.findall(f"{MAIN}sheets/{MAIN}sheet") if sheet.get("name") == FINAL_SHEET]
    if len(sheets) != 1:
        raise ImportRejected("The workbook must contain the Absenzen final sheet exactly once.")
    relationship_id = sheets[0].get(f"{RELATIONSHIPS}id")
    relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    relationship = next((item for item in relationships if item.get("Id") == relationship_id), None)
    if relationship is None or relationship.get("TargetMode") == "External":
        raise ImportRejected("The final sheet must be stored in the workbook.")
    target = relationship.get("Target", "")
    path = PurePosixPath(target.lstrip("/")) if target.startswith("/") else PurePosixPath("xl", target)
    if path.parent != PurePosixPath("xl/worksheets"):
        raise ImportRejected("The final worksheet path is invalid.")
    return ElementTree.fromstring(archive.read(str(path)))


def cell_values(row: ElementTree.Element, shared: list[str]) -> dict[str, str]:
    values = {}
    for cell in row.findall(f"{MAIN}c"):
        coordinate = re.fullmatch(r"([A-Z]+)[1-9][0-9]*", cell.get("r", ""))
        if coordinate is None or cell.find(f"{MAIN}f") is not None:
            raise ImportRejected("The final sheet contains a formula or invalid cell coordinate.")
        value = cell.findtext(f"{MAIN}v", "")
        if cell.get("t") == "s":
            value = shared[int(value)]
        elif cell.get("t") == "inlineStr":
            value = "".join(part.text or "" for part in cell.iter(f"{MAIN}t"))
        values[coordinate[1]] = value.strip()
    return values


def read_workbook(path: Path) -> FinalWorkbook:
    if path.suffix.lower() != ".xlsx":
        raise ImportRejected("Use the final .xlsx workbook.")
    content = path.read_bytes()
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = ["".join(t.text or "" for t in item.iter(f"{MAIN}t")) for item in strings]
            sheet = worksheet(archive)
        rows = iter(sheet.findall(f"{MAIN}sheetData/{MAIN}row"))
        first = next(rows, None)
        headers = {} if first is None else cell_values(first, shared)
        if len(set(headers.values())) != len(headers) or not REQUIRED <= set(headers.values()):
            raise ImportRejected("Absenzen final does not have the expected columns.")
        personal = []
        sites = []
        for row in rows:
            line = int(row.get("r", ""))
            cells = cell_values(row, shared)
            if not any(cells.values()):
                continue
            data = {name: cells.get(column, "") for column, name in headers.items()}
            scope, number, site = data["Geltungsbereich"], data["Neue Personalnummer"], data["Standort"]
            day, status = data["Datum"], data["Status"]
            provenance = tuple(data[field] for field in ("Quelldatei", "Reiter", "Zelle", "Originaleintrag"))
            definition = STATUS.get(status)
            if (definition is None or not site or not all(provenance[:3])
                    or not re.fullmatch(r"2026-\d{2}-\d{2}", day) or date.fromisoformat(day).isoformat() != day):
                raise ImportRejected(f"Absenzen final:{line}: unsupported status, date or provenance.")
            code, approval, duration, days = definition
            if data["Tage"] != days:
                raise ImportRejected(f"Absenzen final:{line}: duration does not match its status.")
            if scope == "Mitarbeiter" and number:
                key = f"excel-2026:{number}:{day}"
                entries = personal
            elif scope == "Standort" and not number and site == data["Kalenderstandort"] and code in {"F", "FT"}:
                key = f"excel-2026:location:{site}:{day}"
                entries = sites
            else:
                raise ImportRejected(f"Absenzen final:{line}: invalid employee or location scope.")
            fields = (number, site, day, code, duration, approval, status, *provenance, key)
            digest = hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()
            entries.append(Candidate(line, *fields, digest))
        if not personal and not sites:
            raise ImportRejected("The final worksheet is empty.")
        return FinalWorkbook(Source(hashlib.sha256(content).hexdigest(), personal, []), sites)
    except ImportRejected:
        raise
    except (BadZipFile, ElementTree.ParseError, KeyError, IndexError, ValueError):
        raise ImportRejected("The final worksheet could not be read as the expected XLSX format.") from None


def plan_sites(db: sqlite3.Connection, candidates: list[Candidate]) -> tuple[list[tuple[str, ...]], int]:
    locations = dict(db.execute("SELECT code, id FROM planning_locations"))
    previous = {}
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'planning_site_absences'").fetchone():
        previous = {(site, day): fingerprint for site, day, fingerprint in db.execute(
            "SELECT location_id, day, fingerprint FROM planning_site_absences"
        )}
    planned = []
    seen = set()
    already = 0
    for candidate in candidates:
        location = locations.get(candidate.location_code)
        key = (location, candidate.day)
        if location is None or key in seen:
            raise ImportRejected(f"Absenzen final:{candidate.line}: unknown location or duplicate location day.")
        seen.add(key)
        if key in previous:
            if previous[key] != candidate.fingerprint:
                raise ImportRejected(f"Absenzen final:{candidate.line}: conflict with an existing location day.")
            already += 1
            continue
        planned.append((location, candidate.day, candidate.source_code, candidate.fingerprint, candidate.source_file,
                        candidate.source_sheet, candidate.source_cell, candidate.source_mark))
    return planned, already


def save_sites(db: sqlite3.Connection, entries: list[tuple[str, ...]]) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS planning_site_absences (
            location_id TEXT NOT NULL REFERENCES planning_locations(id), day TEXT NOT NULL,
            code TEXT NOT NULL CHECK (code IN ('F', 'FT')), fingerprint TEXT NOT NULL,
            source_file TEXT NOT NULL, source_sheet TEXT NOT NULL, source_cell TEXT NOT NULL, source_mark TEXT NOT NULL,
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (location_id, day)
        )
    """)
    db.executemany("""
        INSERT INTO planning_site_absences (location_id, day, code, fingerprint, source_file, source_sheet, source_cell, source_mark)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, entries)


def main() -> int:
    parser = argparse.ArgumentParser(description="Import the final 2026 XLSX into the local master planning database.")
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="validate without writing (default)")
    mode.add_argument("--apply", action="store_true", help="apply the complete final worksheet in one transaction")
    parser.add_argument("--backup", type=Path, help="new SQLite backup file for Apply")
    args = parser.parse_args()
    if args.apply and not args.backup:
        parser.error("--apply requires a new --backup path")

    try:
        source = read_workbook(args.workbook)
        target = args.database.resolve()
        mode = "rw" if args.apply else "ro"
        with closing(sqlite3.connect(f"{target.as_uri()}?mode={mode}", uri=True)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            if not has_master_directory(db):
                raise ImportRejected("Choose the local master planning database as the target.")
            plan = build_plan(db, source.personal, Mappings())
            report(plan)
            if any(status not in {"valid", "already_imported"} for status in plan.status.values()):
                raise ImportRejected("The final worksheet has personal conflicts or unsupported rows. No entries were written.")
            site_entries, site_already = plan_sites(db, source.sites)
            print(f"Location days: {len(site_entries)} new; {site_already} already imported")
            entries = list(plan.valid.values())
            if args.apply and (entries or site_entries):
                backup_database(target, args.backup)
                if entries:
                    save_entries(db, entries)
                    verify_entries(db, entries)
                if site_entries:
                    save_sites(db, site_entries)
        if args.apply:
            print(f"Imported personal days: {len(entries)}; location days: {len(site_entries)}")
    except ImportRejected as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("The workbook or database operation failed. No changes from this transaction were committed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
