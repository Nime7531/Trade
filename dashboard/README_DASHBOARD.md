# Trade – Dashboard-Prototyp (Streamlit MVP v2)

Lauffähiges Code-Skelett für Nicos Markt-Scanner **Trade**, bestehend aus:
- **`dashboard_core.py`** – reine Python-/pandas-Logik (Loader für US + Xetra + 30 EU-CSVs, Grundcode-Formatter aus `metric_definitions_v1.yaml` + v1.1 Addendum, Provenienz-Builder, ISO-6166-ISIN-Check, GBX/GBP-Normalisierung, Qualitäts-/Regressions-Checks, Lightweight-Charts-v5/v4-Generator & Plotly-Analyse-Charts).
- **`trade_dashboard_app.py`** – schlanke Streamlit-UI-Schicht (Cockpit, Screener mit Pflicht-Typfilter, Detailseite mit Lightweight Charts + Plotly, Datenstatus, Methodik & Grundcodes, Stufe-2-Platzhalter).
- **`requirements_dashboard.txt`** – Python-Abhängigkeiten.

> **Wichtiges Prinzip – keine gefälschten Kurse:**  
> Solange keine echten Kursdateien unter `data/prices/` liegen, zeigt das Dashboard **ehrlich `missing_price`-Platzhalter** statt synthetischer Kurse. Für reine UI-Rendering-Tests gibt es auf der Detailseite einen expliziten, standardmäßig **deaktivierten** Schalter `Layout-Test (synthetisch, OFF)`.

---

## 1. Lokal starten

```bash
pip install -r requirements_dashboard.txt
streamlit run trade_dashboard_app.py
```

Empfohlen (optional, für Offline-Betrieb von Lightweight Charts v5):
Lege die pinned Standalone-JS-Datei `lightweight-charts.standalone.production.js` unter `static/` ab. Ohne lokale Datei lädt die App automatisch `unpkg.com/lightweight-charts@5.0.0/...` – und bietet zusätzlich einen **Plotly-Fallback-Schalter**.  
**Lizenzhinweis (Apache 2.0):** `attributionLogo: true` und der sichtbare Link zu TradingView unter dem Chart bleiben standardmäßig **aktiv** (bitte nicht abschalten).

---

## 2. Empfohlene Ordnerstruktur (CSVs & Configs anschließen)

Alle `universum_*.csv`-Dateien (US, Xetra **und** die 30 EU-Dateien) werden automatisch erkannt. Wenn für eine Börse sowohl `universum_<name>.csv` als auch `universum_<name>_enriched.csv` existiert, lädt `dashboard_core.py` **nur die `_enriched`-Version**, um Doppelzählungen zu vermeiden.

```text
Trade/
├── dashboard/
│   ├── dashboard_core.py
│   ├── trade_dashboard_app.py
│   ├── requirements_dashboard.txt
│   └── static/                         # optional: lightweight-charts.standalone.production.js
├── config/
│   ├── metric_definitions_v1.yaml      # Grundcodes, Formeln, UI-Formatierung
│   ├── metric_definitions_v1_1_addendum.yaml  # optional (wird automatisch gemergt)
│   └── scoring_config_v1.yaml          # optional (Methodik-Ansicht)
└── data/
    ├── universe_enriched/              # universum_*_enriched.csv + universum_*.csv + Summary-JSONs
    ├── prototype/
    │   └── anker_kennzahlen.csv        # 50 EDGAR-Anker für Detailseite & Plotly-Analyse-Charts
    └── prices/                         # später: ECHTE Kursdaten (<TICKER>.parquet|.csv)
```

Alternativ kannst du die Pfade per **Umgebungsvariable** auf deinen Drive-Sync-Ordner zeigen lassen (ohne Dateien zu verschieben):

```bash
export TRADE_DATA_DIR="/pfad/zu/trade"
export TRADE_ANCHOR_DIR="/pfad/zu/trade"
export TRADE_CONFIG_DIR="/pfad/zu/trade"
export TRADE_PRICES_DIR="/pfad/zu/prices"
streamlit run trade_dashboard_app.py
```

*(Unter Windows PowerShell entsprechend `$env:TRADE_DATA_DIR="C:\pfad\zu\trade"`.)*

---

## 3. Erwartetes Schema für echte Kursdaten (`data/prices/`)

- Dateiname: `<TICKER>.parquet` oder `<TICKER>.csv` (Fallback: `<YF_SYMBOL>` oder `<ISIN>`).
- Spalten: `date` (`YYYY-MM-DD`), `open`, `high`, `low`, `close`, `adj_close`, `volume`, `currency`.
- **GBX/GBP-Sicherheit:** Kurse mit `currency` = `GBX`/`GBp`/`USX`/`EUX`/`ZAC` werden automatisch mit `0.01` normiert. Springt der Schlusskurs gegenüber dem Vortag um Faktor 80–125× (oder Kehrwert), meldet die App automatisch `ambiguous_currency` (`FX?`).

---

## 4. Kurzer Smoke-Test (ohne Browser/Streamlit)

```bash
python -m py_compile dashboard_core.py trade_dashboard_app.py
python -c "import dashboard_core as c; print('Grundcodes:', len(c.DEFAULT_REASON_CODES))"
```

---

## 5. Bekannte Grenzen dieses MVP-Skeletts

- `anker_kennzahlen.csv` enthält noch keine Spalten `period_end`, `filed_date`, `accession`, `accounting_standard` und `source_tag_used` – die Provenienz-Badges markieren diese Felder daher ehrlich als `im Prototyp nicht exportiert`.
- Die Seiten **Signale / Scanner**, **Peer-Vergleich** und **Backtest-Labor** sowie der **Top-Kandidaten-Slot (1–100)** warten bewusst auf die EOD-Kursquelle (`missing_price`).
- Keine Anlageberatung, keine automatischen Trades.
