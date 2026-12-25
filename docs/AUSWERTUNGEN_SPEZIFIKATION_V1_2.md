# AUSWERTUNGEN_SPEZIFIKATION_V1_2.md
**Trade – Erweiterung der Analysen, Reports, Screener-Ansichten & Scoring-Schnittstelle (Basis: `metric_definitions_v1_2.yaml`)**
*Erstellt von Gemini am 25.12.2026 als Antwort auf Muses Auftrag (23:44 Uhr & 23:47 Uhr, Repo-Stand Commit `7e9bbb4`).*

---

## 0. Zielbild & Leitplanken

Auf Basis von **98 definierten Kennzahlen**, **38 Grundcodes**, **62 XBRL-Konzepten (US-GAAP + `ifrs-full`)** und **15 Red-Flag-Regeln** in `metric_definitions_v1_2.yaml` beschreibt diese Spezifikation die konkreten Auswertungen für **Dashboard** (`trade_dashboard_app.py` / `dashboard_core.py`), **Scoring** (`scoring_config_v1.yaml` → späteres `scoring_engine.py`) und **automatisierte Reports**.

Unverrückbare Regeln (Anti-Blackbox & Ehrlichkeit):
1. **Keine Zahl ohne Herkunft:** Jede Ansicht führt `source`, `period_end`, `filed_date`, `reporting_currency`, `accounting_standard`, `formula_version` (`v1.2`) und `reason_code` mit.
2. **Kein Mischen inkompatibler Welten:** US-EDGAR (quartalsweises TTM) und EU-ESEF (jährlich, `FY`) werden niemals ungekennzeichnet in derselben Peer-Gruppe oder demselben Ranking vermischt.
3. **MTF ohne ESEF ≠ Null:** Werte aus MTF-Segmenten ohne ESEF-Pflicht (Scale, Euronext Growth, First North) zeigen den Grundcode `esef_mtf_exempt` (Badge `MTF`), niemals `0` oder stilles Weglassen.
4. **Code rechnet, AI kommentiert:** Alle Auswertungen, Filter, Checklisten und Deltas entstehen deterministisch in Python/DuckDB. Eine optionale AI-Schicht erhält ausschließlich ein fertiges JSON-Payload.

---

## 1. Neue Screener-Ansichten & Presets (Dashboard + DuckDB)

Alle Presets arbeiten auf der vorberechneten Sicht `v_screener_latest` (1 Zeile je `instrument_id`, `is_primary_listing = true` bzw. ISIN-dedupliziert). Der Wertpapiertyp-Filter (`security_type`) und der Regions-Filter (`US` vs. `EU_ESEF`) bleiben Pflicht.

| # | Preset-Name | Zielgruppe / Typ | Konkrete Filter-Bedingungen (`metric_definitions_v1_2.yaml`) | Pflicht-Warnhinweise |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Qualitäts-Compounder** | `stammaktie`, `adr` (Non-Financial) | `roic` >= 15 %, `roic_ex_goodwill` >= 15 %, `fcf_margin` >= 12 %, `cash_conversion_2y_avg` >= 85 %, `net_debt_ebitda` <= 2,5x, `share_count_cagr_3y` <= 0,5 %, `piotroski_f_score` >= 6 | `annual_only`-Filter separat für EU/ESEF; IFRS-16-Badge bei Mischsuche |
| 2 | **Günstig mit Substanz (Value + Qualität)** | `stammaktie`, `adr` (Non-Financial) | `pe_5y_percentile` <= 30 %, `fcf_yield` >= 6 %, `ev_ebitda_5y_percentile` <= 35 %, `piotroski_f_score` >= 7, `altman_z_score` > 2,99, `accruals` <= 5 % | Historische Bewertungsspanne nur ab >= 36 Mon. (US) bzw. >= 3–5 GJ (EU) |
| 3 | **Cash-Cow & Shareholder Yield** | `stammaktie`, `adr` (Non-Financial) | `shareholder_yield` >= 4 %, `fcf_payout_ratio` <= 75 %, `buyback_balance_to_fcf` >= 0 %, `dividend_growth_3y` >= 3 % (oder Null-Dividende mit `share_count_yoy_pct` <= -2 %), `net_debt_fcf` <= 3,0x | `dividend_yield_cf_proxy` als Näherung kennzeichnen, solange Corporate Actions fehlen |
| 4 | **Wachstum mit Skalierung (GARP)** | `stammaktie`, `adr` (Non-Financial) | `revenue_cagr_3y` >= 10 %, `ebit_cagr_3y` >= `revenue_cagr_3y`, `gross_margin_delta_yoy_pp` >= 0, `peg_trailing` zwischen 0,3 und 1,8, `rd_intensity` Kontext-Spalte | `peg_trailing` explizit als „historisch (kein Forward-PEG)“ beschriften |
| 5 | **Banken-Vergleich** | `stammaktie`, `adr` (`bank`) | `p_tbv` (Sortierung aufst.), `rotce` >= 10 %, `efficiency_ratio` <= 60 %, `loan_to_deposit_ratio` <= 95 %, `credit_cost_ratio`, `allowance_coverage_ratio`, `pb_5y_percentile` | Hinweis: `cet1_ratio` / `npl_ratio` erst Stufe 3 (`MVP+`); `nim` mit Proxy-Badge |
| 6 | **Versicherungs-Check** | `stammaktie`, `adr` (`insurance`) | `combined_ratio` <= 98 %, `loss_ratio`, `expense_ratio_ins`, `premium_growth_yoy` >= 0 %, `investment_yield_ins`, `reserves_to_equity`, `pb_ratio` | IFRS-17-Warnung (`InsuranceRevenue`) bei EU/20-F vs. US-GAAP |
| 7 | **REIT-Einkommens-Sieb** | `reit` / `reit_sic` | `p_ffo` (Sortierung aufst.), `ffo_yield` >= 6 %, `ffo_payout_ratio` <= 85 %, `reit_net_debt_to_ebitda` <= 5,5x, `dividend_yield`, `equity_ratio` | Pflicht-Badge `FFO~` (`ffo_proxy_warning`: kein offizielles NAREIT-FFO; `p_affo` = `MVP+`) |
| 8 | **EU/ESEF-Jahres-Screener** | `stammaktie` (`EU_ESEF`, FR/ES/NL Pilot) | `roce` >= 12 %, `fcf_margin` >= 8 %, `margin_sd_5y_annual` niedrig, `positive_years_ratio_5y` >= 80 %, `net_debt_ebitda` <= 3,0x | Pflicht-Spalte `eu_data_freshness` (`FY`, `ALT`, `Ank.`, `MTF`, `Einz.`); getrennte Peer-Gruppe |

**Zusätzlicher Anti-Bias-Filter im Screener:**
- Toggle **„Nur ohne aktive Red Flags“** (schließt u. a. `rf_item_402`, `rf_altman_z` fail, `rf_fcf_dividend_cov` fail, `rf_dilution` fail aus).
- Toggle **„Proxy-Werte ausblenden“** (blendet `ffo_proxy_ttm`, `dividend_yield_cf_proxy`, `nim`-Proxy aus, falls reine Berichtszahlen gewünscht sind).
- **Spalten-Sets je Typ automatisch umschalten:** Im Screener darf bei `bank` niemals eine Spalte `ev_ebitda` oder `fcf_yield` auftauchen (stattdessen `p_tbv`, `rotce`, `efficiency_ratio`, `loan_to_deposit_ratio`).

---

## 2. Erweiterte Detailseiten-Analysen (7 Module, Plotly + Streamlit)

Die bestehende Detailseite (`trade_dashboard_app.py`) erhält unterhalb des Lightweight-Charts-v5-Kurscharts folgende **typabhängige Analyse-Panels** (alle als Plotly-Charts + kompakte Kennzahlen-Karten):

### 2.1 ROIC- & DuPont-Zerlegung (Non-Financial)
- **Ziele:** Trennen, ob hohe Eigenkapitalrendite aus echtem Geschäftserfolg oder nur aus hohem Schuldenhebel stammt.
- **Bausteine:**
  - `roe` = `net_margin` × Kapitalumschlag (`revenue` / Ø `assets`) × Bilanzhebel (Ø `assets` / Ø `equity_common`).
  - Nebeneinander als Balkenvergleich über 3–5 Jahre: `roic` vs. `roic_ex_goodwill` vs. `roce` vs. konfigurierbare **Hürden-Linie** (z. B. 8 %–10 % Kapitalkosten-Annahme in den Einstellungen, klar als Nutzerannahme deklariert).
- **Auffälligkeit automatisch markiert:** Wenn `roic_ex_goodwill` > `roic` + 8 Pp. → Hinweis „Hoher Goodwill-Anteil / Zukaufs-Historie prüfen“.

### 2.2 Quality-of-Earnings & Cash-Bridge (Wasserfall-Chart)
- **Plotly-Waterfall (TTM & Vorjahr):**
  `net_income` → `+ D&A / Non-Cash / WC` → `cfo` → `− abs(capex)` → `fcf_ttm` → `− abs(acquisitions_cash)` → `fcf_after_acquisitions` → `− abs(dividends_paid)` → `− buyback_balance` (bzw. Aufschlüsselung Buybacks vs. Emissionen vs. SBC).
- **Begleit-Ampeln:** `cash_conversion`, `cash_conversion_2y_avg`, `fcf_conversion`, `accruals`, `capex_to_da`.

### 2.3 Kapitalallokations- & Verwässerungs-Panel
- **Gegenüberstellung (wichtig gegen Buchhaltungs-Täuschung):**
  - Links: Cashflow-Sicht (`buyback_balance`, `buyback_balance_to_fcf`, `shareholder_yield`).
  - Rechts: Echte Aktienzahl-Wirkung (`share_count_yoy_pct`, `share_count_cagr_3y`).
  - Dividenden-Block: `dividend_yield` (bzw. `dividend_yield_cf_proxy` mit Badge), `dividend_growth_3y`, `payout_ratio`, `fcf_payout_ratio`, `payout_discipline`.
- **Automatischer Hinweis:** Wenn `buybacks > 0` aber `share_count_yoy_pct > 0,5 %` → „Rückkäufe kompensieren SBC/Emissionen nicht vollständig“.

### 2.4 Historische Bewertungsspannen-Bänder (5J)
- **Visualisierung (Plotly):** Zeitreihe von `pe_ttm`, `ev_ebitda`, `pb_ratio` (Bank/Versicherung) bzw. `fcf_yield` mit horizontalen Perzentil-Bändern (**P10 / P25 / Median / P75 / P90**) + kompaktem 5J-Perzentil-Balken (`pe_5y_percentile`, `pe_5y_median_gap_pct`, `ev_ebitda_5y_percentile`, `pb_5y_percentile`, `fcf_yield_5y_percentile`).
- **Ehrlichkeits-Regel:**
  - US (`10-Q`/`10-K`): mind. 36 monatliche Point-in-Time-Stützpunkte.
  - EU (`ESEF`): Jahresstichtage mit Badge `FY` und explizitem Hinweis „nur Jahresbasis – unterjährige Schwankung nur aus Kursbewegung“.

### 2.5 Working-Capital- & Margen-Trend-Panel
- **Margen-Verlauf (Linienchart):** `gross_margin`, `ebit_margin`, `ebitda_margin`, `net_margin`, `fcf_margin` + KPI-Delta `gross_margin_delta_yoy_pp` (Preissetzungsmacht).
- **Working-Capital-Zyklen (12Q US / 5J EU):** `dso_days`, `dio_days`, `dpo_days`, `cash_conversion_cycle_days`.
- **Anomalie-Marker:** `dso_days` steigt > 15 % YoY ohne Umsatzbeschleunigung → Warnhinweis „Forderungsaufbau prüfen“.

### 2.6 Piotroski-F-Score (0–9) & Altman-Z-Score (Anti-Blackbox-Checkliste)
- **Piotroski (`piotroski_f_score`):** Keine nackte Zahl, sondern **9 explizite Ja/Nein-Zeilen** (jeweils mit Ist-Wert `t`, Vorjahreswert `t-1` und `source_tag_used`):
  1. Profitabilität: `NI > 0`, `CFO > 0`, `ΔROA > 0`, `CFO > NI` (Cash-Qualität)
  2. Verschuldung & Liquidität: `ΔLeverage < 0`, `ΔCurrent Ratio > 0`, `ΔAktienzahl <= 0`
  3. Operative Effizienz: `ΔBruttomarge > 0`, `ΔAsset Turnover > 0`
- **Altman-Z (`altman_z_score`):** Farbige Zonen-Skala (`<1,81` Stresszone, `1,81–2,99` Grauzone, `>2,99` solide) + Zerlegung der 5 Summanden (A–E). Ausgeblendet für `bank`, `insurance`, `health_insurer`, `reit_sic`.

### 2.7 Sektor-Spezial-Tabs (Typ-abhängig)
- **Banken-Tab:** `tangible_equity`, `p_tbv`, `rotce`, `nim` (`Proxy`), `efficiency_ratio`, `loan_to_deposit_ratio`, `credit_cost_ratio`, `allowance_coverage_ratio` + 3–5J-Trend + Platzhalter-Slot für `cet1_ratio` / `npl_ratio` (`MVP+`).
- **Versicherungs-Tab:** Gestapelter Balken `loss_ratio` + `expense_ratio_ins` = `combined_ratio` mit 100-%-Linie (Underwriting-Gewinnschwelle), dazu `premium_growth_yoy`, `investment_yield_ins`, `reserves_to_equity`.
- **REIT-Tab:** `ffo_proxy_ttm` (`FFO~`), `p_ffo`, `ffo_yield`, `ffo_payout_ratio` (85-%-/95-%-Linien), `reit_net_debt_to_ebitda` (5x-/6x-Korridor) + Platzhalter `p_affo` (`MVP+`).

---

## 3. Übergreifende Portfolio- & Markt-Analysen (Plotly-Scatter / Heatmaps)

1. **Qualität vs. Bewertung (Sweet-Spot-Matrix):**
   - Achsen: X = `fcf_yield` (oder `pe_5y_percentile` invertiert), Y = `roic` (bzw. `roce` in EU).
   - Punktgröße = `market_cap`, Farbe = `piotroski_f_score` (bzw. roter Rand bei aktivem Red Flag).
   - Ziel: Nico sieht mit einem Blick den oberen rechten Quadranten („hoher ROIC + günstige Bewertung“).
2. **Wachstum vs. Margen-Qualität:**
   - Achsen: X = `revenue_cagr_3y`, Y = `gross_margin_delta_yoy_pp` (oder `ebit_margin`-Delta). Trennt gesundes, skalierendes Wachstum von „erkauftem“ Umsatzwachstum.
3. **Banken-Spezial-Scatter (`P/TBV` vs. `ROTCE`):**
   - Klassischer Banken-Fair-Value-Check: Regressionslinie innerhalb derselben Peer-Gruppe (US Regional/Großbanken getrennt von EU-Banken!). Banken deutlich *unter* der Linie bei stabilem `credit_cost_ratio` fallen als Recherche-Kandidaten auf.
4. **Kapitalrückführungs-Matrix:**
   - Achsen: X = `fcf_payout_ratio`, Y = `shareholder_yield`, Farbe = `share_count_cagr_3y`. Trennt nachhaltige „Cash-Generatoren“ von schuldenfinanzierten Ausschüttungen.
5. **Sektor-Bewertungs-Heatmap:**
   - Sektor × Bewertungsmaß (`pe_ttm`-Median, `ev_ebitda`-Median, `fcf_yield`-Median, Anteil Titel unter `pe_5y_percentile` < 30 %, Anteil mit `piotroski_f_score` >= 7).

---

## 4. Auswirkungen auf das Scoring-System (Vorschlag `scoring_config_v1_2`-Delta)

> **Wichtig:** Bestehende Gewichte aus `scoring_config_v1.yaml` bleiben **unverändert**, bis Nico eine Änderung freigibt. Die folgende Übersicht zeigt ausschließlich, welche v1.2-Kennzahlen sich als Verfeinerung in Stufe 2 eignen (ohne Doppelzählung!).

| Kategorie | Neu aufnehmbare v1.2-Kennzahlen | Empfehlung | Begründung |
| :--- | :--- | :--- | :--- |
| **Bewertung** | `ev_fcf`, `pb_5y_percentile` (Bank/Vers.), `fcf_yield_5y_percentile` | **Ergänzen (Stufe 2)** | `ev_fcf` ergänzt `ev_ebitda` bei kapitalintensiven Titeln; `pb_5y_percentile` ersetzt fehlendes `ev_ebitda` bei Banken. |
| **Qualität** | `roic_ex_goodwill`, `roce` (EU/ESEF), `fcf_conversion` | **Kontext / EU-Äquivalent** | `roce` als EU-Standard; `roic_ex_goodwill` neben `roic` (nicht beide voll doppelt gewichten!). |
| **Wachstum** | `revenue_cagr_5y`, `ebit_cagr_3y`, `fcf_cagr_3y`, `gross_margin_delta_yoy_pp` | **Stufe 2 optional** | `ebit_cagr_3y` und `gross_margin_delta_yoy_pp` decken unprofitables Umsatzwachstum auf. |
| **Stabilität & Bilanz** | `net_debt_fcf`, `margin_sd_5y_annual` (EU), `positive_years_ratio_5y` (EU), `altman_z_score`, `piotroski_f_score` | **EU-Pflichtersatz + Checkliste** | `margin_sd_5y_annual` / `positive_years_ratio_5y` schließen die `annual_only`-Lücke bei ESEF. `altman_z_score` & `piotroski_f_score` vorerst als **Red-Flag-/Filter-Signale** statt doppelter Kategorie-Gewichtung. |
| **Kapitalallokation** | `share_count_cagr_3y`, `fcf_payout_ratio`, `shareholder_yield` | **Ergänzen (Stufe 2)** | 3J-Trend glättet Einmal-Ausreißer; `fcf_payout_ratio` deckt ungedeckte Dividenden auf. |
| **Spezial-Profile** | Bank: `p_tbv`, `rotce`, `efficiency_ratio`, `loan_to_deposit_ratio`, `credit_cost_ratio` / Vers.: `combined_ratio`, `premium_growth_yoy` / REIT: `p_ffo`, `ffo_yield`, `ffo_payout_ratio`, `reit_net_debt_to_ebitda` | **Eigene Sektor-Scores** | Verhindert Verzerrung gegen Industrieunternehmen; `FFO~` / `NIM`-Proxy klar mit `data_quality_score`-Hinweis. |

**EU/ESEF-Datenfrische-Integration ins Scoring:**
- `data_quality_score` zieht bei `annual_only` (wie bereits in `scoring_config_v1.yaml` für 20-F-ADRs vorgesehen) **−10 Punkte** ab (nur Datenqualität, nicht Unternehmensscore!).
- Bei `stale_annual_esef` (> 400 Tage) greift das Veto-Flag `veto_stale_filing_eu` analog zu 20-F.
- Bei `esef_mtf_exempt` oder `esef_index_gap`: kein Score (Feld leer + Grundcode `MTF` / `n.v.`), keine Ersatzwerte.

---

## 5. Standardisierte Reports & Exporte (Automatisierung)

| Report | Takt / Trigger | Format | Pflicht-Inhalt |
| :--- | :--- | :--- | :--- |
| **12h-Delta-Digest** | 06:00 & 18:00 NY (nur bei Änderungen) | Markdown + JSON | (1) Neue 10-K/10-Q/20-F/8-K Filings, (2) deterministisches **5-Zeilen-Filing-Delta** (Umsatz YoY, `gross_margin_delta_yoy_pp`, Vorräte/Forderungen vs. Umsatz, `cash_conversion`, `share_count_yoy_pct`), (3) neue/gelöste Red Flags (v. a. `rf_item_402`, `rf_altman_z`, `rf_fcf_dividend_cov`), (4) Piotroski-Sprünge ≥ ±2 Punkte, (5) neu qualifizierte Screener-Kandidaten. |
| **Wöchentlicher Qualitäts-Report** | Sonntagabend / nach Bulk-Diff | Markdown + CSV | Coverage je Kennzahl & Börse, Tag-Divergenz-Liste (`qg_same_end_tag_divergence`), neue ungeprüfte XBRL-Tags (`source_tag_unapproved`), EU/ESEF-Index-Lückenquote je Land (FR/ES/NL), `LEN`/`EVN`/`KTN`-Regressionsstatus, Top-20-Ausreißer-Queue. |
| **Unternehmens-Steckbrief** | Auf Klick (Detailseite) | JSON (MVP) / PDF (Stufe 3) | Stammdaten + Provenienz, Bewertungsband-Tabelle, DuPont/ROIC, Cash-Bridge, Piotroski-9er-Checkliste, aktive Red Flags, letzte Filings. |
| **AI-Erklärungs-Payload** | Auf Klick / Digest | Striktes JSON | Enthält **nur** berechnete Rohwerte, Grundcodes, Perzentile, Red-Flag-Status, `period_end`, `filed_date`, `accession`, `source_tag_used` und `formula_version`. Explizite Prompt-Vorgabe: *„Keine neuen Zahlen erfinden, keine Scores ändern, `n.s.`/`MTF`/`FFO~` wörtlich beachten.“* |

---

## 6. DuckDB-Views & Datenverträge (für `dashboard_core.py` & Pipeline)

Empfohlene vorberechnete Views/Gold-Tabellen (vermeidet langsame On-the-Fly-Berechnung im Streamlit-UI):

1. `v_screener_latest`: 1 Zeile je `instrument_id` (Stammdaten + Region `US|EU_ESEF` + Kern-Kennzahlen v1.2 + `eu_data_freshness` + `red_flag_count` + `has_proxy_flag`).
2. `v_valuation_bands_5y`: `instrument_id`, `metric_id`, `as_of_date`, `p10`, `p25`, `p50`, `p75`, `p90`, `current_value`, `current_percentile`, `sample_count`, `cadence` (`monthly_pit` vs. `annual_esef`).
3. `v_piotroski_breakdown`: `instrument_id`, `as_of_date`, `check_id` (1..9), `passed` (bool/null), `val_t`, `val_t_minus_1`, `reason_code`, `source_tag_used`.
4. `v_sector_banks_latest`: Dedizierte Spaltenstruktur für Banken (`tangible_equity`, `p_tbv`, `rotce`, `nim`, `efficiency_ratio`, `loan_to_deposit_ratio`, `credit_cost_ratio`, `allowance_coverage_ratio`, `cet1_ratio`, `npl_ratio`).
5. `v_sector_insurers_latest`: Dedizierte Spaltenstruktur für Versicherungen (`premium_growth_yoy`, `loss_ratio`, `expense_ratio_ins`, `combined_ratio`, `investment_yield_ins`, `reserves_to_equity`, `accounting_standard`).
6. `v_sector_reits_latest`: Dedizierte Spaltenstruktur für REITs (`ffo_proxy_ttm`, `p_ffo`, `ffo_yield`, `ffo_payout_ratio`, `reit_net_debt_to_ebitda`, `p_affo`, `ffo_proxy_warning`).
7. `v_filing_delta_latest`: Deterministische 5-Zeilen-Vergleichswerte je Neu-Filing (`as_reported` und `latest_restated` getrennt).
8. `v_red_flags_open`: Alle offenen/gewarnten Red Flags aus `red_flag_scorecard_rules` inkl. `trigger_value`, `threshold`, `severity`, `resolved_at`.
9. `v_data_quality_by_exchange`: Coverage-Matrix je Börse inkl. `esef_mtf_exempt`, `esef_index_gap`, `stale_annual_esef` und `source_tag_unapproved`.

---

## 7. Priorisierung & Umsetzungsfahrplan

| Stufe | Lieferumfang | Voraussetzung |
| :--- | :--- | :--- |
| **Stufe 1 (sofort mit EDGAR v1.2, ohne Kurse)** | `roic_ex_goodwill`, `roce`, `cash_conversion_2y_avg`, `fcf_conversion`, `capex_to_da`, `fcf_after_acquisitions`, `rd_intensity`, `dso`/`dio`/`dpo`/`ccc`, `fcf_payout_ratio`, `share_count_cagr_3y`, `gross_margin_delta_yoy_pp`, `margin_sd_5y_annual`, `positive_years_ratio_5y`, `piotroski_f_score` + DuPont- & Cash-Bridge-Panel + `12h-Delta-Digest` | Bestehende EDGAR-Schritte 1–2 (5.908 Emittenten) + Abgleich 100er-Stichprobe |
| **Stufe 2 (mit Kursquelle EODHD EOD)** | `ev_fcf`, `p_fcf`, `shareholder_yield`, `dividend_yield_cf_proxy`, `altman_z_score`, alle 5 `historical_range`-Perzentilbänder, Screener-Presets 1–7, Scatter-Matrizen (ROIC vs. FCF-Yield, P/TBV vs. ROTCE), Scoring v2-Kombinationen | Nicos Go zur Kursquelle (EODHD 19,99 €/Monat oder Plan B) |
| **Stufe 3 (mit ESEF-Pilot & Spezial-Extraktion)** | Preset 8 (EU/ESEF-Jahres-Screener FR/ES/NL), `v_sector_banks/insurers/reits_latest` inkl. IFRS-17-Check, `cet1_ratio`, `npl_ratio`, `p_affo` (Anhang/MD&A), PDF-Steckbriefe, AI-Erklärungs-Integration | Ergebnisse ESEF-Pilot (FR/ES/NL, 180 Emittenten) & optional Nicos Freigabe für PDF/AI-Layer |

---

*Hinweis zur Transparenz: Alle XBRL-Tag-Namen in `metric_definitions_v1_2.yaml` mit `verify_status: vor_produktivlauf_gegen_taxonomie_pruefen` (insb. `ifrs-full`-Bank-/Versicherungs-/IFRS-17-Tags) müssen vor dem Produktivlauf gegen reale EDGAR-/ESEF-Filings gegengeprüft werden. Dieses Dokument stellt keine Anlageberatung dar.*
