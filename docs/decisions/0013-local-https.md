# 0013 Lokales HTTPS

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Sitzungs-Cookies sind `Secure` mit Präfix `__Host-`; n8n setzt in M2 ebenfalls Secure-Cookies.

**Entscheidung:** Caddy liefert lokal `https://localhost:8443` mit seiner internen CA aus (`SITE_ADDRESS`, Standard `localhost:8443`), nur an `127.0.0.1` gebunden. Der API-Port wird nicht veröffentlicht. Die CA lässt sich optional im Benutzer-Zertifikatsspeicher vertrauen (README).

**Alternativen:** reines HTTP auf localhost (`__Host-`-Cookies ungeprüft, Ausnahmen für n8n).

**Folgen:** Ohne vertraute CA zeigt der Browser eine Warnung. HSTS kommt erst mit echter Domain (M9).
