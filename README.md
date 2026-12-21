# Abwesenheitsplanung

**Stand:** 10.12.2026 · **Zielrelease:** v1.0\
**Status:** Lokale Webplanung mit SQLite-Speicherung, Historie, Kapazitätsauswertung und serverseitigen Testberechtigungen

## 1. Ausgangslage und Ziel

Die fünf Standorte der Joerimann Gruppe führen separate Excel-Abwesenheitslisten. Die Planung erfolgt dezentral; Dateisperren, unterschiedliche Formate und manuelle Doppelerfassung in der Zeiterfassung verursachen Aufwand. HR übernimmt heute relevante Abwesenheiten zusätzlich in TimeShepherd bzw. plus-time.

Die Abwesenheitsplanung soll die fünf Excel-Listen durch eine zentrale, webbasierte Planung von Abwesenheiten und Kapazitäten ersetzen. Die Oberfläche orientiert sich bewusst an der vertrauten Walenstadter Excel-Liste. Beekeeper wird der primäre Erfassungskanal für Abwesenheiten und die zugehörigen Genehmigungen. HR erhält einen kontrollierten Export für die Zeiterfassung.

**Leitprinzip:** Bewährte Bedienung erhalten, Daten zentralisieren, manuelle Arbeit reduzieren. Datenintegrität und Nachvollziehbarkeit haben Vorrang vor Automatisierung und Geschwindigkeit.

Nicht im Umfang: ein neues HR-Stammdatensystem, eine eigene allgemeine Genehmigungsplattform, Lohnabrechnung, detaillierte stundenbasierte Personalplanung oder eine weitere Excel-/VBA-Synchronisation als Ziellösung.

## 2. Zielprozess und Systemgrenzen

```mermaid
flowchart LR
    B[Beekeeper: Antrag und Entscheidung] --> I[Integrationsadapter]
    I --> S[Backend der Abwesenheitsplanung]
    W[Webanwendung: Planung und Korrekturen] <--> S
    S <--> D[(Zentrale Datenbank)]
    S --> N[E-Mail und In-App-Meldungen]
    S --> E[HR-Export]
    E --> H[HR: manueller Import und Bestätigung]
    H --> T[TimeShepherd / plus-time]
```

Beekeeper ist die primäre Quelle für Antrags- und Genehmigungsereignisse. Die Abwesenheitsplanung führt den verbindlichen Datenbestand, einschliesslich protokollierter manueller Korrekturen. Die Zeiterfassung bleibt ein eigenständiges System. Transportweg und tatsächliche Importmöglichkeiten sind noch zu verifizieren.

**Beispiel Ferienantrag:**

1. Der Mitarbeiter beantragt Ferien in Beekeeper. Beekeeper übermittelt den Antrag an die Abwesenheitsplanung.
2. Die Abwesenheitsplanung prüft Mitarbeiter, Zeitraum, Status und Überschneidungen. Bei Erfolg erscheinen provisorische Ferien (`PF`) zeitnah in der Planung.
3. Der Vorgesetzte erhält die Genehmigungsaufgabe in Beekeeper und prüft die Kapazität in der Abwesenheitsplanung. Die Bereitstellung der Planung vor der Entscheidung ist fachlich erforderlich. Die technische Kopplung ist offen.
4. Genehmigung setzt den zugehörigen Eintrag auf `F`; Ablehnung entfernt ihn aus der aktiven Planung. Änderungen und Stornierungen werden ebenfalls verarbeitet; die Historie bleibt erhalten.
5. Genehmigte, exportrelevante Abwesenheiten werden für HR bereitgestellt. HR prüft, exportiert und bestätigt den tatsächlichen Import, sofern das Zielsystem einen geeigneten Import unterstützt.

Bei Konflikten oder ungültigen Daten bleibt die bisherige Planung unverändert. Der betroffene Antrag wird zurückgehalten, nicht automatisch abgelehnt. Zuständige Personen erhalten eine Meldung.

## 3. Anforderungskatalog

Die folgenden Anforderungen sind die konsolidierte fachliche Basis. Technische Detailvorschläge und offene Regeln sind in Abschnitt 5 gekennzeichnet. Alle Punkte sind Muss-Anforderungen, sofern nicht als **Soll** bezeichnet. Die Umsetzung erfolgt releaseweise, nicht vollständig in v0.2.

| ID | Anforderung |
|---|---|
| ABS-01 | Eine zentrale Anwendung für alle fünf Standorte. |
| ABS-02 | Sämtliche relevanten bestehenden Abwesenheitsarten über Beekeeper automatisieren; Regeln je Art konfigurierbar. |
| ABS-03 | Ganze und halbe Tage, mehrtägige Zeiträume, Antragsstatus, Änderungen und Stornierungen unterstützen. |
| ABS-04 | Berechtigte Benutzer können Einträge manuell erstellen, ändern und löschen. Keine unbemerkte Überschreibung manueller Korrekturen durch spätere Beekeeper-Ereignisse. |
| ABS-05 | Standortbezogene Feiertagskalender. Abwesenheitsarten, Kürzel und Farben zentral konfigurierbar. |
| SAFE-01 | Fehlerhafte oder mehrdeutige Daten nicht in die Planung übernehmen; Mitarbeiter und Antrag eindeutig zuordnen. |
| SAFE-02 | Überschneidungen prüfen, fremde Einträge nie blind überschreiben oder löschen. Konflikt blockiert den gesamten betroffenen Vorgang; zuständigen Vorgesetzten informieren. |
| SAFE-03 | Wiederholte Ereignisse idempotent verarbeiten; veraltete oder widersprüchliche Ereignisse erkennen. Gleichzeitige Änderungen ohne Datenverlust behandeln. |
| SAFE-04 | Änderungsverlauf für automatische und manuelle Aktionen, mit Zeitpunkt, Akteur/Quelle, betroffenem Datensatz, Vorher/Nachher und Ergebnis; Konflikte und Fehler nachvollziehbar halten. |
| SAFE-05 | Benachrichtigungen per E-Mail und innerhalb der Anwendung; keine sensiblen Details an Unberechtigte. |
| UI-01 | Excel-nahe Planungsmatrix: MA-Nr., Nachname, Vorname, Abteilung, Standort als Mitarbeiterspalten; Kalendertage horizontal, Monate und Kalenderwochen als Überschriften. |
| UI-02 | Kürzel **und** Farben; fixierte Mitarbeiterinformationen und Kalenderüberschriften; Filter nach Standort/Abteilung; Bearbeitung einzelner Tage und Zeiträume. |
| UI-03 | Desktop und Tablet optimieren; ergänzende mobile Ansicht, Wochen-/Monats-/Jahresnavigation und Firmenbranding (**Soll**). |
| CAP-01 | Verfügbare Mitarbeiter pro Tag, Abteilung und Standort auswerten; standortübergreifende Übersicht. Provisorische und genehmigte Abwesenheiten sowie halbe Tage und Feiertage berücksichtigen. |
| IAM-01 | Rollen: Vorgesetzte, HR, Administratoren; sichere Anmeldung und serverseitige Autorisierung. |
| IAM-02 | Vorgesetzte dürfen standortübergreifend lesen, aber nur im zugewiesenen Verantwortungsbereich bearbeiten. Verantwortungsbereiche können mehrere Standorte/Abteilungen umfassen. |
| IAM-03 | Ausserhalb des Verantwortungsbereichs Mitarbeiter und Verfügbarkeit anzeigen, sensible Abwesenheitsgründe ausblenden. Keine Übermittlung solcher Details in API-Antworten, Exporten oder History an Unberechtigte. |
| INT-01 | Beekeeper-Integration mit eindeutiger externer Mitarbeiter-/Antrags-ID und zuverlässiger Fehlerbehandlung. |
| INT-02 | Initialer Mitarbeiterstammdatenimport; spätere automatische Synchronisation (**Soll**). |
| HR-01 | Genehmigte und exportrelevante Abwesenheiten automatisch zur Übergabe bereitstellen; HR bestätigt Export bzw. erfolgreichen Import. |
| HR-02 | Nachvollziehbare Exporthistorie, Schutz vor Doppelimporten und Behandlung nachträglicher Korrekturen. Konkretes Dateiformat/API offen. |
| MIG-01 | Abwesenheiten des bei Einführung laufenden Jahres und zukünftige Abwesenheiten aus den fünf Excel-Dateien übernehmen. Unklare Zuordnungen und Werte vor Import melden. |
| OPS-01 | Automatisierte Tests, Fehlerüberwachung, sichere Konfiguration, regelmässige Backups und getestete Wiederherstellung vor Produktivbetrieb. |
| OPS-02 | Einführung und Schulung der Vorgesetzten, Anwender- und Administrationsdokumentation; Excel danach als Archiv, nicht als zweites produktives System. |

## 4. Benutzeroberfläche und Ist-Analyse

**Designentscheidung:** Walenstadt ist die gemeinsame Hauptvorlage. Keine fünf standortspezifischen Oberflächen. Die bisherige Excel-Struktur wird modernisiert, nicht pixelgenau kopiert.

| Walenstadt (Referenz) | Sargans (Ergänzung) |
|---|---|
| Strukturierte Mitarbeiterspalten, MA-Nr. | Namen ohne eigene MA-Nr. in der Liste |
| Abwesenheiten mit Kürzeln und Farben | Abwesenheiten überwiegend über Zellfarben |
| Separate Kapazitätsauswertung | Abteilungsgruppen mit Summenzeilen |
| Monat, KW und Tag; fixierte Bereiche | Vergleichbare Kalenderüberschriften |

Optionale Gruppierung nach Abteilungen, einklappbare Gruppen und direkt sichtbare Kapazitätskennzahlen sind sinnvolle UI-Erweiterungen. Die restlichen drei Standortdateien sind noch zu untersuchen. Die finale Legende folgt erst danach.

Vorgesehene Hauptbereiche: **Planung**, **Auswertung**, **HR-Export**, **Historie** sowie ein geschützter Administrationsbereich. Die Planung ist die Startseite. Die Kopfzeile verwendet die weisse Wortmarke der Jörimann Gruppe und das kompakte App-Symbol auf der Markenfarbe `#116e99`. Das App-Symbol erscheint auch im Browser-Tab.

## 5. Fachliches Modell und offene Regeln

### Modellvorschlag (noch kein verbindliches Datenbankschema)

- `Employee`, `Location`, `Department`, Beschäftigungszeiträume und externe IDs; `User`, `Role`, `ResponsibilityScope`.
- `AbsenceType` (Kürzel, Farbe, Genehmigungs-/Export-/Kapazitätsregeln), `AbsenceRequest` (externe ID, Status, Zeitraum, Quelle), geplante Abwesenheit pro Mitarbeiter und Tag bzw. Tageshälfte.
- `Holiday`, ggf. Arbeitszeit-/Teilzeitmodell; `AuditEvent`, `Conflict`, `IntegrationEvent`, `ExportBatch` und Exportpositionen mit Versionsbezug.

Abwesenheitsart, Antragsstatus und Dauer getrennt modellieren. `PF` und `F` sind Darstellungen derselben Art mit unterschiedlichen Status; `HF` steht für einen halben Ferientag. Kündigung/Pensionierung sind Personalstatus; Teilzeit und Feiertage sind Kalender-/Beschäftigungsregeln, nicht zwingend eigene Anträge. Krankheit und Unfall sowie Kurs und Militär können intern differenziert werden, soweit die Quellen diese Information liefern.

**Vorgeschlagene technische Leitplanken:** Tageshälften (AM/PM) als kleinste Planungseinheit; Datenbank-Constraints plus transaktionale Konfliktprüfung; persistente externe Ereignis-IDs und Versionen; manuelle Korrekturen mit Begründung; Audit und Änderung gemeinsam speichern; fachliche Löschung mit erhaltener Historie. Keine Annahmen über die Reihenfolge von Webhooks. Bei einem nicht auflösbaren Widerspruch keine automatische Änderung. Kapazität pro Tageshälfte und optional als Tagesäquivalent darstellen; keine komplexe Stundenplanung.

### Offene Entscheidungen / Abklärungen

| Thema | Zu klären |
|---|---|
| Standortanalyse | Drei weitere Dateien; gemeinsame Legende, Sonderfälle, Farben, Abteilungszuordnungen und Migrationsregeln. |
| Arbeitszeit / Kapazität | Bedeutung von `%` in Walenstadt, Teilzeit, Wochenenden, Arbeitszeitmodelle, Feiertage je Standort, Verwendung der bisherigen 9-/9,5-Stunden-Auswertung. |
| Beekeeper | Ereignisse/API je Abwesenheitsart, Genehmigungsregeln, Authentifizierung, Änderungs-/Storno-Semantik, zuverlässige Verknüpfung mit Aufgabe. Kein unbestätigter Endpoint als Fakt. |
| Stammdaten | Initiales Importformat, verbindliche MA-Nr. und externe Zuordnung (Abacus/Beekeeper), Umgang mit Ein-/Austritten und Standortwechseln. |
| HR | Unterstützte Import-/API-Schnittstelle von TimeShepherd/plus-time, Codes, Stunden/Tage, Korrekturen, Duplikate, Rückmeldung. Exportweg noch offen. |
| Sicherheit / IT | Microsoft Entra ID für SSO festgelegt. Die DEV- und PROD-Registrierungen sind bestätigt. Die Konfiguration und Live-Abnahme sowie Hosting, PostgreSQL, E-Mail-Dienst, Datenschutz, Detailrechte für HR und Administration und Aufbewahrung sind offen. |
| Produkt / Rollout | Einführungskonzept (Pilot empfohlen, nicht beschlossen), Verantwortlichkeiten und Schulung. |

Die offenen Punkte dürfen nicht durch stillschweigend erfundene Produktionsregeln ersetzt werden. Lokale Prototypen dürfen ausdrücklich gekennzeichnete Annahmen verwenden.

## 6. Technische Zielarchitektur

Vorgeschlagener und für den lokalen Start vorgesehener Stack:

| Schicht | Technologie |
|---|---|
| Frontend | Vanilla TypeScript, Vite und Tailwind CSS |
| Backend | Python, FastAPI, Pydantic und Uvicorn. SQLModel und Alembic für das spätere fachliche Datenmodell vorgesehen. |
| Datenbank | SQLite für die lokale Demo und für freigegebene Stammdaten in einer separaten Datenbank. PostgreSQL für die Produktion vorgesehen. |
| Tests | pytest, TypeScript-Kompilierung und Vite-Build. Automatisierte E2E-Tests sind für eine spätere Etappe vorgesehen. |
| Betrieb | Modularer Monolith, REST/JSON, Git; Deployment nach IT-Freigabe |

Geschäftslogik, Berechtigungen und Validierung gehören ins Backend, nicht in die UI. Integrationen hinter eigenen Adaptern kapseln. Produktionskritische Datenbankregeln und Nebenläufigkeit auch mit PostgreSQL testen; SQLite allein ist dafür kein ausreichender Nachweis.

Struktur der aktuellen Webprojekte

```text
Abwesenheitsplanung/
├── README.md
├── AGENTS.md
├── AP-Backend/
│   ├── app/          # FastAPI, Response-Modelle, synthetische Beispieldaten
│   ├── tests/        # API-Tests
│   ├── requirements.txt
│   └── requirements-dev.txt
└── AP-Frontend/
    ├── src/
    │   ├── api/      # API-Client und Prüfung der Antwort
    │   ├── features/ # Planung, Filterzustand, Toolbar und Matrix
    │   ├── lib/      # Kalenderberechnung und Datumsformatierung
    │   └── ui/       # Statusmeldungen und Abwesenheitsanzeige
    ├── package.json
    ├── package-lock.json
    └── vite.config.ts
```

## 7. Entwicklungsstand und Roadmap

Der bisherige Excel-/CSV-Prototyp (v0.1) wird nicht zur produktiven Planungsarchitektur weiterentwickelt. Historie und einen vorhandenen Tag erhalten. Die lokale DEV-Webapp verwendet den Microsoft-Entra-Login und lädt die konfigurierte SQLite-Planungsdatenbank. Für automatisierte Tests stehen synthetische Daten für 2026 und 2027 bereit.

| Release | Ziel |
|---|---|
| v0.2 | Lokales FastAPI-Backend, Vanilla-TypeScript-Frontend, fiktive API-Daten, erste Excel-nahe Leseansicht. |
| v0.3 | Persistenz, Stammdaten, Abwesenheiten, manuelle CRUD-Operationen, Konfliktprüfung und Audit. |
| v0.4 | Kalendernavigation, Standort-/Abteilungsfilter, Feiertage, halbe Tage und Kapazitätsauswertung. |
| v0.5 | Beekeeper-Anbindung für alle vereinbarten Abwesenheitsprozesse, robuste Ereignisverarbeitung. |
| v0.6 | HR-Export, Historie, Importbestätigung, Korrekturen. |
| v0.7 | Produktive Authentifizierung, Administration und vollständige Berechtigungsprüfung. |
| v0.9 | Migration, Integrations-/Sicherheitstests, fachliche Abnahme und Pilot (vorgeschlagen). |
| v1.0 | Freigegebener Rollout an allen fünf Standorten. |

Für die Entwicklung synthetische Daten verwenden und die Anwendung lokal auf Loopback betreiben. HR-freigegebene Stammdaten können lokal in einer separaten SQLite-Datei mit einem Testprofil genutzt werden. Die vorläufige Bearbeitung über alle Standorte ist lokal konfigurierbar.

### Erster Meilenstein: v0.2

Windows, VS Code und Git Bash; keine Administratorrechte voraussetzen. Python, Node.js, npm und Git zuerst auf Verfügbarkeit und kompatible Versionen prüfen. Ohne Docker und ohne lokalen PostgreSQL-Server starten. Eigenständige Backend-venv und Vite-Entwicklungsproxy verwenden.

- [ ] Bestehendes Repository/Branch/Tag `v0.1` prüfen; bisherige Änderungen sichern. Von `master` aus `feature/web-application` verwenden bzw. erstellen, sofern noch nicht vorhanden.
- [x] Bestehende Webprojekte verwenden, Abhängigkeiten dokumentieren und Ignore-Regeln prüfen.
- [x] `GET /api/health` und `GET /api/planning` mit typisierten Antworten bereitstellen.
- [x] Planungsmatrix mit fixierten Mitarbeiterspalten und Kalenderüberschriften, Kürzeln, Farben und kombinierbaren Filtern implementieren.
- [x] Backend-Tests, TypeScript-Kompilierung, Frontend-Build und API-/Browser-Smoke-Test ausführen.
- [ ] Änderungen und sensible Dateien vor dem Commit prüfen; Push nur mit Freigabe. Kein Release-Tag vor erfolgreicher Abnahme.

#### Lokal starten und testen

Voraussetzungen sind Python ab 3.11 und Node.js ab 22.12 mit npm. Die Befehle sind für Git Bash unter Windows und starten jeweils im Repository-Stammordner.

Kopiere beim ersten Start `AP-Backend/.env.example` nach `AP-Backend/.env` und trage die Angaben der DEV-App ein. Verwende eine bereits eingerichtete `.env` weiter. [Einrichtung und Zugriffsregeln](docs/authentication.md)

**Terminal 1 · FastAPI**

```bash
cd AP-Backend
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --no-access-log
```

**Terminal 2 · Vite**

```bash
cd AP-Frontend
npm ci
npm run dev
```

Vite leitet `/api` und `/auth` an FastAPI auf `127.0.0.1:8002` weiter. Öffne [localhost:5175](http://localhost:5175/) und wähle **Mit Microsoft anmelden**. Verwende im Browser durchgehend `localhost`, damit Sitzung und Callback denselben Host verwenden.

**Prüfungen**

```bash
# In AP-Backend
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m pip check

# In AP-Frontend
npm run build
```

Der Build führt zuerst die TypeScript-Kompilierung aus und erzeugt anschliessend `dist/`. Das Frontend definiert derzeit kein separates Lint-Skript.

#### Mitarbeiterstammdaten importieren

Der lokale CLI-Importer prüft die Mitarbeiterliste mit Firmenangaben oder die drei separaten Stammdaten-CSVs im Dry Run. Der Apply übernimmt die Stammdaten transaktional in die lokale SQLite-Datei. Die standortübergreifende Testleitung kann lokal über `LOCAL_PLANNING_EDIT_ALL=1` für die gesamte Planung freigeschaltet werden. [Stammdatenimport](docs/master-data-import.md)

Historische Excel-Abwesenheiten werden für bestehende Mitarbeitende übernommen. Das finale Excel für 2026 führt zudem standortweite Ferien und Feiertage separat. Der Import prüft Konflikte und speichert die Herkunft. [Import historischer Abwesenheiten](docs/absence-import.md)

Ein neuer Masterbestand wird vor einem Nachimport schreibgeschützt mit dem aktuellen Stand verglichen. Die lokale Ansicht **Masterbestand** zeigt die gelieferten Kandidaten und Originalstatus direkt aus den CSV-Dateien. [Vollabgleich und lokale Ansicht](docs/migration-reconciliation.md)

#### Lokale API

| Route | Antwort |
|---|---|
| `GET /api/health` | `{"status":"ok","service":"absence-planner"}` |
| `GET /api/planning` | Kalendertage und Abwesenheiten des Zeitfensters. Standard ist Dezember 2026. `start_day` und `end_day` wählen gemeinsam einen Ausschnitt innerhalb von `calendar_start` und `calendar_end`. `manual_absence_revisions` enthält die Bearbeitungsstände lokal gespeicherter Einträge. Unveränderte Beispiele beginnen bei Version 0. |
| `GET /api/planning/capacity` | Verfügbarkeit je Tag, Summen je ISO-Woche und Gesamtsummen. Optionale Filter sind `location`, `department`, `start_day` und `end_day`. Standard ist Dezember 2026. Der Filter kann den gesamten Demo-Kalender abdecken. |
| `GET /api/planning/history` | Änderungen und Excel-Importe im zugewiesenen Bereich, neueste zuerst. Standardmässig 25 Einträge. Mit `before` und dem gelieferten `next_before` lassen sich ältere Einträge abrufen. |
| `POST /api/planning/employees/{employee_number}/absences/{day}` | Erstellt mit `{"code":"HF"}` einen fiktiven Eintrag für den ISO-Kalendertag und gibt dessen Version unter `revision` zurück. HTTP 201 bei Erfolg, 409 bei belegtem Tag. |
| `POST /api/planning/employees/{employee_number}/absence-periods` | Erfasst mit `{"start_day":"2026-12-12","end_day":"2026-12-14","code":"KS"}` alle Kalendertage des Zeitraums. HTTP 201 mit den Einträgen, 409 mit `detail.occupied_days` bei Konflikten. |
| `PATCH /api/planning/employees/{employee_number}/absence-periods` | Ändert mit `{"days":[{"day":"2026-12-12","expected_revision":1}],"code":"KS"}` die gewählten Einträge gemeinsam. `code: null` löscht sie. HTTP 200 gibt die geänderten Tage und Versionen zurück. HTTP 409 mit `detail.conflicting_days` lehnt eine veraltete Auswahl vollständig ab. |
| `POST /api/planning/employees/{employee_number}/vacation-approvals` | Genehmigt mit `{"days":[{"day":"2026-12-09","expected_revision":0}]}` die ausdrücklich gewählten provisorischen Ferientage. HTTP 200 mit den aktualisierten Einträgen, 409 mit `detail.conflicting_days` bei Status- oder Versionskonflikten. |
| `PATCH /api/planning/employees/{employee_number}/absences/{day}` | Ändert mit `{"code":"KS","expected_revision":0}` einen vorhandenen Eintrag der Version 0. HTTP 200 bei Erfolg, 404 bei fehlendem Eintrag, 409 bei einer veralteten Version. |
| `DELETE /api/planning/employees/{employee_number}/absences/{day}` | Löscht mit `{"expected_revision":0}` einen vorhandenen Eintrag der Version 0. HTTP 204 bei Erfolg, 404 bei fehlendem Eintrag, 409 bei einer veralteten Version. |
| `GET /docs` | Interaktive Swagger-Dokumentation der API. |

Das API-Schema ist unter [Swagger UI](http://127.0.0.1:8002/docs) erreichbar. Die Datenrouten erfordern eine Sitzung. Schreibende Anfragen erwarten zusätzlich die Origin der Weboberfläche und ihren CSRF-Header. Der öffentliche Health-Endpunkt liefert weiterhin nur den Dienststatus.

#### Umfang der lokalen Vorschau

Die Planung startet im Dezember 2026 mit einer durchgehenden Mitarbeiterliste. **Woche**, **Monat** und **Jahr** wechseln den Ausschnitt der Matrix. Mit den Pfeilen lässt sich blättern. **Heute** und **Zu Datum** springen direkt zum gewählten Tag. Wochen beginnen am Montag und können über eine Monats- oder Jahresgrenze reichen. Standort, Abteilung und Mitarbeitersuche bleiben beim Wechsel erhalten. HR-Export ist in der Navigation als geplant markiert.

Planung und Auswertung filtern nach Standort, Firma und Abteilung. Der Abteilungsfilter berücksichtigt den gewählten Standort und die Firma. Mitarbeitende ohne Abteilung erscheinen bei **Alle Abteilungen**. Die fixierten Mitarbeiterspalten in der Planung zeigen Personalnummer, Nachname und Vorname.

Ein Klick auf eine freie Tageszelle öffnet ein Dropdown mit den verfügbaren Kürzeln und Farben. Das Backend speichert die Auswahl in der SQLite-Datei aus `PLANNING_DATABASE_PATH`. Die Einträge bleiben nach einem Neustart erhalten. Die Tests verwenden separate temporäre Datenbanken.

Über **Zeitraum erfassen** lassen sich mehrere freie Tage für einen Mitarbeiter mit demselben Kürzel belegen. Der Zeitraum darf über den angezeigten Ausschnitt hinausreichen. In der Demo zählen Anfangs- und Enddatum sowie alle Kalendertage dazwischen, einschliesslich Wochenenden. Meldet das Backend belegte Tage, bleibt der gesamte Zeitraum unverändert. Arbeitszeitregeln folgen separat.

**Zeitraum bearbeiten** lädt eine Vorschau der aktuellen Einträge für eine Person und einen Zeitraum. Die Vorschau zeigt pro betroffenem Tag das bisherige und das neue Kürzel oder die Löschung. Freie Tage bleiben frei. Einträge, die bereits das gewählte Kürzel haben, bleiben unverändert. Erst die Bestätigung übernimmt die gesamte Auswahl und protokolliert jeden betroffenen Tag. Falls ein ausgewählter Eintrag seit der Vorschau geändert oder gelöscht wurde, bleibt die ganze Auswahl unverändert.

Ein Klick auf einen Eintrag zeigt das aktuelle Kürzel und die Alternativen. Alle angezeigten Einträge sind in der lokalen Vorschau bearbeitbar, einschliesslich der vorbelegten Beispiele. Mit **Änderung speichern** wird die Auswahl übernommen. Die Korrektur eines Beispiels wird in SQLite gespeichert und beim Anzeigen über den Ausgangswert gelegt. Hat eine andere Ansicht den Eintrag inzwischen bearbeitet, fordert die Planung zum Neuladen auf. Für den späteren Betrieb gelten die Verantwortungsbereiche aus dem Anforderungskatalog.

Bei einem `PF`-Eintrag öffnet **Ferien genehmigen** die lokale Demo der Statusänderung. Standardmässig ist nur der angeklickte Tag gewählt. Weitere provisorische Tage können über den Zeitraum ausdrücklich dazugenommen werden. Die Genehmigung ändert das Kürzel von `PF` auf `F` auf denselben Tagen. Falls ein ausgewählter Tag kein `PF` mehr zeigt oder seit dem Laden geändert wurde, bleibt die gesamte Auswahl unverändert. Für den späteren Betrieb bleibt Beekeeper der primäre Genehmigungskanal.

Im selben Dialog entfernt **Eintrag löschen → Jetzt löschen** die Abwesenheit vom gewählten Tag. Die Zelle bleibt beim Neuladen und nach einem Backend-Neustart leer, auch bei einem ursprünglich vorbelegten Beispiel. Danach kann sie neu belegt werden.

SQLite protokolliert neue Erfassungen, Änderungen und Löschungen zusammen mit dem Eintrag. Das Protokoll erfasst Zeitpunkt, vorheriges und neues Kürzel, Version und die Quelle `local_demo`. Bei einer Löschung bleibt das neue Kürzel leer. Ein neu erfasster Eintrag nach einer Löschung erhält eine höhere Version, damit ein alter Dialog ihn nicht überschreiben oder löschen kann. Bestehende Protokolleinträge bleiben bei der Schema-Aktualisierung erhalten.

Die **Historie** zeigt protokollierte Änderungen im eigenen Verantwortungsbereich mit Schweizer Uhrzeit, Benutzer, Mitarbeitenden, Abwesenheitstag und den Werten vor und nach der Änderung. Ältere Demo-Einträge ohne Benutzerzuordnung zeigen weiterhin ihre ursprüngliche Quelle. In der standortübergreifenden Planung sind ausserhalb des eigenen Bereichs neutrale Verfügbarkeitsangaben sichtbar. Ferienkennzahlen beziehen sich auf den eigenen Bereich.

#### Kapazitätsauswertung der lokalen Demo

**Auswertung** zeigt Soll-Personentage, verfügbare Personen je Tag und verfügbare Personentage. Standort, Abteilung und Zeitraum lassen sich kombinieren. Die Wochenansicht summiert die Personentage nach ISO-Kalenderwoche innerhalb des gewählten Zeitraums. Die Zahlen werden beim Öffnen der Ansicht und über **Auswerten** aus der aktuellen Planung neu berechnet.

- Das Soll beruht für die Demo auf Montag bis Freitag mit einem Personentag pro Person. Wochenenden und die Einträge im separaten Demo-Kalender je Standort zählen nicht zum Soll. Für Walenstadt und Sargans ist der 25. Dezember hinterlegt.
- Ohne Abwesenheit zählt eine Person mit einem ganzen Personentag. Bei `HF` zählt sie als verfügbar und trägt einen halben Personentag bei. Andere Kürzel ergeben für diesen Tag keine Verfügbarkeit. `PF` und die genehmigten Ferien (`F` und `HF`) werden separat ausgewiesen.
- Teilzeitmodelle, effektive Standortkalender und eine Stundenberechnung bleiben offen. Die Zahlen dienen der fachlichen Prüfung mit fiktiven Daten.

### Kritische Abnahmeszenarien vor Produktivbetrieb

Antrag → PF → F / Ablehnung; Änderungen und Storno; halbe Tage; falsche/fehlende IDs; vollständige Blockade bei Überschneidung; doppelte und veraltete Ereignisse; konkurrierende Änderungen; manuelle Korrektur bleibt erhalten; sensible Gründe auch in API/History nicht einsehbar; HR-Export ohne unbeabsichtigte Doppelbuchung; Migration mit Prüfbericht; Backup-Restore. Benachrichtigungen und Fehlerpfade ebenfalls testen.

## 8. Dokumentation und Referenzen

Die README ist der fachliche Einstieg und soll mit bestätigten Entscheidungen und dem tatsächlichen Entwicklungsstand gepflegt werden. `AGENTS.md` enthält Arbeitsregeln für Codex. Grössere technische Entscheidungen unter `docs/` dokumentieren.

Der [Anforderungskatalog v1.1](docs/Anforderungskatalog_AP_v1.1.md) konkretisiert unter anderem die manuelle Erfassung, Bearbeitung und Löschung (ABS-006), den Überschreibschutz (ABS-008) und die Bearbeitung einzelner Tage und Zeiträume (UI-006).

Vorhandene Beekeeper-Public-API-Referenzen aus dem Projekt: `formsDocs.json`, `chatsV2Docs.json`, `artifactsDocs.json`, `workflowsDocs.json`, `webhooksDocs.json`, `tasksDocs.yaml`, `docs.json`. Diese liegen nicht notwendigerweise im lokalen Repository; bei Bedarf freigegebene Kopien unter `docs/references/beekeeper/` bereitstellen. Öffentliche Dokumentation: https://api.lumapps.com/docs/beekeeper-api. Keine echten Tokens oder Mitarbeiterdaten in Git oder KI-Kontext übernehmen.
