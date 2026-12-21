# Anforderungskatalog – Zentrale Abwesenheits- und Kapazitätsplanung

**Projekt:** AP – Absence Planner (vorläufiger Projektname)\
**Unternehmen:** Joerimann Gruppe\
**Version:** 1.1\
**Stand:** 10. Dezember 2026\
**Status:** Fachliche Grundlage für die Entwicklung

Nachfolgend der konsolidierte Anforderungskatalog inklusive der bisherigen Ergänzungen aus der Ist-Analyse von Walenstadt und Sargans. Die Ergänzungen aus der Standortanalyse sind separat aufgeführt, da diese noch nicht abschliessend bestätigt wurden.

## 1. Projektziel

Ziel des Projekts ist die Entwicklung einer zentralen, webbasierten Abwesenheits- und Kapazitätsplanung für sämtliche fünf Standorte der Joerimann Gruppe.

Die Anwendung ersetzt die bestehenden dezentral geführten Excel-Abwesenheitslisten durch eine einheitliche, standortübergreifende Lösung. Die Benutzeroberfläche orientiert sich bewusst an der bestehenden Walenstadter Excel-Struktur, um eine möglichst hohe Benutzerakzeptanz und einen einfachen Übergang sicherzustellen.

Beekeeper dient als primärer Erfassungskanal für Abwesenheiten und die dazugehörigen Genehmigungsprozesse. Berechtigte Benutzer behalten die Möglichkeit, manuelle Einträge und Korrekturen vorzunehmen.

Durch eine standardisierte Schnittstelle zur bestehenden Zeiterfassung soll der administrative Aufwand des HR erheblich reduziert und die manuelle Doppelerfassung möglichst eliminiert werden.

## 2. Abwesenheitsplanung

| ID | Anforderung | Priorität |
|---|---|---|
| ABS-001 | Zentrale Abwesenheitsplanung für alle fünf Standorte | Muss |
| ABS-002 | Automatisierung sämtlicher bestehender Abwesenheitsarten über Beekeeper | Muss |
| ABS-003 | Unterstützung ganzer und halber Abwesenheitstage | Muss |
| ABS-004 | Automatische Verarbeitung von Anträgen, Genehmigungen, Ablehnungen, Änderungen und Stornierungen | Muss |
| ABS-005 | Konfigurierbare Abwesenheitsarten, Kürzel und Farben | Muss |
| ABS-006 | Manuelles Erstellen, Bearbeiten und Löschen von Abwesenheiten | Muss |
| ABS-007 | Standortspezifische Feiertagskalender | Muss |
| ABS-008 | Schutz vor unbeabsichtigtem Überschreiben bestehender Einträge | Muss |
| ABS-009 | Automatische Konflikterkennung und Benachrichtigung | Muss |

## 3. Benutzeroberfläche und Bedienung

| ID | Anforderung | Priorität |
|---|---|---|
| UI-001 | Darstellung analog zur Walenstadter Excel-Abwesenheitsliste | Muss |
| UI-002 | Mitarbeiter als Zeilen und Kalendertage als Spalten | Muss |
| UI-003 | Einheitliche Abwesenheitskürzel und Farblogik | Muss |
| UI-004 | Filter nach Standort und Abteilung | Muss |
| UI-005 | Fixierte Mitarbeiterinformationen beim horizontalen Scrollen | Muss |
| UI-006 | Bearbeitung einzelner Tage und ganzer Zeiträume | Muss |
| UI-007 | Jahres-, Monats- und Wochenansicht | Soll |
| UI-008 | Optimierte Darstellung für Desktop und Tablet | Muss |
| UI-009 | Ergänzende mobile Ansicht | Soll |
| UI-010 | Joerimann-Firmenbranding | Soll |

## 4. Kapazitätsplanung

| ID | Anforderung | Priorität |
|---|---|---|
| CAP-001 | Anzahl verfügbarer Mitarbeiter pro Kalendertag | Muss |
| CAP-002 | Auswertung nach Standort und Abteilung | Muss |
| CAP-003 | Standortübergreifende Kapazitätsübersicht | Muss |
| CAP-004 | Berücksichtigung provisorischer und genehmigter Abwesenheiten | Muss |
| CAP-005 | Berücksichtigung halber Abwesenheitstage | Muss |
| CAP-006 | Berücksichtigung standortspezifischer Feiertage | Muss |

## 5. Benutzer und Berechtigungen

| ID | Anforderung | Priorität |
|---|---|---|
| IAM-001 | Benutzerrollen für Vorgesetzte, HR und Administratoren | Muss |
| IAM-002 | Standortübergreifender Lesezugriff | Muss |
| IAM-003 | Bearbeitungsrechte innerhalb des eigenen Verantwortungsbereichs | Muss |
| IAM-004 | Ausblenden sensibler Abwesenheitsgründe ausserhalb des Verantwortungsbereichs | Muss |
| IAM-005 | Individuell zuweisbare Verantwortungsbereiche | Muss |
| IAM-006 | Sichere Authentifizierung | Muss |
| IAM-007 | Anmeldung mittels bestehendem Firmenkonto (SSO) | Soll / offen |
| IAM-008 | Serverseitige Durchsetzung sämtlicher Zugriffsrechte | Muss |

### Vorgesehene Berechtigungsmatrix

Die nachfolgende Matrix konkretisiert unsere bisherige Entscheidung. Die exakten Rechte von HR und Administratoren müssen noch bestätigt werden.

| Funktion | Vorgesetzter | HR | Administrator |
|---|---|---|---|
| Eigene Mitarbeiter anzeigen | Ja | Ja | Nach Berechtigung |
| Andere Standorte anzeigen | Ja | Ja | Nach Berechtigung |
| Sensible Abwesenheitsgründe anderer Standorte | Nein | Ja, soweit erforderlich | Nach Berechtigung |
| Eigene Mitarbeiter bearbeiten | Ja | Ja | Nach Berechtigung |
| Fremde Mitarbeiter bearbeiten | Nein | Ja | Nach Berechtigung |
| HR-Export erstellen | Nein | Ja | Nach Berechtigung |
| Import bestätigen | Nein | Ja | Nach Berechtigung |
| Systemeinstellungen verwalten | Nein | Nein | Ja |
| Benutzerberechtigungen verwalten | Nein | Nein | Ja |

## 6. Schnittstellen und HR-Export

| ID | Anforderung | Priorität |
|---|---|---|
| INT-001 | Automatisierte Übernahme von Abwesenheiten aus Beekeeper | Muss |
| INT-002 | Eindeutige Zuordnung von Mitarbeitern und Anträgen | Muss |
| INT-003 | Schutz vor mehrfacher Verarbeitung identischer Ereignisse | Muss |
| INT-004 | Initialer Import der Mitarbeiterstammdaten | Muss |
| INT-005 | Spätere automatische Stammdatensynchronisation | Soll |
| INT-006 | Automatische Bereitstellung genehmigter, exportrelevanter Abwesenheiten | Muss |
| INT-007 | Export im benötigten Format von TimeShepherd / PlusTime | Muss |
| INT-008 | Bestätigung des Exports durch HR | Muss |
| INT-009 | Nachvollziehbare Exporthistorie | Muss |
| INT-010 | Behandlung nachträglicher Änderungen bereits exportierter Abwesenheiten | Muss |

## 7. Datensicherheit und Nachvollziehbarkeit

| ID | Anforderung | Priorität |
|---|---|---|
| SEC-001 | Protokollierung sämtlicher relevanter Änderungen | Muss |
| SEC-002 | Speicherung des vorherigen und neuen Datenstands | Muss |
| SEC-003 | Nachvollziehbare Zuordnung zum verantwortlichen Benutzer oder System | Muss |
| SEC-004 | Benachrichtigungen per E-Mail und innerhalb der Anwendung | Muss |
| SEC-005 | Keine automatische Überschreibung bei Konflikten | Muss |
| SEC-006 | Regelmässige Datensicherung und getestete Wiederherstellung | Muss |
| SEC-007 | Automatisierte Fehlerüberwachung | Muss |
| SEC-008 | Gleichzeitige Nutzung ohne Datenverlust | Muss |
| SEC-009 | Automatisierte Tests der kritischen Geschäftslogik | Muss |
| SEC-010 | Berechtigungs- und Aufbewahrungskonzept für personenbezogene Daten | Muss |

## 8. Migration und Einführung

| ID | Anforderung | Priorität |
|---|---|---|
| MIG-001 | Ablösung der fünf bestehenden Excel-Dateien | Muss |
| MIG-002 | Migration der Abwesenheiten des laufenden Jahres | Muss |
| MIG-003 | Migration sämtlicher zukünftiger Abwesenheiten | Muss |
| MIG-004 | Validierung der migrierten Daten | Muss |
| MIG-005 | Einführung und Schulung der Vorgesetzten | Muss |
| MIG-006 | Dokumentation für Anwender und Administratoren | Muss |

---

## 9. Ergänzende Anforderungen aus der Ist-Analyse

Diese Anforderungen wurden aus den bestehenden Excel-Dateien von Walenstadt und Sargans abgeleitet. Sie sind fachlich sinnvoll, müssen aber teilweise noch mit den Standortverantwortlichen bestätigt werden.

| ID | Anforderung | Ursprung | Vorgeschlagene Priorität |
|---|---|---|---|
| ABS-010 | Beschäftigungsbeginn und Beschäftigungsende berücksichtigen | WAL / SAG | Muss |
| ABS-011 | Teilzeitbeschäftigung berücksichtigen | WAL | Muss |
| ABS-012 | Separate Erfassung von Krankheit und Unfall | SAG | Muss |
| ABS-013 | Unterstützung zusätzlicher Abwesenheitsarten wie Zügeltag und Militärdienst | SAG | Muss |
| CAP-007 | Wöchentliche Mitarbeitertage berechnen | WAL | Muss |
| CAP-008 | Optionale Stundenkapazität mit konfigurierbarem Stundenfaktor | WAL | Soll |
| CAP-009 | Abteilungen dynamisch auswerten | WAL | Muss |
| CAP-010 | Anzeige verfügbarer und abwesender Personen | SAG | Soll |
| UI-011 | Gruppierte Kalenderüberschriften für Monate und Kalenderwochen | WAL / SAG | Muss |
| UI-012 | Optionale Gruppierung nach Abteilungen | SAG | Soll |
| UI-013 | Ein- und ausklappbare Abteilungsgruppen | SAG | Soll |
| MIG-007 | Ungültige oder unbekannte Abwesenheitskürzel bei der Migration melden | WAL | Muss |
| MIG-008 | Fehlende oder mehrdeutige Mitarbeiternummern vor dem Import klären | WAL | Muss |
| MIG-009 | Abteilungsbezeichnungen bei der Migration standardisieren | WAL | Muss |
| MIG-010 | Import farbbasierter Excel-Abwesenheiten | SAG | Muss |
| MIG-011 | Mitarbeiterabgleich bei fehlenden Mitarbeiternummern | SAG | Muss |
| MIG-012 | Importvorschau und Validierungsbericht | SAG | Muss |

Die vorgeschlagenen Prioritäten der Sarganser Migrationsanforderungen MIG-010 bis MIG-012 sind noch zu bestätigen.

## 10. Fachliche Konkretisierungen und offene Punkte

Die folgenden Punkte fassen bereits besprochene Entscheidungen und noch ausstehende Abklärungen zusammen. Sie ergänzen den Katalog, ohne neue bestätigte Anforderungen einzuführen.

### Festgelegte Prozessregeln

- Beekeeper ist der primäre Erfassungskanal. Ferienanträge erscheinen provisorisch (PF), werden bei Genehmigung auf denselben Kalendertagen zu F und bei Ablehnung aus der aktiven Planung entfernt.
- Bei Konflikten wird der gesamte betroffene Antrag zurückgehalten, nicht automatisch abgelehnt. Der zuständige Vorgesetzte wird per E-Mail und innerhalb der Anwendung informiert.
- Manuelle Korrekturen werden protokolliert. Spätere widersprüchliche Beekeeper-Ereignisse lösen einen Konflikt aus, statt die Korrektur zu überschreiben.
- Genehmigte, exportrelevante Abwesenheiten werden automatisch bereitgestellt. HR bestätigt den Export. Die genaue Behandlung der Importbestätigung ist noch zu spezifizieren.
- Walenstadt ist die Hauptvorlage für Aufbau und Design; die Abteilungsgruppierung aus Sargans ist eine vorgeschlagene Ergänzung.

### Offene Abklärungen

| Thema | Offene Entscheidung / Abklärung |
|---|---|
| Standortanalyse | Drei weitere Standortdateien untersuchen |
| Abwesenheitsarten | Einheitliche Legende, Genehmigungsregeln und Exportrelevanz je Abwesenheitsart bestätigen |
| Teilzeit | Bedeutung von `%` und Behandlung arbeitsfreier Tage klären |
| Kapazitätsberechnung | Behandlung von halben Tagen und Teilzeit sowie tatsächliche Nutzung der Stundenkapazitätsauswertung bestätigen |
| Feiertage | Feiertagskalender der fünf Standorte definieren |
| Mitarbeiterstammdaten | Verbindliche Datenquelle, eindeutige IDs und spätere Synchronisation klären |
| Personalstatus | Behandlung von Kündigung, Pensionierung und Beschäftigungsende bestätigen |
| Berechtigungen | Detailrechte von HR und Administratoren sowie Sichtbarkeit sensibler Daten bestätigen |
| Authentifizierung | Anmeldung mittels Firmenkonto / SSO mit IT abklären |
| HR-Export | Unterstütztes Importformat, Importbestätigung, Duplikatvermeidung und Korrekturprozesse für TimeShepherd / PlusTime klären |
| Infrastruktur | Hosting, Datenbank, Deployment, Backup und Betrieb mit IT abstimmen |
| Einführung | Pilotstandort und Rolloutstrategie festlegen |
| Anwendungsname | Definitiven Produktnamen festlegen |
