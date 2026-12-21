# Initialer Import der Mitarbeiterstammdaten

## Import der Mitarbeiterliste mit Firmenangabe

Der Befehl `--employee-list` verarbeitet eine einzelne semikolongetrennte CSV in UTF-8 oder Windows-1252 mit den Spalten `Neue Personalnummer`, `Nachname`, `Vorname`, `Firma`, `Abteilung` und `Standort`. Die Personalnummer bleibt Text. Der Standortcode entspricht hier der Standortbezeichnung aus der Liste. Die Abteilungen werden pro Standort zugeordnet. Mitarbeitende ohne Abteilung bleiben in der ungefilterten Planung sowie bei passender Standort- und Firmenauswahl sichtbar.

In PowerShell in `AP-Backend` zeigen die folgenden Befehle den Probelauf, den Import und die Kontrolle für die lokale Planungsdatenbank.

```powershell
$employeeCsv = '.\data-migration\Mitarbeiter_Personalnummern_Firmen_bereinigt.CSV'
$planningTarget = '.\.data\planning-master.sqlite3'
.\.venv\Scripts\python.exe -m app.import_master_data --employee-list "$employeeCsv" --database "$planningTarget" --dry-run
.\.venv\Scripts\python.exe -m app.import_master_data --employee-list "$employeeCsv" --database "$planningTarget" --apply --hr-approved
.\.venv\Scripts\python.exe -m app.import_master_data --employee-list "$employeeCsv" --database "$planningTarget" --dry-run
```

## Import mit drei separaten CSV-Dateien

HR und die Standortverantwortlichen bestätigen die zum Import freigegebenen Personen, ihren Beschäftigungsstatus und ihre Abteilungen. Kläre vor der Freigabe die Standortbezeichnungen und die offenen Zuordnungen gemäss Migrationsbericht. Die 178 Kandidaten im Bericht sind der Stand der Vorbereitung.

Lege die drei freigegebenen Dateien `locations.csv`, `departments.csv` und `employees.csv` in einem gesicherten Ordner ausserhalb des Repositorys ab. Verwende UTF-8 mit oder ohne BOM, Komma als Trennzeichen und diese Kopfzeilen in der angegebenen Reihenfolge.

```text
location_code,name
department_code,location_code,name
employee_number,first_name,last_name,location_code,department_code
```

Jede referenzierte Abteilung und jeder referenzierte Standort muss im zugehörigen CSV stehen. Die Mitarbeitendenliste muss mindestens eine Datenzeile enthalten. Der Import behandelt Codes und Personalnummern als Text, berücksichtigt Gross- und Kleinschreibung und behält führende Nullen. Äussere Leerzeichen werden entfernt. Standortnamen sind eindeutig. Gleiche Abteilungsnamen sind an verschiedenen Standorten möglich. Die Prüflisten, die Gesamtliste und der Zuordnungsnachweis bleiben ausserhalb des Imports.

## Dry Run, Freigabe und Apply

Führe die Befehle in einer freigegebenen Umgebung mit PowerShell ab dem Repository-Stammordner aus. Gib auf Aufforderung den absoluten Pfad zum geschützten Ordner ein. Beim Erstimport ist `planning-master.sqlite3` ein neuer Dateiname.

```powershell
Set-Location AP-Backend
$importSource = Read-Host 'Absoluter Pfad zu den freigegebenen CSV-Dateien'
$planningTarget = Join-Path $importSource 'planning-master.sqlite3'
.\.venv\Scripts\python.exe -m app.import_master_data --source "$importSource" --database "$planningTarget" --dry-run
```

Der Dry Run meldet pro Tabelle die Anzahl neuer und bereits identisch vorhandener Zeilen. Bei Datenfehlern erscheinen Dateiname, Zeilennummer und Grund ohne Feldwerte. Ein Fehler stoppt den gesamten Import. Prüfe die Zahlen gegen die HR-Freigabe. Die bestehende Demo-Datenbank ist als Importziel gesperrt.

Wenn die Zieldatenbank bereits besteht, erstelle vor dem Apply ein SQLite-Backup. Der Befehl wählt einen neuen Dateinamen im selben geschützten Ordner.

```powershell
if (Test-Path -LiteralPath $planningTarget -PathType Leaf) {
    $backupTarget = Join-Path $importSource "planning-master-backup-$([guid]::NewGuid()).sqlite3"
    @'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

source, backup = (Path(arg).resolve() for arg in sys.argv[1:])
backup.touch(exist_ok=False)
with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as db:
    with closing(sqlite3.connect(backup)) as target:
        db.backup(target)
'@ | .\.venv\Scripts\python.exe - "$planningTarget" "$backupTarget"
}
```

Setze `--hr-approved` erst nach der Bestätigung durch HR.

```powershell
.\.venv\Scripts\python.exe -m app.import_master_data --source "$importSource" --database "$planningTarget" --apply --hr-approved
.\.venv\Scripts\python.exe -m app.import_master_data --source "$importSource" --database "$planningTarget" --dry-run
```

Der zweite Dry Run muss für alle Tabellen null neue Zeilen melden. Ein erfolgreicher Apply speichert neue Standorte, Abteilungen und Mitarbeitende zusammen mit ihrem technischen Audit-Eintrag in einer Transaktion. `master_data_imports` enthält Zeitpunkt, technische Identität `master_data_cli` und Anzahlen. `master_data_import_items` verknüpft die internen IDs der hinzugefügten Zeilen mit dem Importlauf. Bei unveränderter Wiederholung entstehen keine neuen Datensätze oder Audit-Einträge. Abweichende Zuordnungen, Namen oder Codes werden als Konflikt gemeldet und müssen fachlich geklärt werden.

## Planung mit der importierten Datenbank starten

Für die lokale Entra-DEV-Webapp setze `PLANNING_DATABASE_PATH` auf den absoluten Pfad der importierten SQLite-Datei. Die Einstellung gilt im Backend-Prozess oder in der Git-ignorierten `.env`. Starte das Backend nach dem Import im selben PowerShell-Terminal und weiterhin in `AP-Backend` auf Loopback.

```powershell
$env:PLANNING_DATABASE_PATH = $planningTarget
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --no-access-log
```

Starte Vite in einem zweiten Terminal gemäss README und melde dich auf [localhost:5175](http://localhost:5175/) mit einem in dieser Datenbank eingerichteten Entra-Konto an. Die Bearbeitung richtet sich nach den zugewiesenen Verantwortungsbereichen. Für ein lokales Leitungskonto kann die standortübergreifende Bearbeitung freigeschaltet werden. [Microsoft Entra ID vorbereiten](authentication.md#microsoft-entra-id-vorbereiten)

Nach einem Erstimport ist die Abwesenheitsplanung leer. Der bestehende Planungszeitraum bleibt aktiv. Für die Kapazitätsauswertung steht bis zur Einrichtung echter Standortkalender das bestehende Montag-bis-Freitag-Modell zur Verfügung.

## Technische Prüfung mit fiktiven Daten

```powershell
# In AP-Backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_import_master_data.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check

# In AP-Frontend
npm.cmd run build
```
