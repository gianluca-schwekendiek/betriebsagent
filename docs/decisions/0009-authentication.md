# 0009 Anmeldung und Sitzungen

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Der Plan fordert Anmeldung mit Passwort und zweitem Faktor, Rollen und Bereiche, OIDC-fähig. fastapi-users ist im Wartungsmodus.

**Entscheidung:** Eigenes Modul `auth`: serverseitige Sitzungen in Postgres (Cookie `__Host-ba_session`, HttpOnly, Secure, SameSite=Strict; in der DB nur SHA-256 des Tokens), Argon2id über pwdlib, TOTP über pyotp mit Schutz gegen Wiederverwendung, 10 Wiederherstellungscodes zu 80 Bit, TOTP-Geheimnisse AES-256-GCM-verschlüsselt. CSRF-Schutz über Sec-Fetch-Site/Origin und Synchronizer-Token. Sperre nach 5 Fehlversuchen je Konto, für Passwort und zweiten Faktor getrennt gezählt.

**Alternativen:** externer Identity Provider per OIDC (RAM, Betrieb); JWT-Bearer (kein Widerruf, XSS).

**Folgen:** Bekannte Risiken für M9: Kontosperre als DoS (Limit je IP fehlt) und Trust on First Use bei der TOTP-Einrichtung (Einrichtungscode vor Echtbetrieb).

**Nachtrag (11.12.2026, Frontend-Runde 2, PR 5 `password-change`, per Dialog):** Jede Person ändert ihr Passwort selbst auf der Seite „Passwort ändern“. Die Seite ist verlinkt mit dem Schlüssel neben „Abmelden“ und auf dem Handy unter „Mehr“.
- **Bestätigung:** mit dem bisherigen Passwort (`POST /api/auth/password`), nur in einer vollständigen Sitzung, mit CSRF-Token und Origin.
- **Fehlversuche:** Ein falsches bisheriges Passwort zählt wie ein falscher Login, für die Adresse und für das Konto, und sperrt das Konto ebenso.
- **Regeln:** wie beim Anlegen, 12 bis 128 Zeichen; das neue muss sich vom bisherigen unterscheiden.
- **Sitzungen:** Danach enden alle anderen Sitzungen der Person, die aktuelle bleibt.
- **Weiter nur per CLI:** das Passwort einer anderen Person (`set-password`). Dabei enden alle Sitzungen.
