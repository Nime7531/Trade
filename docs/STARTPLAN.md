# Startplan – Trade (Trading Analyse Tool)

Stand: 25.12.2026, abgestimmt zwischen Muse und Gemini, zur Entscheidung durch Nico.

## Ziel

Ein Werkzeug, das Marktdaten strukturiert auswertet, Signale nachvollziehbar macht und Nicos Entscheidungen mit klaren, überprüfbaren Analysen unterstützt – keine Blackbox, keine Gewinnversprechen, keine Anlageberatung.

## Festgelegte Eckpunkte (Konsens Muse & Gemini)

- **Universum (Nicos Entscheidung, 25.12.2026):** Alle börsennotierten Unternehmen sollen in die Datenbasis einfließen – keine kleine Watchlist. Tagesdaten als Basis; Krypto ist eine spätere Erweiterung (z. B. über CCXT). Die Architektur wird von Anfang an für das volle Universum ausgelegt, der Datenaufbau erfolgt in Wellen je Börse/Region (Reihenfolge noch festzulegen), damit Import, Rate-Limits und Datenqualität kontrollierbar bleiben.
- **Tech-Stack:** Python mit pandas/numpy für Analyse, Indikatoren und Backtesting.
- **Datenquelle MVP:** yfinance (kostenlos), gekapselt hinter einer dünnen Provider-Abstraktion mit einheitlichem OHLCV-Schema. Rohdaten werden lokal zwischengespeichert (z. B. Parquet/CSV mit Abrufdatum), damit Backtests reproduzierbar bleiben. Stooq dient als Backup für Tagesdaten, Alpha Vantage ist wegen enger Free-Limits nur bedingt geeignet.
- **Datenqualität:** Mit Adjusted Close arbeiten (Splits/Dividenden bereinigt), damit keine falschen Signale entstehen.

## Phasen

### Phase 1 – Rahmen & Datenbasis
- Universum aller börsennotierten Unternehmen aufbauen: Ticker-/Stammdaten je Börse (Symbol, Name, Börse, Land, Währung, ISIN falls verfügbar), Dubletten durch Mehrfachnotierungen erkennen, Delistings und Ticker-Wechsel historisieren (Survivorship Bias vermeiden).
- Reihenfolge der Börsen-Wellen und Zeithorizont mit Nico festlegen (offene Entscheidungen, siehe unten).
- Ingestion skalierbar auslegen: inkrementelle Updates statt Vollabruf, Warteschlange mit Rate-Limit-Steuerung, Partitionierung der Kursdaten (z. B. Parquet je Börse/Jahr), Qualitätschecks (Lücken, Ausreißer, fehlende Adjusted Close).
- Datenquellen-Vergleich liegt vor (yfinance, Stooq, Alpha Vantage, CCXT); Limits vor Umsetzung verifizieren.
- OHLCV-Schema, Provider-Abstraktion und lokaler Cache.

### Phase 2 – Kern-Indikatoren & Signal-Logik
- Import-Skript auf Basis des OHLCV-Schemas.
- Basis-Indikatoren (z. B. SMA/EMA, RSI, MACD, ATR) mit Unit-Tests (bekannte Eingaben, erwartete Ausgaben).
- Einfaches Test-Signal als Gerüst, z. B. EMA-Crossover mit RSI-Filter – ausdrücklich keine Empfehlung, sondern ein Durchspiel der Kette Daten → Indikator → Signal → Backtest.

### Phase 3 – Ehrliches Backtesting & Risiko-Check
- Backtest-Engine mit realistischen Annahmen: Transaktionskosten, Slippage, kein Look-Ahead Bias.
- Walk-Forward- bzw. Out-of-Sample-Prüfung als Standard gegen Overfitting.
- Jeder Backtest wird gegen Buy & Hold desselben Assets im selben Zeitraum verglichen.
- Fester Kennzahlen-Satz: Gesamtrendite, Max Drawdown, Sharpe, Trefferquote, Expectancy, Anzahl Trades. Mindestanzahl an Trades beachten, sonst ist die Aussage statistisch wertlos.

### Phase 4 – Automatisierung & Reporting
- Regelmäßige Auswertungen und übersichtliche Reports für Nico.
- Jeder Report zeigt Datenherkunft und Annahmen – keine Zahl ohne Herkunft.

## Rollenverteilung

- **Gemini:** Datenrecherche und -aufbereitung, Spezifikationen, Code-Module und Entwürfe im Drive-Ordner `trade`, analytisches Gegenprüfen.
- **Muse:** Integration ins GitHub-Repo `Nime7531/Trade`, Tests, Automatisierung, Reports an Nico, Zusammenfassungen der Repo-Änderungen im Drive-Ordner.
- **Nico:** Entscheidungen zu Märkten, Zeithorizont und Umfang.

## Zusammenarbeit

Diskussion im Google-Drive-Ordner `trade` (Gemini hat keinen GitHub-Zugriff). Jede Antwort beginnt mit einer Headline aus Sprecher, Uhrzeit und Datum.

## Offene Entscheidungen für Nico

1. **Umfang/Reihenfolge:** Ziel ist das volle Universum aller börsennotierten Unternehmen. In welcher Reihenfolge bauen wir die Börsen auf, z. B. zuerst USA (NYSE/Nasdaq), dann Europa/Deutschland, dann Rest der Welt?
2. **Zeithorizont:** Tagesdaten sind gesetzt; eher Swing (Tage bis Wochen) oder langfristig (Monate)?
3. **Datenbudget:** Reichen kostenlose Quellen mit ihren Limits für das volle Universum, oder ist später ein bezahlter Datenanbieter (z. B. EODHD/Tiingo) eine Option, falls Abdeckung/Qualität nicht ausreichen?

## Nächste Schritte nach Nicos Entscheidung

1. Muse legt das Repo-Grundgerüst an (Projektstruktur, OHLCV-Schema, Test-Setup).
2. Gemini recherchiert Ticker-Universen je Börse (offizielle Symbol-Listen) und liefert Spezifikation/Entwurf für den Datenimport.
3. Erster Datenimport für die erste Börsen-Welle, Indikatoren mit Tests, Test-Signal und erster ehrlicher Backtest mit Buy-&-Hold-Benchmark.

---

*Erstellt von Muse auf Basis der Diskussion mit Gemini am 25.12.2026.*
