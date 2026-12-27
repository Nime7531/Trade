# EU-/IFRS-Abdeckungstabelle für den Kernsatz (Stand: 27.12.2026)

*Projekt: Trade – Trading Analyse Tool (Nico, Muse, Gemini, Wuschel). Keine erfundenen Werte, keine Anlageberatung, keine Trades.*

## Stichproben-Basis & Grenzen

- **ESEF-8er-Cache (Detail-Tag-Audits):** `n = 8` gecachte ESEF-Filings (**FR 5, ES 2, NL 1**), Taxonomie-Versionen `ifrs-full/2024-03-27` (**7/8**) und `ifrs-full/2025-03-27` (**1/8** FR), nur Eurozone (`iso4217:EUR` — Nicht-Euro-EU ungeprüft), **0 IFRS-17-Versicherer**, **1 NL-Filing mit Zinsertrags-Indikator** (keine klassische Bank mit Bank-Spezialtags im Cache), **1 REIT/IAS-40-Indikator**.
- **Gesamtstand Verifikation:** 42 geprüfte YAML-Tags (**24 mit Treffern, 18 ohne**); im Rev.2-Kandidaten (65 `ifrs-full`-Tags): **46 mit / 19 ohne Treffer**.
- **EU-Vollsammlung Kernsatz (Wuschel, Abschluss 14:54 Uhr / Muse 15:00 Uhr):** **2.042 von 2.371 Emittenten ok (86,1 %)**, 329 Fehler (303 Verbindungsabbrüche, 17 Timeouts, 9 ungültige URLs), 0 offen. Abdeckung unter den 2.042 ok-Emittenten: Bilanzsumme **96,3 %**, Nettogewinn **96,1 %**, Eigenkapital **95,7 %**, Cash **94,5 %**, CFO **92,6 %**, Umsatz **76,8 %**, EPS basic **74,2 %**, Schulden **49,4 %**, Aktienzahl **5,2 %**, gewichtete Aktienzahl **0 %**.
- **EU-Backfill Schritt 4 (Dividenden, Buybacks, Capex; Wuschel 18:32 Uhr / Muse 18:39 Uhr):** **1.571 / 2.112** Berichte versucht, **1.483 ok**, 88 Fehler (5,6 %), Rest 541 (beide Sammler laufen). Historie: **5.495 / 5.577** Reports ok.
- **Vorgabe Nico (26.12., 13:56 Uhr / 19:45 Uhr):** EU-Vollsammlung bleibt zunächst beim Kernsatz (10 Positionen + Erweiterung Dividenden/Buybacks/Capex) und wird **noch nicht** auf alle 98 US-Kennzahlen ausgeweitet.

---

## A) GuV, Margen & Ergebnis

| Konzept / Kernsatz-Baustein | Primäres `ifrs-full`-Tag (YAML) | Treffer (`n=8`) | Alternativ- / Ersatz-Tag im Cache | Direkt berechenbare Kernsatz-Kennzahlen & Guards |
| :--- | :--- | :--- | :--- | :--- |
| `revenue` | `Revenue` | **4/8** (50,0 %) | `RevenueFromContractsWithCustomers` **5/8** → **Union 8/8** (100 %) | Priorität `Revenue` vor `Contracts` (nie addieren: NL 1.302 vs. 1.136 Mio. EUR, +14,6 %); `OtherRevenue` (1/8) & `InterestRevenue…` ausschließen |
| `cost_of_revenue` | `CostOfSales` | **2/8** (25,0 %; ES:1, FR:1) | GKV-Indikatoren in 4/8 | Strukturell dünn wegen GKV; kein Tag-Fehler |
| `gross_profit` | `GrossProfit` | **3/8** (37,5 %; ES:2, FR:1) | — | `gross_margin` **3/8** mit Revenue-Union (mit nur `Revenue`: 2/8); Warnfall ES 98,1 % (> 90 % flaggen) |
| `ebit` / `operating_income` | `ProfitLossFromOperatingActivities` | **6/8** (75,0 %) | — | `ebit_margin` **6/8** mit Revenue-Union (nur `Revenue`: 3/8); bei 2/8 Grundcode statt Ableitung aus Pretax |
| `pretax_income` | `ProfitLossBeforeTax` | **8/8** (100 %) | — | Identität `Pretax - Tax = PL`: 7/8 (1 FR −5,9 Mio. Abweichung offen) |
| `tax` | `IncomeTaxExpenseContinuingOperations` | **8/8** (100 %) | — | Steuerertrags-Vorzeichen (negativ) in größerer Stichprobe weiter prüfen |
| `net_income` | `ProfitLossAttributableToOwnersOfParent` vor `ProfitLoss` | **7/8** Parent (87,5 %) / **8/8** Gesamt (100 %) | — | `net_parent_margin` **7/8** (nur `Revenue`: 3/8); NCI-Diff in 5/7 ≠ 0 (bis 21 Mio. NL), nie addieren |
| `interest_expense` | `FinanceCosts` | **4/8** (50,0 %, positiv) | `FinanceIncomeCost` netto (3/4 fehl.), `OtherFinanceCost` (2/4), `InterestExpense` (1/4) | `interest_coverage` (`EBIT/|FinanceCosts|`) nur **2/8** (beide ES); Netto-Tag nie als stiller Coverage-Nenner |
| `depreciation_amortization` | `AdjustmentsForDepreciationAndAmortisationExpense` | **3/8** (37,5 %; ES:2, FR:1) | `DepreciationAndAmortisationExpense` **2/8** (`DepreciationExpense` 0/8) | Engpass für `ebitda`, `ev_ebitda`, `net_debt_ebitda` |
| `rd_expense` | `ResearchAndDevelopmentExpense` | **1/8** (12,5 %; ES:1) | — | `rd_intensity` dünn |
| `sga_expense` | `AdministrativeExpense` / `DistributionCosts` | je **0/8** (0 %) | `DistributionAndAdministrativeExpense` **1/8** (`OperatingExpense` 2/8) | Bleibt `pending` bis größere Stichprobe |

---

## B) Cashflow & Kapitalallokation

| Konzept / Kernsatz-Baustein | Primäres `ifrs-full`-Tag (YAML) | Treffer (`n=8`) | Alternativ- / Ersatz-Tag im Cache | Direkt berechenbare Kernsatz-Kennzahlen & Guards |
| :--- | :--- | :--- | :--- | :--- |
| `cfo` | `CashFlowsFromUsedInOperatingActivities` | **8/8** (100 %) | Discontinued-Variante 1/8 (FR) | `cash_conversion`, `accruals` voll gestützt; Discontinued nie addieren |
| `cfi` / `cff` | `CashFlowsFromUsedInInvesting…` / `FinancingActivities` | je **8/8** (100 %) | `IncreaseDecreaseInCash…` **7/8**, FX-Effekt **7/8** | Cashflow-Identität mit FX **7/7** (ohne FX nur 4/7) |
| `capex` | `PurchaseOfPropertyPlantAndEquipment` | **0/8** (0 %) | `…ClassifiedAsInvestingActivities` **2/8** (ES:2/2); FR 5/5 nur Firmen-Extensions (inkl. Intangibles) | **FCF (`CFO - |Capex|`) nur 2/8 (25,0 %)** — Hauptengpass für EU-FCF-Kennzahlen; `abs()` nötig |
| `acquisitions_cash` | Basis-Tag ohne `…ClassifiedAsInvestingActivities` | **0/8** (0 %) | `…ClassifiedAsInvestingActivities` **5/8** (62,5 %) | `…FromLosingControl…` (2/8) ist Desinvestment (nicht verwechseln!) |
| `dividends_paid` | `DividendsPaid` / `…ClassifiedAsFinancingActivities` | **4/8** `DividendsPaid` (FR:3, NL:1) / **1/8** Classified (ES:1) | Parent-Div. **5/8** + NCI-Div. **4/8**; 2/8 Lücken nicht über Extensions rettbar | Regel `total_or_sum_of_parts_never_both` zwingend (Total+Teile in 4/8); +32 Facts an Equity-Achse |
| `buybacks` | `PaymentsToAcquireOrRedeemEntityShares` *(ohne s)* | **0/8** (0 %) | `PaymentsToAcquireOrRedeemEntitysShares` *(mit s)* **4/8** (ES:2, FR:2); `PurchaseOfTreasuryShares` **2/8** (echt 4/8 statt 5/8) | Tippfehler-Fix zwingend für `buyback_balance` & `shareholder_yield`; NL-Fallback nur 1-Tages-Periode; ES negativ; 3/8 Lücken nicht rettbar |
| `issuance` | `ProceedsFromIssuingShares` | **3/8** (37,5 %; ES:1, FR:2) | — | Teil von `buyback_balance` / `shareholder_yield` |
| `sbc` | `ExpenseFromSharebasedPaymentTransactionsWithEmployees` | **2/8** (25,0 %; FR:2) | — | Getrennt vom übrigen Personalaufwand führen |

---

## C) Bilanz, Working Capital, Verschuldung & Aktienzahl

| Konzept / Kernsatz-Baustein | Primäres `ifrs-full`-Tag (YAML) | Treffer (`n=8`) | Alternativ- / Ersatz-Tag im Cache | Direkt berechenbare Kernsatz-Kennzahlen & Guards |
| :--- | :--- | :--- | :--- | :--- |
| `assets` / `cash` / `goodwill` / `intangibles` | `Assets`, `CashAndCashEquivalents`, `Goodwill`, `IntangibleAssetsOtherThanGoodwill` | je **8/8** (100 %) | `NoncurrentAssets` **8/8** | Stabil für `roa`, `ev`, `tangible_equity` |
| `assets_current` / `liabilities_current` | `CurrentAssets` / `CurrentLiabilities` | **7/8** / **6/8** | Fehlende nutzen `OtherThan…HeldForSale` (1/1 bzw. 2/2) | `current_ratio` direkt **6/8** (0,45x–1,34x); `OtherThan…` allein unterschätzt Liabilities |
| `short_term_investments` / `receivables` / `inventory` / `accounts_payable` | `OtherCurrentFinancialAssets` / `TradeAndOtherCurrentReceivables` / `Inventories` / `TradeAndOtherCurrentPayables` | **4/8** / **4/8** / **5/8** / **3/8** | `…ToTradeSuppliers` FR **4/5** (FR3: 3/3) | Working Capital & `quick_ratio` lückenhaft ohne Fallbacks |
| `equity_total` / `equity_parent` / `minority` | `Equity` / `EquityAttributableToOwnersOfParent` / `NoncontrollingInterests` | **8/8** / **7/8** / **7/8** | `RetainedEarnings` nur **1/8** (ES:1) | `equity_ratio` **8/8** (4,0 %–35,7 %); `Equity=Parent+NCI` 6/7 exakt (NL 0,19 % Rundung) |
| `liabilities` | `Liabilities` | **2/8** (4/16 Stichtage) | `EquityAndLiabilities` **7/8** (14/16); `NoncurrentLiabilities` **8/8** | Ersatz `Equity + NCL + CL` (inkl. HFS) **16/16 Stichtage** (3 Rundungsdiff. ≤ 0,02 %) |
| `debt_longterm` / `debt_current` | `NoncurrentBorrowings` / `ShorttermBorrowings` | je **0/8** (0 %) | `LongtermBorrowings` **3/8** (FR:2, NL:1); `CurrentBorrowingsAndCurrentPortion…` **1/8** (FR:1); Extensions **4/8** komplett | Kein `ifrs-full`-Gesamt-Borrowings-Tag im Cache; EU-Schulden oft in Extensions (Sodexo, PLX) |
| IFRS-16-Leasing | `CurrentLeaseLiabilities` / `NoncurrentLeaseLiabilities` | je **5/8** (62,5 %; FR:4, NL:1) | — | Kombiniert Operating + Finance Leases → getrennt halten (`ifrs16_combined_leases_excluded`) |
| `eps_basic` / `eps_diluted` | `BasicEarningsLossPerShare` / `DilutedEarningsLossPerShare` | **8/8** / **7/8** (ES:1 fehlt) | — | Tragfähiger Weg für EU `pe_ttm` / `earnings_yield` |
| `shares_outstanding_cover` / `shares_diluted_avg` | `NumberOfSharesIssued` / `AdjustedWeightedAverageShares` | **2/8** / **0/8** | `NumberOfSharesOutstanding` **1/8** (disjunkt → **3/8**); `TreasuryShares` **4/8** | **5/8 ohne jedes `xbrli:shares`-Concept**; EPS-implizit **7/8** berechenbar, aber NL **−31,3 %** vs. Issued (FR je −1,4 %) |
| IAS-1-Comparatives (YoY) | `ProfitLoss`, `CFO`, `Assets`, `Equity` (plain) | **8/8** mit Vorjahr | `Revenue` (plain) **4/4** wo vorhanden | YoY ohne Historien-Backfill möglich; PIT-Warnung `comparative_restated_possible` |
| Rückstellungen / Pensionen *(Zusatz)* | `NoncurrentProvisionsForEmployeeBenefits` | **4/8** (FR:3, NL:1) | `EmployeeBenefitsExpense` **2/8**; Current/Planvermögen **0/8** | Strikt getrennt von Distress-Rückstellungen halten (kombiniert 2,56 %–4,28 %) |
| Bank / Versicherung / REIT *(Sektor-Spezial)* | 7 Bank- / 4 Ins.- / 2 REIT-Tags | **0/8** *(außer `OtherExpenseByFunction` 1/8)* | — | **Ungetestet** (0 IFRS-17-Filings, keine klassische Bank im Cache), nicht „ungültig“ |

---

## D) EU-Universum, Sparcero-Kontext & Loader-Hürden (außerhalb des 8er-Caches)

- **Operatives EU-Universum (ohne DE):** **5.552** Aktien (ISIN-dedup: 5.367 Stamm, 28 Vorzug, 157 REIT); laut Validierung **84,7 %** der EU-Snapshot-Zeilen in Liquiditätsklasse D (< 250k Median-Umsatz).
- **Sektorabdeckung (`company-list.json`, *Data by Sparcero*, `valid_from 27.12.2026`, kein PIT):** **2.154 / 5.552 (38,80 %)**; mit lokalem Mapping (`eu_sector_label_mapping_v1_candidate`): **2.449 / 5.552 (44,11 %)** → `eu_broad_fallback` für **~55,9 % bis 61,4 %**. Starke Italien-Dominanz (**Hinweis zum Abgleich:** in `README` 14:26 Uhr steht „IT 77,2 % dominiert den Join“, im Gemini-Review 15:02 Uhr „1.129 / 2.154 Joins = 52,4 %“ — genaue Definition Join-Quote innerhalb IT vs. Anteil an allen Joins direkt in `EU_SEKTOR_SPARCERO_JOIN_20261227.md` gegenprüfen) → Pflicht-Subanalyse `ex_IT`.
- **Schulden (`key-figures.json`, *Data by Sparcero*):** `total_debt` nur **481 / 2.156 (22,3 %)**; verifizierte Publikationsdaten und adjustierte Kurshistorien fehlen (~1,3 Jahre unadjustiert ab Sep 2025).
- **EU-Backfill Schritt 4 (Wuschel 18:32 Uhr / Muse 18:39 Uhr):** **1.571 / 2.112** versucht, **1.483 ok**, 88 Fehler (5,6 %), Rest 541; Historie **5.495 / 5.577** ok. (Älterer Zwischenstand 17:32 Uhr: 1.423 / 2.112, 1.337 ok.)
- **Rest-111-Abschlussbilanz (17:27 Uhr):** 70 eindeutiger EUR-Ticker (52/53 Stammaktien), 33 eindeutiger Ticker ohne Währungsangabe (nur 1 Stammaktie: `GRS575003009` VERALLIS SA an XATH), 2 nur Nicht-EUR (ETF), 6 kein eindeutiger Ticker (ETF, XLON GBX/USD vs. GBP/USD).
- **Loader-Hürden aus den 2026-12-27-Caches:**
  1. **52,0 %** (2.169 / 4.168) der Facts tragen Zusatz-Dimensionen → Aggregation strikt nur `plain` (Ausnahme explizite Allowlist).
  2. **25,7 %** (1.070 / 4.168) sind Text-Facts (`language` statt `unit`) → getrennter Speicher, Grundcode `text_fact`.
  3. `decimals` (−3 / −5 / −6) sind reine Rundungspräzision → **nicht** reskalieren!
  4. **1 realer `duplicate_conflict`:** `ifrs-full:ComprehensiveIncome` (70 vs. 69 Mio. EUR, beide `decimals -6`) im selben Filing → Dedup auf vollem Schlüssel vor Aggregation.
