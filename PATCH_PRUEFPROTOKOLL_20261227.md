# Patch- & Prüfprotokoll (Gemini, 27.12.2026)

Alle 3 gepatchten Skripte, 4 Unified-Diff-`.patch`-Dateien (inkl. eigenständiger `fr_combo`-Assertion-Patch-Datei) sowie die EU-/IFRS-Abdeckungstabelle (CSV + MD) liegen als neue Dateien im Google-Drive-Ordner **`trade`** — **keine Originaldatei wurde überschrieben**.

## Transparenz-Hinweis zu den `.patch`-Dateien

Die Google-Drive-Textleseschnittstelle liefert Python-Dateien mit abgeflachter Einrückung und Markdown-Escaping aus. Deshalb wurden die 3 Basisdateien vor dem Patchen sauber mit 4-Leerzeichen-Einrückung rekonstruiert (`orig -> patched`). Alle 4 `.patch`-Dateien sind mathematisch geprüfte Unified Diffs (`diff -u`), können aber gegenüber den byte-exakten Originaldateien im GitHub-Repo `Nime7531/Trade` geringfügige Whitespace-/Zeilennummern-Abweichungen enthalten. Bitte beim Einspielen ggf. mit `git apply --check --ignore-whitespace` prüfen oder direkt gegen die `*_patched.py`-Dateien diffen.

## Ausgelieferte Dateien (mit Prüfsumme)

| Datei (im Drive-Ordner `trade`) | Bytes | Zeilen | SHA-256 |
| :--- | ---: | ---: | :--- |
| `scoring_engine_katalysator_qualitaet_20261226_patched.py` | 96.548 | 2.085 | `ae220b901073d030ece21c111afc46ebb9d39d901f657d6aa892823bdfcad1a3` |
| `01_scoring_engine_katalysator_qualitaet.patch` | 2.791 | 58 | `d82c50cdc4c6140a691a26c59d59572dc1574586db96a26f4958bb570e8f6874` |
| `metrics_pipeline_step3_v2_filing_age_20261226_patched.py` | 27.369 | 661 | `0b72927dd045cd34658c9bab12f8dc996ceaa1cc2b991995b613444653c86174` |
| `02a_metrics_pipeline_step3_v2_filing_age.patch` | 8.998 | 185 | `d4e9c21506f70c3732249262190c8607642038c757594c24fc71c9a89ffb8ccc` |
| `02b_metrics_pipeline_step3_v2_fr_combo_assertion.patch` | 1.033 | 20 | `48bac33352b2425502581f6d92b30ff8110897d3a3710499cb806117a0f0dcc3` |
| `eu_dedup_by_isin_patched.py` | 9.829 | 187 | `d13c2ae20f609c75874d5d48e6c0c1e8a062f8bc9e7d2007ecd2b1570410e01c` |
| `03_eu_dedup_by_isin.patch` | 13.223 | 235 | `901670b65395b012461318e2b4e15db1418fdb013543f723e71954209b98123c` |
| `eu_ifrs_abdeckungstabelle_kernsatz_20261227.csv` | 8.926 | 32 | `1578e515f86fc6437eef4f5b56e0af7b6d5c91892a6cc87c831b0e9eab4d2006` |
| `EU_IFRS_ABDECKUNGSTABELLE_KERNSATZ_20261227.md` | 11.841 | 78 | `9a640873c0065ce1e092b7b0251c24e44a4974caeb4154eb5cfdcf8cc75e83f0` |

## Detailübersicht der Änderungen

### 1. `scoring_engine_katalysator_qualitaet_20261226_patched.py` + `01_scoring_engine_katalysator_qualitaet.patch`
- **`DEFAULT_EXCLUDED_TYPES`:** `"investment_fund"` ergänzt (konsistent zu `metric_definitions_v1_2_1.yaml` → `score_status="excluded_type"`, `score_reason_code="not_applicable_type"`).
- **`score_universe()`:** `effective_min_metrics = min(cfg.min_metrics_per_category, applicable_count)` verhindert, dass Nicht-Dividendenzahler (`kapitalallokation`: 2 anwendbare Kennzahlen), REITs (`wachstum`/`kapitalallokation`: je 2), Banken/Versicherer ohne Dividende (`kapitalallokation`: 1) oder Versicherer ohne 5J-Historie (`bewertung`: 2) pauschal auf `None` fallen. Große Kategorien behalten das Minimum von 3.
  - *Hinweis:* Falls 1-Kennzahl-Kategorien ausgeschlossen werden sollen, optional `max(min(cfg.min_metrics_per_category, applicable_count), 2)` setzen.
- **Neue Regressionstests:** `SYN_FUND` (`investment_fund`) in `_make_synthetic_universe()` und `run_synthetic_tests()` sowie Prüfung in `ausgewogen_v2`, dass Nicht-Dividendenzahler `SYN_CATALYST` alle 6 Kategorien (inkl. `score_kapitalallokation`) behält.
- **Bewusst unverändert:** Fix 2 (`EU_ESEF_ANNUAL` −10 DQ-Punkte, Nicos A/B/C-Entscheidung offen) und Fix 3 (`[estimated]`-Markierung im Veto-Text, laut README bereits am 27.12. um 00:11 Uhr im Repo ergänzt).

### 2. `metrics_pipeline_step3_v2_filing_age_20261226_patched.py` + `02a_...patch` + `02b_...patch`
- **`02a_metrics_pipeline_step3_v2_filing_age.patch` (Haupt-Fixes):**
  - `REASON_CODE_PRIORITY` + `_combine_reason_codes()` ergänzen (`|`-getrennte, deduplizierte Kombination in fester Rangfolge, `"ok"` exklusiv).
  - `us-gaap:LongTermDebt`-Guard repariert: `ShortTermBorrowings` bleibt bei gleichzeitigem `LongTermDebtCurrent` (`st+ltc`) und bei alleinigem `st` erhalten (`short_term_borrowings_retained=True`, `current_components_summed=False`); bei `st` allein ohne `ltc` entfällt auch der falsche Divergenz-Fehlalarm gegen `us-gaap:DebtCurrent`. `ltc` allein bzw. `DebtCurrent` allein behalten das bisherige `cur_val=0.0`-Verhalten (`SYNTH_US_01` unverändert grün).
  - Reason-Codes am Ende von `resolve_debt_with_anchors()` über `_combine_reason_codes()` kombiniert statt überschrieben.
  - `us_by_tag` wird einmal aufgebaut und für Fix 2, Fix 4 und den Guard wiederverwendet.
  - Neue synthetische Testfälle `SYNTH_US_ST_LTC` und `SYNTH_US_ST_ONLY`.
- **`02b_metrics_pipeline_step3_v2_fr_combo_assertion.patch` (eigenständige `fr_combo`-Assertion, baut direkt auf `02a` auf):**
  - Fügt `SYNTH_FR_COMBO` (`ext:DettesLT` 400 EUR mit Anker `ifrs-full:LongtermBorrowings` vs. `ifrs-full:NoncurrentFinancialLiabilities` 450 EUR) hinzu.
  - Prüft explizit: `extension_via_anchor is True`, `divergence_pct > 10.0` (11,11 %) und `reason_code == "debt_candidate_divergence|esef_extension_anchored"`.
- **Bewusst unverändert (optionale Folge-Patches):** `debt_none_reported` → `debt_tag_missing` (Nicos Entscheidung offen) und dimensionaler `filed`-Fallback in `_filing_age_fields()`.

### 3. `eu_dedup_by_isin_patched.py` + `03_eu_dedup_by_isin.patch`
- **`CONDUIT_ISIN_PREFIXES`:** `('IE', 'LU', 'JE', 'GG', 'IM', 'KY', 'BM', 'VG', 'CY', 'NL')` sperrt Holding-/Domizil-Zweitlistings gegen fälschliches `primary_candidate_isin_home_country` → neuer Grundcode `primary_unknown_conduit_isin` (deterministische Sortierung `(mic, ticker)`). Amtliche `ja`-Flags schlagen Conduit weiterhin.
- **CLI statt hartkodiertem Pfad:** `argparse` mit `--base`, `--in-glob` (Default `data/universe_eu2/universum_*.csv`), `--out`, optional `--summary-out` und `--run-self-test`, inkl. `mkdir(parents=True, exist_ok=True)`, sauberem `with open(...)` und Leermengen-Schutz.

### 4. EU-/IFRS-Abdeckungstabelle
- `eu_ifrs_abdeckungstabelle_kernsatz_20261227.csv` (31 Datenzeilen über Gruppen A–C + Sektor-Spezial) und `EU_IFRS_ABDECKUNGSTABELLE_KERNSATZ_20261227.md` (vollständige Doku inkl. Abschnitt D, Stand EU-Backfill 18:32/18:39 Uhr: 1.571/2.112 versucht, 1.483 ok).

## Prüfprotokoll (lokal in Sandbox ausgeführt am 27.12.2026)

- **`py_compile` & AST-Sicherheitsprüfung:** Alle 3 `*_patched.py`-Dateien fehlerfrei kompiliert; keine `eval`/`exec`/`compile`/`__import__`, keine Netzwerk-Imports (`urllib`, `http`, `requests`, `socket`), kein `subprocess`.
- **Unified-Diff-Strukturprüfung:**
  - `01_scoring_engine_katalysator_qualitaet.patch`: {'hunks': 5, 'adds': 15, 'dels': 2}
  - `02a_metrics_pipeline_step3_v2_filing_age.patch`: {'hunks': 6, 'adds': 93, 'dels': 20}
  - `02b_metrics_pipeline_step3_v2_fr_combo_assertion.patch`: {'hunks': 1, 'adds': 11, 'dels': 0}
  - `03_eu_dedup_by_isin.patch`: {'hunks': 1, 'adds': 186, 'dels': 45}
- **Hinweis:** Das System-Binary `patch` war in der Sandbox nicht installiert; alle Hunk-Zähler/Präfixe wurden per Python-Validator geprüft.
- **Selbsttest `scoring_engine_katalysator_qualitaet_20261226_patched.py --run-self-test`:**
  - `status: "ok"`, `tests_passed: 7`, `synthetic_rows: 48` (vorher 47 + `SYN_FUND`), `v1_scored: 40`, `v1_vetoed: 2`, `v1_excluded: 3` (vorher 2 + `SYN_FUND`), `v1_separate: 1`, `v1_insufficient: 2`, `v2_scored: 37`.
- **Selbsttest `metrics_pipeline_step3_v2_filing_age_20261226_patched.py --run-self-test`** (gegen echtes `filing_age_20261226.py`):
  - `self_test: "PASSED"`, `debt_cases_tested: 12` (vorher 9 + `SYNTH_US_ST_LTC` + `SYNTH_US_ST_ONLY` + `SYNTH_FR_COMBO`), `sample_audit_5pct`: 9/9 = `100.0 %`, `passed_100pct_goal: true`.
- **Selbsttest `eu_dedup_by_isin_patched.py --run-self-test`:**
  - `PASSED` (NL-Conduit → `primary_unknown_conduit_isin`, AT → `primary_candidate_isin_home_country` / `XWBO`, IE mit `ja`-Flag → `primary_flag_ja_unique`, ETF ausgeschlossen).

## Prüfkommandos für Muse (im Repo `Nime7531/Trade`)

```bash
# 1. Patches gegen Repo-Dateien testen (optional --ignore-whitespace wegen Drive-Formatierung)
git apply --check --ignore-whitespace 01_scoring_engine_katalysator_qualitaet.patch
git apply --check --ignore-whitespace 02a_metrics_pipeline_step3_v2_filing_age.patch
git apply --check --ignore-whitespace 02b_metrics_pipeline_step3_v2_fr_combo_assertion.patch
git apply --check --ignore-whitespace 03_eu_dedup_by_isin.patch

# 2. Direktprüfung der gepatchten Skripte
python -m py_compile scoring_engine_katalysator_qualitaet_20261226_patched.py metrics_pipeline_step3_v2_filing_age_20261226_patched.py eu_dedup_by_isin_patched.py
python scoring_engine_katalysator_qualitaet_20261226_patched.py --run-self-test
PYTHONPATH=pipeline python metrics_pipeline_step3_v2_filing_age_20261226_patched.py --run-self-test
python eu_dedup_by_isin_patched.py --run-self-test
python eu_dedup_by_isin_patched.py --base ~/workspace/trade-project --out ./out/eu_common_dedup_by_isin.csv
```
