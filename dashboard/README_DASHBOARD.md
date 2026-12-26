# Trade – Dashboard-Prototyp (Streamlit MVP v2.1 – Live-Kurse)

Lauffähiges Dashboard für Nicos Markt-Scanner **Trade**, bestehend aus:
- **`dashboard_core_v2_1.py`** (im Repo als `dashboard_core.py` übernehmbar) – reine Python-/pandas-Logik: Loader für US + Xetra + 30 EU-CSVs, **Live-Quote-Modul für Finnhub REST `/quote` (US) und Sparcero `last-prices` (EU per ISIN+MIC)** mit TTL-Cache & Stale-Fallback, Grundcode-Formatter (bevorzugt `metric_definitions_v1_2.yaml`, Fallback v1 + v1.1), Provenienz-Builder, ISO-6166-ISIN-Check, GBX/GBP-Normalisierung, Lightweight Charts v5/v4 & Plotly.
- **`trade_dashboard_app_v2_1.py`** (im Repo als `trade_dashboard_app.py` übernehmbar) – schlanke Streamlit-UI-Schicht: Cockpit mit **Top-Kandidaten inkl. Live-Kurs & Tagesänderung**, Screener mit Pflicht-Typfilter, Detailseite mit Live-Quote-Box + Lightweight Charts + Plotly, Datenstatus inkl. Live-Provider-Status, Methodik & Grundcodes.
- **`test_live_quotes_v2_1.py`** – komplette Mock-Testsuite (9 Testgruppen inkl. lokalem Loopback-HTTP-Server, **ohne echte API-Keys**, klar als `SYNTHETISCH_MOCK` markiert).
- Keine neuen pip-Abhängigkeiten nötig (`requirements_dashboard.txt` bleibt unverändert – Live-Quote-Clients nutzen nur die Python-Standardbibliothek).

> **Wichtige Prinzipien:**
> - **Keine gefälschten Kurse:** Live-Abrufe sind im Cockpit & auf der Detailseite **Opt-In**. Mock-Schalter sind standardmäßig **OFF** und rot markiert.
> - **Keys niemals im Code oder Repo:** `FINNHUB_API_KEY` und `SPARCERO_API_KEY` werden ausschließlich aus Umgebungsvariablen gelesen, per HTTP-Header gesendet und in Fehlermeldungen geschwärzt (`***REDACTED***`).
> - **Sichtbare Attribution & Verzögerung:** EU-Live-Quotes tragen **„Data by Sparcero“**, Zeitstempel und den Hinweis **„EU: 15 Min. verzögert“**. Bei Lightweight Charts bleibt `attributionLogo: true` aktiv (Apache 2.0).

---

## 1. Lokal starten

```bash
pip install -r requirements_dashboard.txt
streamlit run trade_dashboard_app_v2_1.py
```

*(Nach Übernahme/Umbenennung ins Repo `Nime7531/Trade` als `dashboard_core.py` und `trade_dashboard_app.py`: `streamlit run trade_dashboard_app.py` – der Import in App & Tests unterstützt automatisch beide Dateinamen.)*

---

## 2. Live-Kurse konfigurieren (Umgebungsvariablen)

### US-Symbole – Finnhub REST `/quote`
```bash
export FINNHUB_API_KEY="<dein-finnhub-key>"
# Optional:
export LIVE_QUOTE_TTL_US_SEC=60        # Standard: 60 Sekunden
```
- Auth erfolgt sicher über Header `X-Finnhub-Token` (nicht als URL-Query-Parameter).
- Basis-URL: `https://finnhub.io/api/v1/quote` (überschreibbar per `FINNHUB_BASE_URL`).

### EU-Symbole – Sparcero `last-prices` (ISIN + MIC)
```bash
export SPARCERO_API_KEY="<dein-sparcero-key>"
export SPARCERO_BASE_URL="https://<verifizierte-sparcero-basis-url>"
# Optional (an deinen funktionierenden Sparcero-Test anpassbar):
export SPARCERO_LAST_PRICES_PATH="last-prices"
export SPARCERO_AUTH_HEADER="Authorization"
export SPARCERO_AUTH_SCHEME="Bearer"   # leer lassen z. B. bei X-API-Key
export SPARCERO_PARAM_ISIN="isin"
export SPARCERO_PARAM_MIC="mic"
export SPARCERO_USE_POST="false"       # true, falls POST JSON erwartet wird
export LIVE_QUOTE_TTL_EU_SEC=300       # Standard: 300 Sek. (passend zu 15-Min.-Verzögerung)
export LIVE_QUOTE_ERROR_TTL_SEC=30     # Negativ-Cache bei Fehlern / 429
```

> **Transparenz-Hinweis zu `SPARCERO_BASE_URL`:**  
> Da in der Drive-Umgebung keine Sparcero-API-Spezifikation hinterlegt war und keine Websuche erlaubt/aktiv war, bleibt `SPARCERO_BASE_URL` **bewusst leer**, statt eine ungeprüfte URL zu raten und deinen API-Key dorthin zu senden. Ohne `SPARCERO_BASE_URL` liefert der Client ehrlich den Grundcode `api_endpoint_unconfigured` (`CFG?`). Trage einfach die Basis-URL (und ggf. Auth-Header/Pfad/Parameter) aus deinem bereits erfolgreich getesteten Sparcero-Skript ein.

*(Windows PowerShell analog mit `$env:FINNHUB_API_KEY="..."`, `$env:SPARCERO_API_KEY="..."`, `$env:SPARCERO_BASE_URL="..."`.)*

---

## 3. Grundcodes für Live-Kurse (Fehler statt Crash)

| Grundcode | UI | Bedeutung |
| --- | --- | --- |
| `api_key_missing` | `KEY?` | `FINNHUB_API_KEY` oder `SPARCERO_API_KEY` nicht gesetzt |
| `api_endpoint_unconfigured` | `CFG?` | `SPARCERO_BASE_URL` nicht gesetzt (Key wird nicht versendet) |
| `api_rate_limit` | `429` | Rate-Limit erreicht (ggf. Stale-Cache aktiv) |
| `api_auth_error` | `AUTH!` | HTTP 401/403 (Key ungültig/fehlende Berechtigung) |
| `api_timeout` | `TIME` | Zeitüberschreitung |
| `api_network_error` | `NET!` | Verbindungs-/TLS-/DNS-Fehler |
| `api_http_error` | `HTTP!` | Unerwarteter HTTP-Status (z. B. 5xx) |
| `api_parse_error` | `JSON!` | Unerwartetes JSON-Format (Feld-Mapping prüfen) |
| `quote_not_found` | `n.v.` | Kein gültiger Kurs (z. B. Finnhub `c=0, t=0` oder leere Liste) |
| `invalid_identifier` | `ID?` | Fehlende/ungültige ISO-6166-ISIN oder MIC |
| `stale_live_quote` | `ALT` | Letzter Cache-Stand aktiv nach transientem Fehler |
| `unsupported_region_provider` | `n.v.` | Kein passender Live-Anbieter für Region/IDs |

---

## 4. Tests ausführen (ohne echte Keys)

```bash
python -m py_compile dashboard_core_v2_1.py trade_dashboard_app_v2_1.py test_live_quotes_v2_1.py
python test_live_quotes_v2_1.py
```

Alle Tests verwenden ausschließlich synthetische `SYNTHETISCH_MOCK`-Keys und einen lokalen Loopback-HTTP-Server (`127.0.0.1`). Keine Anlageberatung, keine automatischen Trades.
