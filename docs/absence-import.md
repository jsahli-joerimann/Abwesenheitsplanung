# Historische Abwesenheiten importieren

## Finales Excel für das Jahr 2026

`app.import_final_absences` liest das Blatt **Absenzen final** aus `Absenzen_2026_FINAL.xlsx`. Prüfprotokoll, offene Pensumsfälle und Namensabgleich bleiben Quellnachweise. Personenbezogene Zeilen werden über die neue Personalnummer zugeordnet. Standortweite Feiertage und Ferien werden einmal pro Standort und Datum gespeichert. In der Matrix kennzeichnet `*` diese Einträge als standortweit. Personenbezogene Einträge können auf demselben Tag separat erscheinen.

Die finalen Status werden auf die vorhandenen Kürzel abgebildet. `HF` übernimmt den im Excel ausdrücklich angegebenen halben Ferientag. Standortweite Feiertage zählen in der Auswertung nicht zum Soll. Standortweite Ferien reduzieren die Verfügbarkeit, werden aber nicht als persönliche Ferienbuchungen gezählt.

In PowerShell in `AP-Backend` sind dies die Befehle für Probelauf, Apply und Kontrolle. Der Apply schreibt alle Tage gemeinsam und erstellt vorher ein SQLite-Backup. Wähle für einen neuen Importlauf einen freien Namen für das Backup.

```powershell
$absenceWorkbook = '.\data-migration\Absenzen_2026_FINAL.xlsx'
$planningTarget = '.\.data\planning-master.sqlite3'
$backupTarget = '.\.data\planning-master-before-final-2026.sqlite3'
.\.venv\Scripts\python.exe -m app.import_final_absences --workbook "$absenceWorkbook" --database "$planningTarget" --dry-run
.\.venv\Scripts\python.exe -m app.import_final_absences --workbook "$absenceWorkbook" --database "$planningTarget" --apply --backup "$backupTarget"
.\.venv\Scripts\python.exe -m app.import_final_absences --workbook "$absenceWorkbook" --database "$planningTarget" --dry-run
```

## Historische Tagesimporte aus CSV

Der Import ergänzt eine bereits initialisierte SQLite-Planung mit Mitarbeiterstammdaten. Er ordnet `employee_number` exakt der bestehenden Personalnummer und `location_code` dem aktuellen Standort zu. Pro CSV-Zeile übernimmt er genau einen Kalendertag im Planungszeitraum 2026 bis 2027. Markierte Wochenend- und Feiertage werden wie andere markierte Kalendertage übernommen. Die Quelldatei `absences.csv` bleibt auf dem freigegebenen Speicher.

| Quelle | Zuordnung |
|---|---|
| `F` mit `APPROVED` | `F` |
| `PF` mit `PENDING` | `PF` |
| `UA`, `UK`, `KS` mit `NOT_SPECIFIED` | Dasselbe Kürzel |
| WAL `F` mit `LEGACY_REGULAR` | `F` mit `--wal-regular-as-f` nach fachlicher Bestätigung |
| BON `F` mit `NOT_SPECIFIED` | `F` oder `PF` mit `--bon-vacation F` oder `--bon-vacation PF` nach fachlicher Bestätigung |

Die Planungsmatrix zeigt `F` als genehmigte Ferien. Die Originalwerte, die Quelldatei, das Blatt und die Zelle bleiben intern im Importprotokoll erhalten. Unbekannte Kürzel und Status, Einträge mit unklarer Dauer sowie nicht zuordenbare Personen werden zur Prüfung gemeldet. Der Tagesimport löst keine Zeiterfassungsexporte oder Benachrichtigungen aus.

## Probelauf, Auswahl und Backup

Die Beispiele verwenden PowerShell ab dem Repository-Stamm und die freigegebene lokale SQLite-Datei. Verwende für die Auswahl und das Backup jeweils einen neuen Dateinamen auf dem geschützten Speicher. Der erste Probelauf zeigt die Fälle, für die noch eine fachliche Entscheidung fehlt.

```powershell
Set-Location AP-Backend
$absenceSource = Read-Host 'Absoluter Pfad zur freigegebenen absences.csv'
$planningTarget = (Resolve-Path -LiteralPath '.data/planning-master.sqlite3').Path
$selectionFile = Read-Host 'Neuer absoluter Pfad für die JSON-Auswahl'
$backupFile = Read-Host 'Neuer absoluter Pfad für das SQLite-Backup'
.\.venv\Scripts\python.exe -m app.import_absences --source "$absenceSource" --database "$planningTarget" --dry-run
```

Das folgende Beispiel setzt die bestätigte Abbildung auf `F` für WAL und BON voraus. Lasse die jeweilige Option weg, solange die Entscheidung offen ist. Die mit `--selection-out` erstellte Datei enthält die Zeilennummern der gültigen Kandidaten und bindet die Auswahl an CSV, Zieldatenbank und Abbildungsoptionen. Entferne aus `lines` alle gültigen Zeilen, für die keine Freigabe vorliegt.

```powershell
$mapping = @('--wal-regular-as-f', '--bon-vacation', 'F')
.\.venv\Scripts\python.exe -m app.import_absences --source "$absenceSource" --database "$planningTarget" --dry-run @mapping --selection-out "$selectionFile"
```

Bestätige die Auswahl mit `--confirm-approved` erst nach ihrer Freigabe. Der Apply prüft Quelle und Ziel erneut. Eine belegte, manuell gelöschte oder inzwischen korrigierte Zelle wird beim Import geschützt. Der Import legt das Backup unmittelbar vor dem Schreiben an und speichert Planung, Herkunft und Historie gemeinsam in einer Transaktion.

```powershell
.\.venv\Scripts\python.exe -m app.import_absences --source "$absenceSource" --database "$planningTarget" --apply @mapping --selection "$selectionFile" --backup "$backupFile" --confirm-approved
.\.venv\Scripts\python.exe -m app.import_absences --source "$absenceSource" --database "$planningTarget" --dry-run @mapping
```

Der Apply kontrolliert die geschriebenen Planungstage und Audit-Einträge gegen die freigegebene Auswahl und meldet die Anzahlen pro Standort, Jahr und Zielkürzel. Bei unveränderter Wiederholung erkennt der Import bereits übernommene Zeilen. Lade mit einem berechtigten Konto die Kalender 2026 und 2027 und prüfe die Einträge sowie die Quelle **Excel-Import** in der Historie. Die Historie zeigt den tatsächlichen Importzeitpunkt und das ursprüngliche Abwesenheitsdatum.
