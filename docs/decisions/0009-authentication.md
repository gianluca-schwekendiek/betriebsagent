# 0009 Anmeldung und Sitzungen

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Der Plan fordert Anmeldung mit Passwort und zweitem Faktor, Rollen und Bereiche, OIDC-fähig. fastapi-users ist im Wartungsmodus.

**Entscheidung:** Eigenes Modul `auth`: serverseitige Sitzungen in Postgres (Cookie `__Host-ba_session`, HttpOnly, Secure, SameSite=Strict; in der DB nur SHA-256 des Tokens), Argon2id über pwdlib, TOTP über pyotp mit Schutz gegen Wiederverwendung, 10 Wiederherstellungscodes zu 80 Bit, TOTP-Geheimnisse AES-256-GCM-verschlüsselt. CSRF-Schutz über Sec-Fetch-Site/Origin und Synchronizer-Token. Sperre nach 5 Fehlversuchen je Konto, für Passwort und zweiten Faktor getrennt gezählt.

**Alternativen:** externer Identity Provider per OIDC (RAM, Betrieb); JWT-Bearer (kein Widerruf, XSS).

**Folgen:** Bekannte Risiken für M9: Kontosperre als DoS (Limit je IP fehlt) und Trust on First Use bei der TOTP-Einrichtung (Einrichtungscode vor Echtbetrieb).
