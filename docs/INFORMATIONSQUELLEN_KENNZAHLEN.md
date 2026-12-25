# Informationsquellen & Kennzahlen institutioneller Anleger

Stand: 25.12.2026, erstellt von Muse für das Projekt Trade (Nico, Gemini, Muse).

## Wichtige Einordnung

„Die großen Investmentbanker“ sind keine einheitliche Gruppe. In der Praxis überschneiden sich die Informationsquellen von:

- **Investment Banking / M&A:** Unternehmensbewertung (Trading Comps, Precedent Transactions, DCF, LBO, Sum-of-the-Parts)
- **Equity Research (Sell-Side):** Gewinnschätzungen, Kursziele, Branchen- und Unternehmensmodelle
- **Buy-Side / Hedgefonds:** Fundamentalanalyse, Faktoren, Ereignisse, Positionierung
- **Quantitative Fonds:** systematische Faktoren (Value, Momentum, Quality, Size, Low Volatility) plus alternative Daten
- **Trader:** Liquidität, Volatilität, Optionen, Orderflow, Makro und Ereignisse

Für unser Tool heißt das: Wir brauchen nicht nur Kurse, sondern eine Datenbasis aus Stammdaten, Fundamentaldaten, Schätzungen, Markt-/Positionierungsdaten, Ereignissen und Makro – jeweils mit Veröffentlichungsdatum, damit Backtests nur Informationen nutzen, die zum jeweiligen Zeitpunkt tatsächlich bekannt waren (Point-in-Time, kein Look-Ahead).

---

## 1. Stammdaten und Marktdaten

- Unternehmensname, Ticker, Börse, Land, Hauptsitz, ISIN, Währung, Sektor/Branche (z. B. GICS)
- Wertpapiertyp (Stammaktie, ETF, Vorzugsaktie, SPAC usw.), Primär-/Mehrfachnotierung
- Kursdaten: Open, High, Low, Close, Adjusted Close, Volumen (OHLCV)
- Aktienanzahl (basic/diluted), Free Float, Marktkapitalisierung
- Enterprise Value (Marktkap. + Schulden − Cash, inkl. Minderheiten/Leasing je nach Definition)
- Liquidität: durchschnittliches Handelsvolumen (ADV), Geld-Brief-Spanne, Free-Float-Anteil
- Beta, Volatilität (historisch/implizit), Korrelationen zu Markt/Sektor
- Indexzugehörigkeit (z. B. S&P 500, DAX, MSCI) und Änderungen daran

## 2. Gewinn- und Verlustrechnung (GuV)

Rohdaten, quartalsweise und jährlich, jeweils mit Periodenende und Veröffentlichungsdatum:

- Umsatz (gesamt und nach Segmenten/Regionen), Umsatzwachstum
- Herstellungskosten, Bruttogewinn
- F&E-Kosten, Vertriebs-/Verwaltungskosten (SG&A)
- EBITDA, EBIT (operatives Ergebnis), Abschreibungen (D&A)
- Zinsaufwand/-ertrag, sonstige Erträge/Aufwendungen
- Ergebnis vor Steuern, Steuern, effektiver Steuersatz
- Nettogewinn, Gewinn je Aktie (EPS basic/diluted, berichtet und bereinigt/adjusted)
- Aktienbasierte Vergütung (Stock-Based Compensation), Einmaleffekte (Restrukturierung, Wertminderungen)
- Segmentergebnisse, Auftragseingang/Order Backlog (wo relevant)

## 3. Bilanz

- Zahlungsmittel und Äquivalente, kurzfristige Anlagen
- Forderungen, Vorräte, sonstiges Umlaufvermögen
- Sachanlagen (PP&E), immaterielle Vermögenswerte, Goodwill
- Gesamtvermögen
- Kurz- und langfristige Schulden, Leasingverbindlichkeiten, Pensionsverpflichtungen
- Verbindlichkeiten aus Lieferungen und Leistungen, sonstige Verbindlichkeiten
- Eigenkapital, einbehaltene Gewinne, Minderheitenanteile
- Buchwert je Aktie, materieller Buchwert (Tangible Book Value)
- Nettofinanzschulden (Net Debt)

## 4. Kapitalflussrechnung (Cashflow)

- Operativer Cashflow (CFO)
- Investitionen (CapEx), Free Cash Flow (FCF = CFO − CapEx)
- Akquisitionen/Verkäufe von Unternehmensteilen
- Dividenden, Aktienrückkäufe, Aktienemissionen
- Aufnahme/Tilgung von Schulden
- Cash Conversion (FCF im Verhältnis zu EBITDA/Nettogewinn)

## 5. Abgeleitete Kennzahlen (Ratios)

### Profitabilität und Qualität
- Brutto-, EBITDA-, EBIT- und Nettomarge
- ROE, ROA, ROIC, ROCE, Gross Profit / Assets
- Kapitalumschlag, DuPont-Zerlegung des ROE
- Accruals (Gewinnqualität: Nettogewinn vs. operativer Cashflow)
- Piotroski F-Score, Altman Z-Score (Distress-Risiko; nicht für Banken/Versicherer)

### Wachstum
- Umsatz-, EBITDA-, EBIT-, EPS- und FCF-Wachstum (YoY, QoQ, CAGR über 3/5 Jahre)
- Organisches vs. akquisitionsgetriebenes Wachstum, Währungseffekte

### Verschuldung und Liquidität
- Net Debt / EBITDA, Debt / Equity, Interest Coverage (EBIT/Zinsaufwand)
- Current Ratio, Quick Ratio, Cash Ratio
- Fälligkeitsprofil der Schulden, Kreditratings, Credit Spreads

### Effizienz / Working Capital
- Forderungslaufzeit (DSO), Lagerumschlag/-dauer (DIO), Verbindlichkeitenlaufzeit (DPO)
- Cash Conversion Cycle

### Kapitalallokation
- Dividendenrendite, Ausschüttungsquote (Payout Ratio)
- Rückkaufquote (Buyback Yield), Verwässerung durch neue Aktien/SBC
- CapEx-Intensität (CapEx/Umsatz), F&E-Intensität

## 6. Bewertung (Valuation)

### Multiples (Trailing LTM und Forward)
- KGV (P/E), PEG, Gewinnrendite (Earnings Yield)
- EV/EBITDA, EV/EBIT, EV/Umsatz, EV/FCF
- KUV (P/S), KBV (P/B, P/Tangible Book), KCV (P/CF), P/FCF, FCF-Rendite
- Dividendenrendite, Gesamtausschüttungsrendite (Dividende + Rückkäufe)

### Bewertungsmethoden der Investmentbanken
- **Trading Comps:** Multiples vergleichbarer börsennotierter Unternehmen
- **Precedent Transactions:** Multiples aus vergangenen M&A-Deals, Kontrollprämien
- **DCF:** prognostizierte Free Cash Flows, WACC (Beta, risikofreier Zins, Marktrisikoprämie, Kapitalstruktur), Terminal Value (ewiges Wachstum oder Exit-Multiple), Sensitivitäten
- **LBO-Analyse:** Kaufpreis bei Fremdfinanzierung, Ziel-IRR, Schuldenabbau
- **Sum-of-the-Parts:** Segmente einzeln bewerten
- **Dividend Discount / Residual Income:** v. a. für Banken, Versicherer, Versorger

## 7. Analystenschätzungen und Erwartungen

- Konsensschätzungen für Umsatz, EBITDA, EBIT, EPS (nächstes Quartal/Jahr, Folgejahre)
- Anzahl der Analysten, Streuung der Schätzungen, Kursziele und Empfehlungen
- Revisions: Hoch-/Runterstufungen der Schätzungen im Zeitverlauf (Revision Momentum)
- Earnings Surprise: berichtet vs. erwartet, Guidance des Managements und deren Änderungen
- „Whisper Numbers“ und Positionierung vor Quartalszahlen (schwer messbar, eher qualitativ)

## 8. Eigentümer, Positionierung und Markt-Mikrostruktur

- Institutionelle Beteiligungen und Veränderungen (z. B. 13F-Filings in den USA, Meldeschwellen in EU/DE)
- Insiderkäufe/-verkäufe (z. B. Form 4), Cluster-Käufe mehrerer Insider
- Short Interest, Short Quote, Leihkosten für Aktien (Borrow Fee), Days to Cover
- Optionen: implizite Volatilität, IV-Skew, Put/Call-Ratio, Open Interest, ungewöhnliches Optionsvolumen
- ETF-Flows und Index-Aufnahmen/-Abstiege (Rebalancing-Effekte)
- Block-Trades, Dark-Pool-Volumen (wo verfügbar)

## 9. Ereignisse und Nachrichten

- Quartalszahlen-Termine und -Berichte, Earnings Calls (Transkripte, Ton/Sentiment)
- Ad-hoc-Meldungen, Gewinnwarnungen, Guidance-Änderungen
- M&A, Spin-offs, Kapitalerhöhungen, Rückkaufprogramme, Dividendenankündigungen
- Managementwechsel, Rechtsstreitigkeiten, regulatorische Entscheidungen
- Produktzyklen, Patente, Zulassungen (z. B. FDA bei Pharma), Großaufträge
- Nachrichten-Sentiment und -Volumen (NLP über News/Transkripte)

## 10. Makroökonomie und Marktumfeld

- Leitzinsen, Renditekurve, Realzinsen, Kreditspreads (Investment Grade/High Yield)
- Inflation (CPI/PPI), Arbeitsmarkt, BIP, PMI/Einkaufsmanagerindizes, Einzelhandelsumsätze
- Wechselkurse, Rohstoffpreise (Öl, Gas, Metalle, Agrar) als Kosten-/Erlöstreiber
- Sektor-Rotation, Marktbreite (Advance/Decline), Volatilitätsindizes (z. B. VIX)
- Länder-/Politikrisiken, Zölle, Steuern, Regulierung

## 11. Technische Analyse und Faktoren

- Trend: gleitende Durchschnitte (SMA/EMA), MACD, ADX, relative Stärke vs. Markt/Sektor
- Momentum (z. B. 12-1-Monats-Rendite), kurzfristige Umkehr (Reversal)
- RSI, Stochastik, Bollinger-Bänder, ATR
- Volatilität, Drawdowns, Unterstützung/Widerstand, Volumenprofile
- Faktoren (akademisch und institutionell): Market, Size, Value, Momentum, Quality/Profitability, Investment (Asset Growth), Low Volatility, Dividend Yield

## 12. Alternative Daten (v. a. Hedgefonds/Quant)

- Kredit-/Debitkartentransaktionen (Konsumausgaben in Echtzeit)
- Satelliten-/Geodaten: Parkplatzfrequenz, Öl-Lagerbestände, Schiffsverkehr, Ernteerträge
- Web-/App-Daten: Traffic, Downloads, aktive Nutzer, Preise und Verfügbarkeit in Online-Shops
- Standort-/Foot-Traffic-Daten für Einzelhandel und Restaurants
- Stellenanzeigen (Hiring Velocity), Mitarbeiterbewertungen
- Patentdaten, Lieferketten-/Fracht-/Importdaten, Wetterdaten
- Social-Media- und Suchtrends, Sentiment

Wichtig: Alternative Daten sind teuer, oft lizenz- und datenschutzrechtlich heikel und nur nützlich, wenn sie besser sind als das, was der Markt schon erwartet. Für unser MVP sind sie kein Startpunkt, sondern eine spätere Ausbaustufe.

## 13. Branchen-KPIs (Auswahl)

| Branche | Wichtige KPIs / Bewertungsmaßstäbe |
|---|---|
| Banken | NIM (Nettozinsmarge), Cost-Income-Ratio, CET1-Quote, NPL-Quote, Kreditkosten, ROE/ROTE, P/B vs. ROE |
| Versicherer | Combined Ratio, Schaden-/Kostenquote, Solvency Ratio, Embedded Value, Prämienwachstum |
| Software/SaaS | ARR/MRR, Net Revenue Retention, Churn, CAC Payback, Rule of 40, RPO, EV/ARR, EV/Umsatz |
| Einzelhandel | Same-Store-Sales (Comps), Umsatz pro Fläche, Lagerumschlag, Bruttomarge, Flächenwachstum |
| Telekom | ARPU, Kundennettozuwachs, Churn, CapEx-Intensität, Net Debt/EBITDA, EV/EBITDA |
| REITs/Immobilien | FFO/AFFO, NOI, Leerstandsquote, WALT, LTV, Cap Rate, P/FFO, P/NAV |
| Airlines | RASK/CASK, Auslastung (Load Factor), Flottenalter, Lease-bereinigte Verschuldung, EV/EBITDAR |
| Energie/Rohstoffe | Produktion, realisierte Preise, Reserven und Reserve Replacement, Förderkosten, EV/EBITDA, NAV |
| Versorger | Regulierte Asset Base (Rate Base), erlaubte vs. erzielte Eigenkapitalrendite, CapEx-Pläne |
| Pharma/Biotech | Pipeline-Phasen, Zulassungswahrscheinlichkeiten, Patentabläufe, F&E-Quote, Umsatz je Produkt |
| Halbleiter | Auslastung, Book-to-Bill, Lagerbestände, Design Wins, Bruttomarge |
| Industrie | Auftragseingang, Book-to-Bill, Backlog, Kapazitätsauslastung, Preis/Kosten-Spreads |
| Medien/Internet | MAU/DAU, Abonnenten, ARPU, Engagement, Werbeumsatz je Nutzer |
| Restaurants | Same-Store-Sales, Umsatz je Standort (AUV), Restaurant-Level-Margin, Standortwachstum |
| Asset Manager | AUM, Nettozuflüsse, Fee Rate, Performance Fees |

## 14. Governance, ESG und Datenqualität

- Eigentümerstruktur, Stimmrechtskonzentration, Streubesitz
- Vorstand/Aufsichtsrat, Vergütung, Interessenkonflikte, Related-Party-Transaktionen
- Wirtschaftsprüfer, Testat, Restatements (nachträgliche Korrekturen von Abschlüssen)
- ESG-Ratings und Kontroversen (für viele institutionelle Anleger ein Filterkriterium)

---

## Priorisierung für unser Projekt Trade

### Stufe 1 – Muss (MVP-Datenbasis)
Stammdaten/Universum, OHLCV + Adjusted Close, Aktienanzahl/Marktkap., GuV, Bilanz, Cashflow (quartalsweise, Point-in-Time), abgeleitete Kennzahlen (Margen, ROE/ROIC, Wachstum, Verschuldung, Liquidität), Bewertungs-Multiples (KGV, EV/EBITDA, EV/Umsatz, KBV, FCF-Rendite, Dividendenrendite), technische Indikatoren und Faktoren (Momentum, Value, Quality, Size, Low Vol).

### Stufe 2 – Soll (nach MVP)
Analystenschätzungen und Revisionen, Earnings Surprises/Guidance, Insider- und institutionelle Beteiligungen, Short Interest, Optionen/IV, Ereignisse/Nachrichten-Sentiment, Makro-Serien, Branchen-KPIs der wichtigsten Sektoren.

### Stufe 3 – Kann (Ausbaustufe)
Alternative Daten (Karten-, Web-/App-, Satelliten-, Standortdaten), Orderflow/Dark Pools, detaillierte ESG-Daten, DCF-/Comps-Modelle als eigene Analyse-Schicht.

## Datenregeln, die wir von Anfang an einhalten

1. **Point-in-Time:** Jeder Fundamentaldaten-Satz speichert Periodenende und Veröffentlichungsdatum. Backtests dürfen nur Daten verwenden, die zum Signalzeitpunkt öffentlich waren.
2. **Berichtet vs. bereinigt:** GAAP/IFRS-Werte und Adjusted-Werte getrennt speichern, Einmaleffekte kennzeichnen.
3. **Währung und Einheiten:** Berichtswährung und Skalierung (Tausend/Millionen) immer mitführen, Wechselkurse für Vergleiche hinterlegen.
4. **Restatements:** Korrigierte Abschlüsse als neue Version speichern, Original nicht überschreiben.
5. **Branchenlogik:** Kennzahlen nur dort anwenden, wo sie sinnvoll sind (z. B. kein EV/EBITDA für Banken, kein KGV für REITs – dort FFO/AFFO).
6. **Herkunft:** Jede Zahl mit Quelle und Abrufdatum, keine Zahl ohne Herkunft im Report.

---

*Erstellt von Muse, 25.12.2026. Diskussionsgrundlage für Nico und Gemini – Ergänzungen und Korrekturen willkommen.*
