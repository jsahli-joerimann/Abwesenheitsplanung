# Syncer – Zentrale Abwesenheitsplanung

**Projekt:** Beekeeper @ Joerimann · **Stand:** 10.12.2026 · **Zielrelease:** v1.0  
**Status:** Konzeption und Start der Webentwicklung (v0.2)

> Syncer ist der vorläufige technische Projektname. Der endgültige Anwendungsname ist offen.

## 1. Ausgangslage und Ziel

Die fünf Standorte der Joerimann Gruppe führen separate Excel-Abwesenheitslisten. Die Planung erfolgt dezentral; Dateisperren, unterschiedliche Formate und manuelle Doppelerfassung in der Zeiterfassung verursachen Aufwand. HR übernimmt heute relevante Abwesenheiten zusätzlich in TimeShepherd bzw. plus-time.

Syncer soll die fünf Excel-Listen durch eine zentrale, webbasierte Abwesenheits- und Kapazitätsplanung ersetzen. Die Oberfläche orientiert sich bewusst an der vertrauten Walenstadter Excel-Liste. Beekeeper wird der primäre Erfassungskanal für Abwesenheiten und die zugehörigen Genehmigungen. HR erhält einen kontrollierten Export für die Zeiterfassung.

**Leitprinzip:** Bewährte Bedienung erhalten, Daten zentralisieren, manuelle Arbeit reduzieren. Datenintegrität und Nachvollziehbarkeit haben Vorrang vor Automatisierung und Geschwindigkeit.

Nicht im Umfang: ein neues HR-Stammdatensystem, eine eigene allgemeine Genehmigungsplattform, Lohnabrechnung, detaillierte stundenbasierte Personalplanung oder eine weitere Excel-/VBA-Synchronisation als Ziellösung.

## 2. Zielprozess und Systemgrenzen

```mermaid
flowchart LR
    B[Beekeeper: Antrag und Entscheidung] --> I[Integrationsadapter]
    I --> S[Syncer Backend]
    W[Webanwendung: Planung und Korrekturen] <--> S
    S <--> D[(Zentrale Datenbank)]
    S --> N[E-Mail und In-App-Meldungen]
    S --> E[HR-Export]
    E --> H[HR: manueller Import und Bestätigung]
    H --> T[TimeShepherd / plus-time]
```

Beekeeper ist die primäre Quelle für Antrags- und Genehmigungsereignisse. Syncer führt den verbindlichen Datenbestand für die Planung, einschliesslich protokollierter manueller Korrekturen. Die Zeiterfassung bleibt ein eigenständiges System. Transportweg und tatsächliche Importmöglichkeiten sind noch zu verifizieren.

**Beispiel Ferienantrag:**

1. Mitarbeiter beantragt Ferien in Beekeeper; der Antrag wird an Syncer übermittelt.
2. Syncer validiert Mitarbeiter, Zeitraum, Status und Überschneidungen. Bei Erfolg erscheinen provisorische Ferien (`PF`) zeitnah in der Planung.
3. Vorgesetzter erhält die Genehmigungsaufgabe in Beekeeper und prüft die Kapazität in Syncer. Die Bereitstellung der Planung vor der Entscheidung ist fachlich erforderlich; die technische Kopplung ist offen.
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

Vorgesehene Hauptbereiche: **Planung**, **Auswertung**, **HR-Export**, **Historie** sowie ein geschützter Administrationsbereich. Die Planung ist die Startseite. Firmenbranding und exakte Farben sind noch nicht finalisiert.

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
| Sicherheit / IT | SSO (Microsoft Entra ID bevorzugt, nicht bestätigt), Hosting, PostgreSQL, E-Mail-Dienst, Datenschutz, genaue Detailrechte von HR/Admins und Aufbewahrung. |
| Produkt / Rollout | Anwendungsname, Einführungskonzept (Pilot empfohlen, nicht beschlossen), Verantwortlichkeiten und Schulung. |

Die offenen Punkte dürfen nicht durch stillschweigend erfundene Produktionsregeln ersetzt werden. Lokale Prototypen dürfen ausdrücklich gekennzeichnete Annahmen verwenden.

## 6. Technische Zielarchitektur

Vorgeschlagener und für den lokalen Start vorgesehener Stack:

| Schicht | Technologie |
|---|---|
| Frontend | React, TypeScript, Vite; später TanStack Table/Virtual, Tailwind CSS, shadcn/ui |
| Backend | Python, FastAPI, Pydantic/SQLModel, Alembic |
| Datenbank | SQLite lokal; PostgreSQL für Produktion vorgesehen |
| Tests | pytest, Frontend-Tests und Playwright für E2E |
| Betrieb | Modularer Monolith, REST/JSON, Git; Deployment nach IT-Freigabe |

Geschäftslogik, Berechtigungen und Validierung gehören ins Backend, nicht in die UI. Integrationen hinter eigenen Adaptern kapseln. Produktionskritische Datenbankregeln und Nebenläufigkeit auch mit PostgreSQL testen; SQLite allein ist dafür kein ausreichender Nachweis.

Angestrebte Repository-Struktur (noch nicht zwingend vorhanden):

```text
Syncer/
├── README.md
├── AGENTS.md
├── backend/
│   ├── app/          # API, models, schemas, services, integrations
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── src/         # components, features, lib, types
│   └── package.json
├── docs/            # Fachkonzept, ADRs, freigegebene Referenzen
├── src/             # bisheriger Excel-Prototyp (vorerst erhalten)
└── tests/           # bisherige Tests
```

## 7. Entwicklungsstand und Roadmap

Der bisherige Excel-/CSV-Prototyp (v0.1) wird nicht zur produktiven Planungsarchitektur weiterentwickelt. Historie und Tag erhalten; vorhandenes Repository vor Änderungen prüfen. Der Webentwicklungsstand ist noch nicht verifiziert.

| Release | Ziel |
|---|---|
| v0.2 | Lokales FastAPI-Backend, React-Frontend, fiktive API-Daten, erste Excel-nahe Leseansicht. |
| v0.3 | Persistenz, Stammdaten, Abwesenheiten, manuelle CRUD-Operationen, Konfliktprüfung und Audit. |
| v0.4 | Kalendernavigation, Standort-/Abteilungsfilter, Feiertage, halbe Tage und Kapazitätsauswertung. |
| v0.5 | Beekeeper-Anbindung für alle vereinbarten Abwesenheitsprozesse, robuste Ereignisverarbeitung. |
| v0.6 | HR-Export, Historie, Importbestätigung, Korrekturen. |
| v0.7 | Produktive Authentifizierung, Administration und vollständige Berechtigungsprüfung. |
| v0.9 | Migration, Integrations-/Sicherheitstests, fachliche Abnahme und Pilot (vorgeschlagen). |
| v1.0 | Freigegebener Rollout an allen fünf Standorten. |

Sicherheitsanforderungen von Anfang an im Entwurf berücksichtigen; vor produktiver Authentifizierung und Autorisierung ausschliesslich synthetische Daten verwenden und nur lokal auf Loopback betreiben.

### Erster Meilenstein: v0.2

Windows, VS Code und Git Bash; keine Administratorrechte voraussetzen. Python, Node.js, npm und Git zuerst auf Verfügbarkeit und kompatible Versionen prüfen. Ohne Docker und ohne lokalen PostgreSQL-Server starten. Eigenständige Backend-venv und Vite-Entwicklungsproxy verwenden.

- [ ] Bestehendes Repository/Branch/Tag `v0.1` prüfen; bisherige Änderungen sichern. Von `master` aus `feature/web-application` verwenden bzw. erstellen, sofern noch nicht vorhanden.
- [ ] `backend/` und `frontend/` initialisieren; Abhängigkeiten reproduzierbar festhalten; `.gitignore` ergänzen.
- [ ] `GET /api/health` und `GET /api/planning` mit fiktiven Daten implementieren.
- [ ] React-Planungsmatrix mit Mitarbeiterspalten, Datumsüberschriften, Kürzeln/Farben und Abteilungsfilter erstellen; Lade-/Fehlerzustände anzeigen.
- [ ] Backend-Tests, Frontend-Lint/Build und manuellen API-/Browser-Smoke-Test ausführen; Startbefehle dokumentieren.
- [ ] Änderungen und sensible Dateien vor dem Commit prüfen; Push nur mit Freigabe. Kein Release-Tag vor erfolgreicher Abnahme.

**Erwartetes lokales Setup nach Implementierung:** Backend `127.0.0.1:8000`, Frontend `127.0.0.1:5173` mit `/api`-Proxy; Swagger unter `/docs` am Backend. Startbefehle und Voraussetzungen sind nach der tatsächlichen Einrichtung hier zu ergänzen.

### Kritische Abnahmeszenarien vor Produktivbetrieb

Antrag → PF → F / Ablehnung; Änderungen und Storno; halbe Tage; falsche/fehlende IDs; vollständige Blockade bei Überschneidung; doppelte und veraltete Ereignisse; konkurrierende Änderungen; manuelle Korrektur bleibt erhalten; sensible Gründe auch in API/History nicht einsehbar; HR-Export ohne unbeabsichtigte Doppelbuchung; Migration mit Prüfbericht; Backup-Restore. Benachrichtigungen und Fehlerpfade ebenfalls testen.

## 8. Dokumentation und Referenzen

Die README ist der fachliche Einstieg und soll mit bestätigten Entscheidungen und dem tatsächlichen Entwicklungsstand gepflegt werden. `AGENTS.md` enthält Arbeitsregeln für Codex. Grössere technische Entscheidungen unter `docs/` dokumentieren.

Vorhandene Beekeeper-Public-API-Referenzen aus dem Projekt: `formsDocs.json`, `chatsV2Docs.json`, `artifactsDocs.json`, `workflowsDocs.json`, `webhooksDocs.json`, `tasksDocs.yaml`, `docs.json`. Diese liegen nicht notwendigerweise im lokalen Repository; bei Bedarf freigegebene Kopien unter `docs/references/beekeeper/` bereitstellen. Öffentliche Dokumentation: https://api.lumapps.com/docs/beekeeper-api. Keine echten Tokens oder Mitarbeiterdaten in Git oder KI-Kontext übernehmen.
