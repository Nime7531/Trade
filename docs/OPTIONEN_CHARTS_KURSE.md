# Optionen Charts & Kurse – Wuschels Vergleich, 25.12.2026

Kurzfassung: Lightweight Charts für den Kurschart, Plotly als Ergänzung, EODHD bleibt Kursquelle, TradingView nur Widget/Alert-Kanal, nie Datenbasis.

## Chart-Bibliotheken
- Lightweight Charts (Apache 2.0): TradingView-Bediengefühl, Canvas, Candlesticks, Overlays, ab v5 Multi-Pane (Volumen/RSI/MACD), Indikatoren in Python rechnen. Streamlit-Community-Komponente v5. Pflicht: TradingView-Attribution + Link, Logo-Option an lassen.
- Plotly (MIT): Ergänzung für Analyse-Charts (Bewertungsbänder, Heatmaps, Streudiagramme), nativ Streamlit, kein TradingView-Gefühl.
- Altair/Bokeh: Kurscharts Handarbeit, kein Vorteil. ECharts (Apache 2.0): stark, aber JS/Umweg in Streamlit, später eigenes Frontend.
- Highcharts Stock: Lizenzfalle (nur persönlich frei, sonst ~370–732 $/Jahr) – nicht nehmen. ApexCharts: Lizenzschwelle – nicht nehmen. mplfinance: nur statische Export-Grafiken.

## Kursquellen neben EODHD
EODHD EOD 19,99 €/Monat: Bulk je Börse 100 Calls, 30+ Jahre, Dividenden/Splits, 60+ Börsen inkl. Xetra. Schwäche: Löschpflicht nach Abo-Ende.
- Tiingo Power 30 $/Monat: beste US-Bereinigung, aber nur USA/China, kein Bulk.
- Massive (Polygon) Starter 29 $/Monat: Grouped Daily ein Call für alle US-Tagesbalken, nur splitbereinigt, nur USA.
- Twelve Data: kein Bulk, Welle 1 zu langsam/teuer. FMP: kein Vorteil als Kursquelle. Alpha Vantage/Stooq/yfinance: ungeeignet.
- Deutsche Börse MiFIR verzögert kostenlos, kein Historien-Archiv – später Gratis-Zusatz Europa.
- EZB-FX-Referenzkurse: kostenlos, Historie seit 1999 – klare Ergänzung für Währungsumrechnung.

## TradingView legal
Widgets erlaubt mit Branding, nur Anzeige. Advanced Charts kostenlos nur öffentlich + Attribution – privates Dashboard verletzt Bedingungen, raus. Pine-Alerts/Webhooks ab Essential 12,95 €/Monat als Signal-Kanal erlaubt, Grenzen beachten (kein Auto-Handel, Alert-Limits). MCP nur persönlich. Scraping/inoffizielle APIs/Bulk: verboten.

## Empfehlung
Lightweight Charts v5 (Attribution an) + Plotly; EODHD EOD-Plan + EZB-FX. Plan B Kurse: Massive Starter oder Tiingo Power (Europa fällt weg). Optional später TradingView-Widget/Alerts als Ergänzung.
