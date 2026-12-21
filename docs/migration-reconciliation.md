# Vollabgleich der Mitarbeiterstammdaten und Abwesenheiten

Der CLI-Befehl prüft alle Zeilen aus `employees_master.csv` und `absences_candidates.csv` gegen einen schreibgeschützten SQLite-Snapshot. Er vergleicht die aktuellen Tageszeilen mit der ursprünglichen Importprovenienz und meldet manuelle Änderungen und Löschungen als Konflikte. Mehrtägige Einträge sind in der bestehenden Datenbank als einzelne Kalendertage gespeichert. Ein Mitarbeiter kann deshalb auch dann in der historischen Planung erscheinen, wenn ein Austritt im Quellenmaterial vermerkt ist.

`master.csv` und `prior_import_reconciliation.csv` dienen der Gegenprüfung. `identity_review.csv` und `review_groups.csv` liefern den Stand der offenen Entscheidungen. Das Vorhandensein einer ausgefüllten Entscheidungsspalte allein ist keine Importfreigabe. Die Quellaudits können separat auf ihrem freigegebenen Speicher eingesehen werden.

## Masterdaten in der lokalen Webapp ansehen

Setze in der Git-ignorierten `AP-Backend/.env` die Variable `LOCAL_MASTER_SOURCE_DIR` auf den absoluten Pfad zum CSV-Ordner und starte das Backend lokal neu. Unter **Demo · Standortübergreifende Leitung** erscheint **Masterbestand**. Die Übersicht zeigt Stammdaten, alle gelieferten Tageskandidaten mit Originalstatus sowie Markierungen ohne Personenzuordnung. Die Ansicht liest die CSV-Dateien beim Öffnen und verwendet dafür einen lokalen, schreibgeschützten API-Endpunkt. Die reguläre Planung verwendet ihre SQLite-Datenbank.

## Probelauf

In PowerShell ab dem Repository-Stamm. Wähle für den Detailbericht einen neuen Ordner ausserhalb des Git-Repositorys, der nur berechtigten Personen zugänglich ist. Der Befehl legt den Ordner an, falls sein Elternordner besteht.

```powershell
Set-Location AP-Backend
$migrationSource = Read-Host 'Ordner mit den sechs CSV-Dateien des Masterbestands'
$reportTarget = Read-Host 'Neuer geschützter Berichtsordner ausserhalb des Repositorys'
.\.venv\Scripts\python.exe -m app.reconcile_migration --source-dir "$migrationSource" --database .\.data\planning-master.sqlite3 --report-dir "$reportTarget"
```

`employees.csv` enthält den Vergleich je Personalnummer und die wichtigsten Summen pro Person. `missing` bezeichnet eine fehlende Person mit einem in der Datenbank bekannten Standort-Abteilungs-Paar. `unresolved_scope` bezeichnet eine fehlende oder widersprüchliche Standort-Abteilungs-Zuordnung ohne eindeutigen gültigen Bereich. `different` weist abweichende Stammdaten aus. Bei vorhandenen Personen zeigt der Bericht die stabile DB-ID.

`absences.csv` enthält den Zustand je Kandidat, den Grund, die vorhandene Revision und die Quellreferenz. `present_equivalent` bestätigt einen aktuell sichtbaren, fachlich gleichwertigen Planungsdatensatz. `active_db_day=0` zählt alle Kandidaten ohne aktiven Tag, auch solche mit fehlender Person, zurückgestelltem Typ oder geschützter Löschung. Ein fehlender Tag ist für sich allein keine Freigabe. `absence_totals.csv` gruppiert die Vergleichszahlen nach Standort, Jahr, Kürzel und Zustand. `database_only_days.csv` zeigt Planungstage ausserhalb des gelieferten Kandidatenbestands, einschliesslich Löschmarkierungen. `unresolved_source_marks.csv` erhält nicht zuordenbare Quellmarkierungen ohne Personenzuordnung.

Die Konsole meldet Anzahlen. Die CSV-Berichte bleiben in dem geschützten Ordner. Wähle bei einem Excel-Import der Berichte für Personalnummern und IDs den Spaltentyp Text, damit führende Nullen erhalten bleiben.

## Freigabe eines späteren Nachimports

Entscheide zuerst je fehlender Person über die Zuordnung und die tatsächliche Aufnahme in die Planung. Die aktuelle Mitarbeiterliste kann bei bekanntem Standort eine leere Abteilung führen. Die Person erscheint in der Planung, erhält über eine leere Abteilung aber keinen Bearbeitungsbereich. [Stammdatenimport](master-data-import.md)

Für die Tageskandidaten braucht es eine Freigabe der konkreten Zeilen, des Typs, der Dauer und des Genehmigungsstatus. Die Historie früherer Importe liefert den Status für deren Vergleich. Eine frühere Freigabe gilt nicht automatisch für zusätzliche Quellzeilen. Nach einem späteren, genehmigten Nachimport wird derselbe Probelauf in einen neuen Berichtsordner geschrieben und mit der freigegebenen Auswahl verglichen.

Vor einem Nachimport ist ein frisches SQLite-Backup erforderlich. Für eine Wiederherstellung starte die Anwendung mit einer separaten Kopie der geprüften Sicherungsdatei und setze `PLANNING_DATABASE_PATH` auf diese Kopie. Der aktive Datenbankstand bleibt dadurch für die Analyse erhalten. Die bestehenden Importbefehle mit Backup-Prüfung sind separat dokumentiert. [Historischer Abwesenheitsimport](absence-import.md)
