# Kennzahlen-Pipeline Welle 1 (USA) – Wuschels Recherche, 25.12.2026

## Kernaussage
Fundamentaldaten ändern sich nicht alle 12 Stunden, sondern nur bei Filings. Der 12-Stunden-Lauf erkennt neue Filings und berechnet preisabhängige Kennzahlen mit dem letzten Schlusskurs neu. Rohdaten gibt es für US-Reporting-Unternehmen kostenlos und point-in-time-tauglich direkt von der SEC; bezahlt werden muss praktisch nur für saubere Kurse und Komfort-Normalisierung.

## Kennzahlen je Typ
- Stammaktien/ADRs: Marktkapitalisierung, EV, KGV/KBV/KUV, EV/Umsatz, EV/EBITDA, EV/EBIT, FCF-Rendite, Dividendenrendite/Payout, Margen, ROE/ROA/ROIC, Wachstum, Nettoverschuldung/EBITDA, Zinsdeckung, Current Ratio, FCF, Capex/Umsatz, Rückkäufe/Verwässerung, Accruals. ADRs zusätzlich ADS-Verhältnis, Berichtswährung, Gebühren, Quellensteuer; EPS je Stammaktie vs. Kurs je ADS korrigieren. 20-F oft nur jährlich, 6-K ohne XBRL.
- Banken: KGV, KBV/Kurs zu tangible Book, ROTCE, ROE, Nettozinsmarge, Cost-Income, CET1, NPL, Kreditkosten, Einlagenwachstum, Payout. EV/EBITDA/FCF sinnlos.
- Versicherungen: KGV, KBV, ROE, Buchwertwachstum; Combined/Loss/Expense Ratio, Prämienwachstum, Reserven, Investment Yield.
- REITs: Kurs/FFO und /AFFO statt KGV, Dividendenrendite/AFFO-Payout, NAV-Abschlag, NOI-Wachstum, Belegung, Verschuldung/EBITDA. FFO/AFFO oft kein XBRL-Tag.
- BDCs: Kurs/NAV, NII/Aktie vs. Dividende, PIK-Anteil, Non-Accrual, Leverage. CEFs: NAV-Abschlag/-Aufschlag, Ausschüttungsdeckung. MLPs: DCF/Einheit, Coverage, EV/EBITDA.
- ETFs: Kostenquote, Volumen, NAV-Auf-/Abschlag, Tracking-Differenz, Ausschüttungsrendite, Holdings-Konzentration; gehebelte ETFs: Hebel/Reset/Volatilitätsverfall.
- Vorzugsaktien: laufende Rendite, Yield to Call/Worst, Call-Termin/-Preis, fix/variabel, kumulativ, Kreditqualität, Duration.
- SPACs: Trust-Wert/Aktie, Auf-/Abschlag, Frist, Promote. Warrants: innerer Wert, Zeitwert, IV, Strike, Laufzeit.
- Ranking nur innerhalb Typ/Sektor; negative Nenner als „nicht sinnvoll“ markieren.

## Quellenvergleich
- SEC EDGAR (Empfehlung Rohdaten): kostenlos, alle XBRL-Fakten je Emittent in einem Call inkl. Filed-Datum je Fakt = Point-in-Time; Bulk-Archive; 10 Req/Sek, kein Key. Schwächen: rohe Tags, Tag-Wechsel, IFRS bei 20-F, 6-K ohne XBRL. Frames nicht als Primärquelle (mischt Restatements ein).
- EODHD: Fundamentals 10 Calls/Ticker, Plan 59,99 €/Monat; Bulk-Fundamentals nur Extended-Plan; Filed-Datum nicht verlässlich. EOD-Plan 19,99 € für Kurse/Dividenden/Splits.
- Financial Modeling Prep: Starter nur Annual Fundamentals 5 Jahre; volle Daten Premium 69/49 $.
- Alpha Vantage: kostenlos 25 Req/Tag – für Welle 1 ungeeignet, kein Filing-Datum.
- yfinance: inoffiziell, Sperrgefahr, Bedingungen untersagen Massenabruf – keine Pipeline-Basis.
- Stooq: nur Kurse, Bot-Prüfungen – nicht für unbeaufsichtigte Jobs.
- SimFin: ca. 5.000 US-Aktien, Bulk-CSV, ab 15 $/Monat, 24–48h verzögert.
- Fazit: EDGAR als Wahrheit, EODHD EOD für Kurse, optional Fundamentals/SimFin als Abgleich. Anbieter-Kennzahlen nie ungeprüft übernehmen.

## 12-Stunden-Schema
Zwei Läufe, z. B. 06:00 und 18:00 Uhr New Yorker Zeit. Abendlauf: Schlusskurse Bulk, neue Filings, preisabhängige Kennzahlen neu. Morgenlauf: Filings/8-K vom Vorabend/vorbörslich, betroffene Emittenten aktualisieren, letzter Schlusskurs gekennzeichnet. Keine Intraday-Kurse in Fundamentalk ennzahlen.
Neue Filings ohne Pollen: täglicher EDGAR-Index (eine Datei/Börsentag, Filter CIKs + 10-K/10-Q/20-F/40-F/6-K/8-K), Atom-Feed für Morgenlauf, wöchentlicher Bulk-Diff als Sicherheitsnetz. Nur Emittenten mit neuem Filing neu ziehen.
8-K Item 2.02 = Vorschau markieren, Kennzahlen erst mit 10-Q/10-K. Item 4.02 = Warnflag bis Restatement.

## Pipeline
Schichten: Rohdaten unverändert (Quelle/Abrufzeit/Hash) → normalisierte Fakten (Konzept, Wert, Einheit, Periode, Filed-Datum, Formular, Accession) → Statements je Periode → Kennzahlen je Listing/Stichtag (Preisdatum, Accession, Formelversion).
Konzept-Mapping mit priorisierten XBRL-Tag-Listen inkl. IFRS; dimensionale Fakten ausschließen.
TTM: Flussgrößen Summe 4 Quartale; Cashflow kumuliert → Differenzen bilden; Bilanz letzter Stichtag; ROE/ROIC Durchschnittskapital; Periodendauern prüfen.
Formeln versionieren: Marktkapitalisierung Summe Klassen Kurs×Aktienzahl (Deckblatt), EV inkl. Vorzüge/Minderheiten minus Cash, KGV nur bei positivem EPS, FCF = CFO − Capex, ROIC = NOPAT/investiertes Kapital, Dividendenrendite 12 Monate, Sonderdividenden getrennt.
Kurse splitbereinigt für Renditen, unbereinigt für Bewertung am Stichtag. EPS nach Split bereits angepasst – nicht doppelt korrigieren. Währung Stichtags-/Durchschnittskurs, Berichtswährung behalten.
Restatements: zwei Sichten (erstberichtet für Backtests, aktuell für Screening), nichts überschreiben.
Qualitätschecks: Bilanzidentität, Duplikate, Fehlwerte mit Grundcode, Ausreißer, Abdeckungsquote, Anker-Stichprobe. Kennzahlen-Tabelle einzige Schnittstelle zu Berechnungen; Lauf nur erfolgreich wenn Checks durch, sonst alter Stand aktiv.

## Empfehlung, Aufwand, Kosten
Start: SEC EDGAR kostenlos + EODHD EOD 19,99 €/Monat. Kein Fundamentals-Abo nötig.
Erstlauf: Bulk-Archiv ca. 1,4 GB, Filterung Minuten bis <1h; oder 6.000 Calls bei 5/Sek ca. 20 Min. Kurshistorie 10.000 Calls. Ein Tag.
Entwicklung Kernpipeline 40–80 Stunden; Sektor-Spezialkennzahlen je Sektor grob ein Wochenende.
12h-Lauf: Index + wenige Fakten-Calls, Kurse Bulk 100 Calls täglich, Neuberechnung lokal – unter 15 Minuten, Grenzkosten ~0.
Nicht günstig machbar: Analystenschätzungen, ETF-Holdings/NAV/Kostenquoten strukturiert, Vorzugs-Bedingungen als Felder, REIT-FFO/Bank-CET1/BDC-PIK oft nur Text, ADR-6-K ohne XBRL, survivorship-freies historisches Universum, Echtzeitkurse.
Reihenfolge: (1) EDGAR-Pipeline Stammaktien Standardkennzahlen Point-in-Time, (2) Kurse/preisabhängige Kennzahlen 12h-Takt, (3) Sektor-Spezialkennzahlen, (4) ETF-/Preferred-/SPAC-Sonderlogik.

## Quellen
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- http://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets
- https://eodhd.com/financial-apis/bulk-fundamentals-api-via-extended-fundamentals-plan
- https://eodhd.com/pricing?period=year
- https://site.financialmodelingprep.com/insights/platform/how-to-choose-the-right-financial-modeling-prep-plan-for-your-workflow
