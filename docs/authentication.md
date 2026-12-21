# Anmeldung und Zugriffsrechte

## Lokal starten

Die lokale DEV-Webapp läuft auf [localhost:5175](http://localhost:5175/) mit **Mit Microsoft anmelden**. Die Git-ignorierte `AP-Backend/.env` speichert den Anbieter, die Entra-Konfiguration und den Pfad der SQLite-Datei. Prozessvariablen haben Vorrang vor der Datei. [Startbefehle](../README.md#lokal-starten-und-testen)

Automatisierte Tests verwenden temporäre Datenbanken und synthetische Konten.

## Microsoft Entra ID vorbereiten

Für den Firmen-Login setze im Backend `AUTH_PROVIDER=entra`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID` und `ENTRA_CLIENT_SECRET` mit den Daten der entsprechenden IT-Registrierung. Der Backend-Provider verwendet aktuell Client-Secret-Authentifizierung. Falls IT stattdessen ein Zertifikat verlangt, wird diese Authentifizierungsart separat ergänzt.

Die Redirect-URI wird in der Entra-App-Registrierung unter der Plattform **Web** geführt. Für DEV setze `APP_ENV=development`, `APP_ORIGIN=http://localhost:5175` und `ENTRA_REDIRECT_URI=http://localhost:5175/auth/callback`. Vite leitet den Callback an das Backend weiter. [Redirect-URI in Entra registrieren](https://learn.microsoft.com/en-us/entra/identity-platform/how-to-add-redirect-uri) · [Localhost-Regeln](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url#localhost-exceptions)

Für PROD gelten `APP_ENV=production`, die endgültige HTTPS-Origin und dieselbe Origin mit dem Pfad `/auth/callback` als Redirect-URI. Der Reverse Proxy veröffentlicht statische Dateien, `/api` und `/auth` unter derselben Origin. Hinterlege pro Umgebung die jeweilige Client-ID und das passende Secret serverseitig. Lokal gehört der Secret-Wert in die Git-ignorierte `.env`. [MSAL-Anmeldeinformationen](https://learn.microsoft.com/en-us/entra/identity-platform/msal-client-application-configuration#application-credentials)

- MSAL implementiert den Authorization Code Flow mit PKCE. Die Anwendung speichert State und Nonce für höchstens zehn Minuten auf dem Server und verbraucht die Anmeldung am Callback einmalig. PyJWT prüft die Signatur des ID-Tokens gegen die Tenant-Schlüssel sowie Issuer, Audience, Tenant, Nonce und Gültigkeit. Der Provider fordert `openid` und `profile` an. Für die Anmeldung sind keine Graph-API-Berechtigungen vorgesehen. [Microsoft OIDC](https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc) · [MSAL-Dokumentation](https://msal-python.readthedocs.io/en/latest/)
- App-Konten werden separat von Mitarbeitenden geführt. Die Zuordnung erfolgt über `tid` und `oid`. Eine Microsoft-Anmeldung setzt ein freigeschaltetes App-Konto voraus. Rollen und Verantwortungsbereiche stammen aus der Anwendungsdatenbank. [Microsoft ID-Token-Claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference)
- Die Sitzung läuft nach acht Stunden ab. Das Cookie ist HttpOnly, SameSite=Lax und in Produktion zusätzlich Secure mit `__Host-`-Präfix. Die Datenbank speichert nur den Hash des Sitzungsschlüssels. Schreibende Anfragen verlangen die konfigurierte Origin und den sitzungsgebundenen CSRF-Header. Abmelden beendet die Anwendungssitzung serverseitig. Microsoft-Tokens werden nicht persistiert und gelangen nicht ins Frontend.
- Betreibe DEV und PROD mit getrennten Datenbanken und Registrierungen. Der Callback verwendet `response_mode=query`, damit das Lax-Flow-Cookie auch auf HTTP-Loopback zurückgesendet wird. PKCE und der einmal verwendbare Flow binden den Code an die gestartete Sitzung. Startbefehle deaktivieren das Uvicorn-Zugriffslog. Protokolliere an vorgeschalteten Proxys keine Callback-Queries, Cookies oder Zugangsdaten.

Ordne die unter **Entra ID → Benutzer** angezeigte Objekt-ID des Firmenkontos einem Konto in der Abwesenheitsplanung zu. Wenn Microsoft die Anmeldung bestätigt hat und die Zuordnung fehlt, zeigt die DEV-Webapp einen Hinweis zur lokalen Freischaltung.

```bash
cd AP-Backend
OBJECT_ID='Object-ID aus der IT-Freigabe'
./.venv/Scripts/python.exe -m app.accounts provision "$OBJECT_ID" --name "Testprofil" --role supervisor --scope "Walenstadt:Produktion"
./.venv/Scripts/python.exe -m app.accounts disable "$OBJECT_ID"
```

`--scope` kann wiederholt werden. Jeder Eintrag bezeichnet genau ein Paar aus Standort und Abteilung. `enable` schaltet ein vorhandenes Konto wieder frei. `disable` widerruft dessen Anwendungssitzungen sofort. Verwende die Befehle aus der Umgebung der vorgesehenen Registrierung und Datenbank.

Für standortübergreifende Tests mit Entra auf `localhost` kann ein lokales Leitungskonto zusätzlich `LOCAL_PLANNING_EDIT_ALL=1` verwenden. Setze dafür `LOCAL_ENTRA_PLANNING_ACCOUNT_ID` in der lokalen `.env` auf die interne `app_users.id` dieses Kontos. So sind auch Mitarbeitende ohne Abteilung bearbeitbar. Für PROD und andere Entra-Konten gelten die zugewiesenen Verantwortungsbereiche.

## Daten und Berechtigungen

Die Anwendung legt im bestehenden SQLite-Speicher stabile IDs für lokale Planungsstammdaten an. Die bisherigen Einträge und die Audit-Historie behalten ihre Mitarbeiternummern. Neue Audit-Ereignisse speichern die interne ID des angemeldeten Benutzers. Ältere Ereignisse behalten die bekannte Quelle. Ausserhalb des zugewiesenen Bereichs liefert die API neutrale Verfügbarkeit, ohne Kürzel und Revisionsstände. Historie sowie Ferienkennzahlen beschränken sich auf berechtigte Bereiche. Schreibschutz gilt auch für mehrere Tage und Feriengenehmigungen.

Die Tests verwenden eine temporäre SQLite-Datei und simulierte Microsoft-Antworten. Der Firmen-Login wurde lokal mit der DEV-Registrierung geprüft. Die PROD-Anmeldung, die verbindliche Stammdatenquelle, Detailrechte für HR und Administration und die produktive Infrastruktur bleiben offen.
