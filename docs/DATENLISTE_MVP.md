# Datenliste MVP – Trading-Analyse-Tool (Stand 25.12.2026)

Alle für den Beginn relevanten Daten. Grundlage: Welle 1 USA (13.266 Einträge, 7.563 mit CIK), Welle 2 Xetra (5.613 mit ISIN). Persönliche Nutzung, keine OTC-Werte.

## 1. Stammdaten (Universum)
- Ticker, Unternehmensname, Börse, MIC, Land der Börse
- ISIN (Europa vorhanden, USA zurückgestellt), CIK (USA), WKN (Xetra)
- Wertpapiertyp (Stammaktie, ADR, Vorzugsaktie, ETF, ETN, ETC, REIT, CEF/BDC, MLP, SPAC, Warrant/Right, Anleihe)
- Währung, Primär-/Zweitnotierung, Dual-Listing-Verweis
- Sektor/Branche (SIC), Hauptsitz Stadt/Staat/Land, Gründungsstaat
- Listing-Status (aktiv/delisted), Ticker-Historie, Verifikationsstatus
- Quelle + Abrufdatum je Datensatz

## 2. Marktdaten
- Tageskurse OHLCV je Listing, Adjusted Close (Split/Dividende)
- Schlusskurs für Bewertungskennzahlen (unbereinigt am Stichtag)
- Volumen, 52-Wochen-Hoch/-Tief
- Dividenden (Betrag, Ex-Datum, Zahldatum, Sonderdividenden getrennt)
- Splits (Verhältnis, Datum)
- Aktienzahl aus letztem Filing (Deckblatt), Marktkapitalisierung je Klasse und gesamt

## 3. Fundamentaldaten (Rohdaten aus SEC EDGAR, Point-in-Time)
- GuV: Umsatz, Bruttogewinn, EBIT, EBITDA-Bestandteile, Zinsen, Steuern, Nettogewinn, EPS verwässert/unverwässert
- Bilanz: Aktiva gesamt, Cash, Forderungen, Vorräte, Anlagevermögen, Goodwill, Schulden kurz-/langfristig, Verbindlichkeiten gesamt, Eigenkapital, Minderheiten, Vorzugsaktien (Bilanzwert)
- Cashflow: operativer Cashflow, Capex, Free Cashflow-Bestandteile, Dividenden gezahlt, Aktienrückkäufe, Aktienemissionen
- Je Fakt: Periode, Einheit/Währung, Formular, Filed-Datum, Accession-Nummer
- TTM-Werte (letzte 4 Quartale) und Jahreswerte, Wachstum YoY und CAGR 3–5 Jahre

## 4. Bewertungskennzahlen
- KGV (TTM), KBV, KUV, EV/Umsatz, EV/EBITDA, EV/EBIT, Enterprise Value
- FCF-Rendite, Dividendenrendite, Payout-Quote, Dividendenwachstum
- PEG-Ratio, Earnings Yield
- Historische Bewertungsspanne (eigenes KGV/KBV vs. Vergangenheit und Sektor-Median)

## 5. Qualitäts- und Risikokennzahlen
- Margen: Brutto-, EBIT-, EBITDA-, Netto-, FCF-Marge
- ROE, ROA, ROIC (vs. Kapitalkosten), ROTCE bei Banken
- Cash Conversion (CFO/Nettogewinn), Accruals
- Capex-Intensität (Capex/Umsatz)
- Rückkauf-/Verwässerungsbilanz (Aktienzahl-Veränderung)
- Nettoverschuldung/EBITDA, Zinsdeckung, Current Ratio
- Gewinnstabilität (Margen-/Gewinnschwankung über Zyklus)

## 6. Spezialkennzahlen je Typ
- Banken: Kurs/tangible Book, Nettozinsmarge, Cost-Income, CET1, NPL-Quote, Kreditkosten, Einlagenwachstum
- Versicherungen: Combined/Loss/Expense Ratio, Prämienwachstum, Reserven, Investment Yield
- REITs: Kurs/FFO, Kurs/AFFO, AFFO-Payout, NOI-Wachstum, Belegung
- BDCs: Kurs/NAV, NII/Aktie vs. Dividende, PIK-Anteil, Non-Accrual, Leverage
- CEFs: NAV-Abschlag/-Aufschlag, Ausschüttungsdeckung
- MLPs: Distributable Cash Flow/Einheit, Coverage Ratio
- ETFs: Kostenquote, Volumen, NAV-Auf-/Abschlag, Tracking-Differenz, Ausschüttungsrendite
- Vorzugsaktien: laufende Rendite, Yield to Call/Worst, Call-Termin/-Preis, fix/variabel, kumulativ
- SPACs: Trust-Wert/Aktie, Auf-/Abschlag, Liquidationsfrist, Promote
- Warrants: Strike, Laufzeit, innerer Wert, Zeitwert

## 7. Ereignisse und Aktualität
- Neue Filings (10-K, 10-Q, 20-F, 40-F, 6-K, 8-K) mit Filed-Datum
- 8-K-Flags: Item 2.02 Earnings-Vorschau, Item 4.02 Restatement-Warnung
- Dividendenankündigungen, Splits, Rückkaufprogramme
- Letzte Aktualisierung je Unternehmen/Kennzahl, Qualitätsflag, Fehlwert-Grundcodes

## 8. Später (nicht MVP)
- Analystenschätzungen/Revisionen, Forward-KGV
- Insiderkäufe, institutionelle Beteiligungen, Short Interest
- Sektor-KPIs (Same-Store-Sales, ARPU u. a.)
- Makrodaten, News/Sentiment, Optionsdaten
- ISIN USA (EODHD-Test zurückgestellt), weitere Europa-Börsen (LSE, Euronext, SIX)
