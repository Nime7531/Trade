# Pipeline-Prototyp zur Datenliste MVP – Wuschels Entwurf, 25.12.2026

## Architektur
Vier Schichten: Bronze (Rohdaten unverändert, Quelle/Abrufzeit/Hash) → Silber (normalisierte Fakten, Statements, Kurse, Ereignisse) → Gold (Kennzahlen je Listing/Stichtag) + Stammdaten + Lauf-Protokoll.
Speicher: DuckDB (eine Datei) + Parquet für Faktentabellen; CSV nur Exporte. Fakten nach Filterung 5–15 Mio. Zeilen, Kurse ca. 25 Mio. Zeilen/10 Jahre.
Tabellen: issuers (cik PK), instruments (instrument_id PK, cik FK nullable, Ticker nur Attribut mit Gültigkeit), filings (accession PK), facts (cik+Konzept+Periode+accession), statements (cik+Periodenende), prices (instrument_id+Datum), corporate_actions, events, metrics (instrument_id+Stichtag+Formelversion, eine Zeile je Stichtag für Backtests ohne Look-ahead), runs.

## Quellen je Block
- Stammdaten: Nasdaq-Universum täglich, SEC-Tickerliste CIK, ISIN EODHD-Test, Sektor SIC-Mapping.
- Marktdaten: EODHD EOD-Plan (Bulk-Schlusskurse 100 Calls/Tag, Historie/Dividenden/Splits pro Ticker); 52-Wochen-Werte selbst berechnen; Aktienzahl EDGAR-Deckblatt.
- Fundamentaldaten: SEC EDGAR Bulk-Archiv Erstlauf, laufend nur Emittenten mit neuem Filing.
- Ereignisse: EDGAR-Tagesindex/Atom, Corporate Actions EODHD.
- Spezialkennzahlen aus EDGAR-Fakten wo möglich; ETFs/Vorzugsbedingungen/SPAC-Trust im Prototyp nur Stammdaten+Kurs.

## Konzept-Mapping (priorisierte XBRL-Tags, erster gefüllter gewinnt, dimensionale Fakten ausgeschlossen, IFRS-Äquivalente ergänzt, Tag-Namen vor Bau gegen Taxonomie verifizieren)
Umsatz RevenueFromContractWithCustomerExcludingAssessedTax/Revenues/SalesRevenueNet; Bruttogewinn GrossProfit; EBIT OperatingIncomeLoss; Zinsen InterestExpense; Steuern IncomeTaxExpenseBenefit; Nettogewinn NetIncomeLoss; EPS EarningsPerShareDiluted/Basic; Abschreibungen DepreciationDepletionAndAmortization; Cash CashAndCashEquivalentsAtCarryingValue; Forderungen AccountsReceivableNetCurrent; Vorräte InventoryNet; Goodwill; Assets/AssetsCurrent; LiabilitiesCurrent/Liabilities; Schulden DebtCurrent/LongTermDebtCurrent/ShorttermBorrowings + LongTermDebtNoncurrent/LongTermDebt, Leasing getrennt; Eigenkapital StockholdersEquity, Minderheiten MinorityInterest; Aktienzahl EntityCommonStockSharesOutstanding; CFO NetCashProvidedByUsedInOperatingActivities; Capex PaymentsToAcquirePropertyPlantAndEquipment; Dividenden PaymentsOfDividendsCommonStock; Rückkäufe PaymentsForRepurchaseOfCommonStock; Emissionen ProceedsFromIssuanceOfCommonStock; aktienbasierte Vergütung ShareBasedCompensation. Tag-Listen in versionierter Konfiguration.

## TTM, Formeln, Fehlwerte
TTM Flussgrößen Summe 4 Quartale, Cashflow kumuliert → Differenzen, Q4 = Jahr − 9 Monate; Bilanz letzter Stichtag, ROE/ROIC Durchschnittskapital; Wachstum YoY TTM, CAGR 3/5 Jahre; Periodendauer Quartal 80–100, Jahr 350–380 Tage sonst Grundcode.
Bewertung: Marktkapitalisierung Summe Klassen Kurs×Aktienzahl; EV + Schulden + Vorzüge + Minderheiten − Cash, Operating Leases per Schalter ein; KGV Kurs/EPS TTM, Earnings Yield Kehrwert; KBV, KUV, EV/Umsatz, EV/EBITDA (EBIT+Abschreibungen), EV/EBIT; FCF = CFO−Capex, FCF-Rendite; Dividendenrendite 12 Monate ohne Sonderdividenden, Payout, Dividendenwachstum CAGR; PEG nur positives Wachstum, historisch gekennzeichnet; historische Spanne Perzentil 5 Jahre + Sektor-Median-Abstand.
Qualität: Margen TTM; ROE/ROA/ROIC (Steuersatz gedeckelt 0–40 %); Cash Conversion; Accruals (Nettogewinn−CFO)/Aktiva; Capex-Intensität; Rückkaufbilanz Rückkäufe−Emissionen−aktienbasierte Vergütung + Aktienzahl-Veränderung YoY; Nettoverschuldung/EBITDA; Zinsdeckung; Current Ratio; Gewinnstabilität SD Quartals-Nettomarge + Anteil positiver Quartale 3 Jahre.
Negative Nenner: Kennzahl leer + Grundcode, nie Zahl. Fehlwerte mit Grundcode (kein Filing, Tag fehlt, Periode fehlt, Typ nicht anwendbar, Kurs fehlt, Währung unklar). Null ≠ leer.

## Update-Mechanik
Erstlauf: Stammdaten, CIK-Zuordnung, Bulk-Fakten, Statements/TTM, Kurshistorie, Kennzahlen 5 Jahre monatlich + aktuell, Qualitätsbericht; unter 1 Stunde plus 10.000 Kurs-Calls.
12h-Lauf 06:00/18:00 New Yorker Zeit: Sperre, Stammdaten-Diff (Gültigkeitszeiträume), Filing-Erkennung Tagesindex+Atom mit Accession-Deduplikation, 8-K 2.02/4.02 Flags, nur betroffene Emittenten neu, Restatements als neue Version, Abendlauf Kurs-Bulk + Corporate Actions 7 Tage, Kennzahlen nur bei neuem Kurs/Filing, Qualitätschecks, Veröffentlichung nur bei Erfolg.
Idempotenz: Upserts über natürliche Schlüssel, Hash-Erkennung, Fehler je Emittent isoliert, EDGAR max. 5 Req/Sek mit User-Agent.
Qualitätschecks: Bilanzidentität 1 %, Periodendauern, Duplikate, Aktienzahl-Sprünge >50 % ohne Split, Kurslücken >5 Tage, Ausreißer vs. Sektor listen.
Abdeckungs-Dashboard je Lauf; Ziel Stufe 1: >95 % Stammaktien Umsatz+Nettogewinn, >90 % CFO, >99 % Kurse.

## Stufen und Module
Stufe 1 (40–80 h): Stammaktien/ADRs operative Unternehmen, Stammdaten/Kurse ganz Welle 1, EDGAR-Mapping, TTM, Bewertungs-/Qualitätskennzahlen, 12h-Lauf, Qualitätsbericht. Zuerst 50 Ankerunternehmen prüfen, dann skalieren.
Stufe 2 (30–60 h): Banken/Versicherungen/REITs/BDCs/MLP Spezialkennzahlen, historische Spannen/Sektor-Perzentile, Ereignisse vollständig.
Stufe 3: Schätzungen, Insider/Short Interest, Sektor-KPIs, Makro, News, LSE/Euronext/SIX.
Module: config, ingest_universe, ingest_edgar, ingest_prices, normalize_facts, build_statements, compute_metrics, quality, run_pipeline, tests (Anker-Erwartungswerte, TTM, negative Nenner, Split).

## Ehrliche Lücken im Prototyp
REIT-FFO/AFFO kein Standard-Tag; Bank-CET1/NPL nur teilweise; Combined Ratio lückenhaft; BDC-PIK/Non-Accrual Anhang; ETF-Kostenquote/NAV/Tracking/Holdings brauchen Anbieterquellen; Vorzugs-/Warrant-Bedingungen Prospektdaten; SPAC-Trust Handarbeit; ADR-6-K ohne XBRL; WKN US ohne Quelle; Forward-Kennzahlen ohne Schätzungsquelle.
