#!/usr/bin/env python3
"""
scoring_engine.py – Lauffähiges Code-Skelett der Markt-Scanner Scoring-Engine
Projekt: Trade – Trading Analyse Tool (Nico, Muse, Gemini, Wuschel)
Stand: 26.12.2026

Grundlagen:
- metric_definitions_v1_2.yaml (Single Source of Truth für Kennzahlen, Sektor-Profile, Grundcodes)
- SCORING_SYSTEM.md (Wuschels Scoring-Entwurf & drei Merksätze)
- scoring_config_v1.yaml (gemeinsamer Scoring-Standard v1/v2, Profile, Red Flags, Vetos, Setups)

Merksätze:
1. Scores sind relativ und erklärbar oder sie sind nichts.
2. AI kommentiert, Code rechnet.
3. Kein Backtest ohne Point-in-Time und Survivorship-Behandlung ist Beweis, sondern Werbung.

Wichtig:
- Keine Null- oder Mittelwert-Imputation bei fehlenden Daten (immer Grundcodes).
- Keine gefälschten Kurse: Alle eingebauten Tests laufen auf explizit als
  "SYNTHETISCH_TEST" markierten Testdaten.
- Eingabe: CSV-Pfad oder pandas.DataFrame (Kennzahlen-Tabelle).
- Ausgabe: Score-DataFrame (inkl. Red-Flags, Vetos, Datenqualität, Setups) +
  vollständige Kennzahlen-Zerlegung (Breakdown-DataFrame) + deterministisches AI-Payload.

CLI-Beispiele:
  python scoring_engine.py --run-self-test
  python scoring_engine.py --input anker_kennzahlen.csv --profile scoring_v1_sofort --output-dir ./out
  python scoring_engine.py --input kennzahlen.csv --metrics-yaml config/metric_definitions_v1_2.yaml \
      --scoring-yaml config/scoring_config_v1.yaml --profile ausgewogen_v2 --winsorize-before-rank
"""

from __future__ import annotations

import argparse
import calendar
import copy
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None


# ---------------------------------------------------------------------------
# 1. Konstanten & eingebauter Fallback (spiegelt v1.2 + scoring_config_v1)
# ---------------------------------------------------------------------------

SCORING_ENGINE_VERSION = "v1.2-skeleton-1.0.0"

DEFAULT_REASON_PRECEDENCE: List[Tuple[int, List[str]]] = [
    (1, ["not_applicable_type"]),
    (2, ["not_applicable_sector"]),
    (3, ["not_implemented_mvp"]),
    (4, [
        "esef_mtf_exempt", "esef_index_gap", "esef_standalone_only",
        "missing_cik", "missing_lei", "no_filing", "delisted_no_data",
    ]),
    (5, ["insufficient_history_new_cik", "fiscal_change"]),
    (6, ["ambiguous_currency", "currency_mismatch", "unit_mismatch"]),
    (7, ["eps_ads_basis_unverified"]),
    (8, ["invalid_zero_shares", "share_count_mismatch"]),
    (9, [
        "source_tag_unapproved", "sector_tag_incomplete", "missing_tag",
        "missing_period", "ttm_incomplete", "period_mismatch", "missing_input",
    ]),
    (10, ["missing_price", "stale_price", "stale_annual_esef", "missing_fx_rate"]),
    (11, ["zero_denominator", "neg_denominator"]),
    (12, [
        "suspect_outlier", "restatement_warning", "earnings_preview_only",
        "ffo_proxy_warning", "esef_extension_anchored", "annual_only",
    ]),
    (99, ["ok"]),
]

DEFAULT_KEY_ALIASES: Dict[str, str] = {
    "ev_to_ebitda": "ev_ebitda",
    "ev_to_sales": "ev_revenue",
    "accruals_ratio": "accruals",
    "net_debt_to_ebitda": "net_debt_ebitda",
    "revenue_yoy": "revenue_yoy_pct",
    "own_5y_valuation_pct": "pe_5y_percentile",
}

DEFAULT_REASON_LABELS: Dict[str, str] = {
    "ok": "OK",
    "not_applicable_type": "Nicht anwendbar (Typ)",
    "not_applicable_sector": "Nicht anwendbar (Sektor)",
    "not_implemented_mvp": "Spätere Stufe (MVP+)",
    "esef_mtf_exempt": "MTF ohne ESEF-Pflicht",
    "esef_index_gap": "ESEF-Index-Lücke",
    "esef_standalone_only": "Nur Einzelabschluss",
    "esef_extension_anchored": "Anker-Erweiterungstag",
    "missing_cik": "Ohne CIK",
    "missing_lei": "Ohne LEI",
    "no_filing": "Kein Filing",
    "delisted_no_data": "Delistet ohne Daten",
    "insufficient_history_new_cik": "Historie zu kurz / neue ID",
    "fiscal_change": "GJ-Umstellung",
    "ambiguous_currency": "Währung/Untereinheit unklar",
    "currency_mismatch": "Währungs-Mismatch",
    "unit_mismatch": "Einheiten-Mismatch",
    "eps_ads_basis_unverified": "ADS-Basis ungeprüft",
    "invalid_zero_shares": "Aktienzahl = 0",
    "share_count_mismatch": "Aktienzahl unplausibel",
    "source_tag_unapproved": "Neues Tag ungeprüft",
    "sector_tag_incomplete": "Sektor-Tag unvollständig",
    "missing_tag": "Tag fehlt",
    "missing_period": "Periode fehlt",
    "ttm_incomplete": "TTM unvollständig",
    "period_mismatch": "Perioden-Mismatch",
    "missing_input": "Eingangswert fehlt",
    "missing_price": "Kurs fehlt",
    "stale_price": "Kurs veraltet",
    "stale_annual_esef": "ESEF-Bericht veraltet",
    "missing_fx_rate": "FX-Kurs fehlt",
    "zero_denominator": "Nicht sinnvoll (Nenner = 0)",
    "neg_denominator": "Nicht sinnvoll (Nenner <= 0)",
    "suspect_outlier": "Unplausibler Ausreißer",
    "restatement_warning": "Restatement-Warnung (8-K 4.02)",
    "earnings_preview_only": "8-K Vorschau (2.02)",
    "ffo_proxy_warning": "FFO-Näherung (kein NAREIT)",
    "annual_only": "Nur Jahreswerte (FY)",
    "category_insufficient_metrics": "Kategorie nicht bewertbar (zu wenige Kennzahlen)",
    "total_insufficient_categories": "Gesamtscore nicht bewertbar (zu wenige Kategorien)",
    "incomplete_core": "Bewertung/Qualität fehlt (kein Kandidat)",
    "report_overdue": "Bericht überfällig",
    "filing_not_yet_available": "Filing zum Stichtag noch nicht verfügbar",
}

DEFAULT_EXCLUDED_TYPES = {
    "etf", "etn", "etc", "spac", "spac_unit", "warrant_right",
    "structured_product", "structured_unit", "vorzugsaktie", "anleihe", "unbekannt",
}

DEFAULT_SEPARATE_TYPES = {"reit", "cef_bdc", "mlp_lp_unit"}

DEFAULT_INCLUDED_TYPES = {"stammaktie", "adr"}

DEFAULT_SECTOR_PROFILES: Dict[str, Dict[str, Any]] = {
    "bank": {
        "sic_ranges": ["6020-6036", "6090-6099", "6140-6163"],
        "nace_prefixes": ["K64.1", "K64.9"],
        "excluded_metrics": {
            "ev", "enterprise_value_incl_op_leases", "ps_ratio", "ev_revenue",
            "ev_ebitda", "ev_ebit", "fcf_yield", "ev_fcf", "p_fcf", "peg_trailing",
            "ev_ebitda_5y_percentile", "fcf_yield_5y_percentile", "gross_margin",
            "ebit_margin", "ebitda_margin", "fcf_margin", "roic", "roic_ex_goodwill",
            "roce", "cash_conversion", "cash_conversion_2y_avg", "fcf_conversion",
            "accruals", "capex_intensity", "capex_to_da", "fcf_after_acquisitions",
            "rd_intensity", "dso_days", "dio_days", "dpo_days",
            "cash_conversion_cycle_days", "fcf_payout_ratio", "buyback_balance_to_fcf",
            "net_debt_ebitda", "net_debt_fcf", "interest_coverage", "current_ratio",
            "quick_ratio", "debt_to_equity", "altman_z_score", "ebit_yoy_pct",
            "ebit_cagr_3y", "fcf_yoy", "fcf_cagr_3y", "gross_margin_delta_yoy_pp",
            "piotroski_f_score",
        },
    },
    "insurance": {
        "sic_ranges": ["6310-6321", "6330-6361"],
        "nace_prefixes": ["K65.1", "K65.2"],
        "excluded_metrics": {
            "ev_revenue", "ev_ebitda", "fcf_yield", "ev_fcf", "p_fcf",
            "ev_ebitda_5y_percentile", "fcf_yield_5y_percentile", "gross_margin",
            "ebit_margin", "ebitda_margin", "fcf_margin", "roic", "roic_ex_goodwill",
            "roce", "cash_conversion", "cash_conversion_2y_avg", "fcf_conversion",
            "accruals", "capex_intensity", "capex_to_da", "fcf_after_acquisitions",
            "rd_intensity", "dso_days", "dio_days", "dpo_days",
            "cash_conversion_cycle_days", "fcf_payout_ratio", "buyback_balance_to_fcf",
            "net_debt_ebitda", "net_debt_fcf", "current_ratio", "quick_ratio",
            "debt_to_equity", "altman_z_score", "ebit_yoy_pct", "ebit_cagr_3y",
            "fcf_yoy", "fcf_cagr_3y", "gross_margin_delta_yoy_pp", "piotroski_f_score",
        },
    },
    "health_insurer": {
        "sic_ranges": ["6324-6324"],
        "nace_prefixes": [],
        "excluded_metrics": {
            "gross_margin", "gross_margin_delta_yoy_pp", "ev_ebitda",
            "ev_ebitda_5y_percentile", "dso_days", "dio_days", "dpo_days",
            "cash_conversion_cycle_days", "altman_z_score",
        },
    },
    "reit_sic": {
        "sic_ranges": ["6798-6798"],
        "nace_prefixes": ["L68.2"],
        "excluded_metrics": {
            "ev", "enterprise_value_incl_op_leases", "pe_ttm", "earnings_yield",
            "ev_revenue", "ev_ebitda", "ev_ebit", "ev_fcf", "p_fcf", "fcf_yield",
            "peg_trailing", "pe_5y_percentile", "pe_5y_median_gap_pct",
            "ev_ebitda_5y_percentile", "fcf_yield_5y_percentile", "gross_margin",
            "ebitda_margin", "gross_margin_delta_yoy_pp", "rd_intensity",
            "dso_days", "dio_days", "dpo_days", "cash_conversion_cycle_days",
            "payout_ratio", "fcf_payout_ratio", "payout_discipline",
            "net_debt_ebitda", "net_debt_fcf", "altman_z_score", "piotroski_f_score",
        },
    },
}

DEFAULT_PROFILES: Dict[str, Dict[str, Any]] = {
    "scoring_v1_sofort": {
        "description": "Startmodus (4 Kategorien): sofort rechenbar auf EDGAR + EOD-Tageskursen.",
        "min_categories": 3,
        "weights": {
            "bewertung": 35,
            "qualitaet": 35,
            "stabilitaet": 20,
            "momentum": 10,
        },
    },
    "ausgewogen_v2": {
        "description": "Vollmodell (6 Kategorien): Bewertung/Qualität 25, Wachstum/Stabilität 15, Momentum/Kapitalallokation 10.",
        "min_categories": 4,
        "weights": {
            "bewertung": 25,
            "qualitaet": 25,
            "wachstum": 15,
            "stabilitaet": 15,
            "momentum": 10,
            "kapitalallokation": 10,
        },
    },
    "value_qualitaet": {
        "description": "Fokus auf günstige, hochprofitable Qualitätsunternehmen.",
        "min_categories": 4,
        "weights": {
            "bewertung": 30,
            "qualitaet": 30,
            "wachstum": 10,
            "stabilitaet": 15,
            "momentum": 5,
            "kapitalallokation": 10,
        },
    },
    "wachstum_compounder": {
        "description": "Fokus auf strukturelle Wachstumsunternehmen (geringere Bewertungsgewichtung).",
        "min_categories": 4,
        "weights": {
            "bewertung": 15,
            "qualitaet": 25,
            "wachstum": 30,
            "stabilitaet": 15,
            "momentum": 10,
            "kapitalallokation": 5,
        },
    },
    "turnaround_ruecksetzer": {
        "description": "Fokus auf Bilanzstärke und günstige Bewertung bei Kursrücksetzern.",
        "min_categories": 4,
        "weights": {
            "bewertung": 25,
            "qualitaet": 25,
            "wachstum": 10,
            "stabilitaet": 25,
            "momentum": 10,
            "kapitalallokation": 5,
        },
    },
}

# Standard-Kennzahlen je Kategorie (kanonische IDs aus metric_definitions_v1_2.yaml)
DEFAULT_CATEGORY_METRICS: Dict[str, List[Dict[str, Any]]] = {
    "bewertung": [
        {"key": "ev_ebitda", "direction": "lower_better", "exclude_profiles": ["bank", "insurance", "health_insurer", "reit_sic"], "require_positive": True, "requires_price": True},
        {"key": "ev_revenue", "direction": "lower_better", "exclude_profiles": ["bank", "insurance", "reit_sic"], "require_positive": True, "requires_price": True},
        {"key": "pe_ttm", "direction": "lower_better", "exclude_profiles": ["reit_sic"], "require_positive": True, "requires_price": True},
        {"key": "fcf_yield", "direction": "higher_better", "exclude_profiles": ["bank", "insurance", "reit_sic"], "requires_price": True},
        {"key": "pb_ratio", "direction": "lower_better", "only_profiles": ["bank", "insurance"], "require_positive": True, "requires_price": True},
        {"key": "pe_5y_percentile", "direction": "lower_better", "exclude_profiles": ["reit_sic"], "optional_coverage": True, "requires_price": True},
    ],
    "qualitaet": [
        {"key": "roic", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"]},
        {"key": "roe", "direction": "higher_better", "require_positive_equity": True},
        {"key": "gross_margin", "direction": "higher_better", "exclude_profiles": ["bank", "insurance", "health_insurer", "reit_sic"]},
        {"key": "ebit_margin", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"]},
        {"key": "fcf_margin", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"]},
        {"key": "cash_conversion", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"], "require_positive_ni": True},
        {"key": "accruals", "direction": "lower_better", "exclude_profiles": ["bank", "insurance"]},
    ],
    "wachstum": [
        {"key": "revenue_yoy_pct", "direction": "higher_better"},
        {"key": "revenue_cagr_3y", "direction": "higher_better"},
        {"key": "eps_diluted_yoy", "direction": "higher_better", "require_positive_prior_flag": "eps_prior_nonpos"},
        {"key": "eps_cagr_3y", "direction": "higher_better", "require_positive_prior_flag": "eps_3y_prior_nonpos"},
        {"key": "fcf_yoy", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"], "require_positive_prior_flag": "fcf_prior_nonpos"},
    ],
    "stabilitaet": [
        {"key": "net_debt_ebitda", "direction": "lower_better", "exclude_profiles": ["bank", "insurance", "reit_sic"]},
        {"key": "interest_coverage", "direction": "higher_better", "exclude_profiles": ["bank"], "cap_at": 100.0},
        {"key": "current_ratio", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"]},
        {"key": "equity_ratio", "direction": "higher_better"},
        {"key": "earnings_stability_cv", "direction": "lower_better", "optional_coverage": True},
        {"key": "positive_quarters_ratio", "direction": "higher_better", "optional_coverage": True},
    ],
    "momentum": [
        {"key": "ret_12m_excl_1m", "direction": "higher_better", "requires_price": True},
        {"key": "ret_6m_excl_1m", "direction": "higher_better", "requires_price": True},
        {"key": "ret_3m", "direction": "higher_better", "requires_price": True},
        {"key": "dist_sma200_pct", "direction": "higher_better", "requires_price": True},
        {"key": "dist_52w_high_pct", "direction": "higher_better", "requires_price": True},
        {"key": "rel_strength_sector_6m", "direction": "higher_better", "requires_price": True},
    ],
    "kapitalallokation": [
        {"key": "share_count_yoy_pct", "direction": "lower_better"},
        {"key": "buyback_balance_to_fcf", "direction": "higher_better", "exclude_profiles": ["bank", "insurance"]},
        {"key": "dividend_growth_3y", "direction": "higher_better", "skip_if_no_dividend": True},
        {"key": "payout_discipline", "direction": "target_band", "target_band": [0.20, 0.70], "skip_if_no_dividend": True, "source_metric": "payout_ratio"},
    ],
}

# Eigene Kennzahlen-Sets für Banken, Versicherungen und (optional) REITs
SPECIAL_PROFILE_CATEGORY_OVERRIDES: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "bank": {
        "bewertung": [
            {"key": "p_tbv", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pb_ratio", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pe_ttm", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pb_5y_percentile", "direction": "lower_better", "optional_coverage": True, "requires_price": True},
        ],
        "qualitaet": [
            {"key": "rotce", "direction": "higher_better"},
            {"key": "roe", "direction": "higher_better", "require_positive_equity": True},
            {"key": "roa", "direction": "higher_better"},
            {"key": "nim", "direction": "higher_better", "proxy_flag": True},
            {"key": "efficiency_ratio", "direction": "lower_better"},
        ],
        "stabilitaet": [
            {"key": "equity_ratio", "direction": "higher_better"},
            {"key": "loan_to_deposit_ratio", "direction": "lower_better"},
            {"key": "credit_cost_ratio", "direction": "lower_better"},
            {"key": "allowance_coverage_ratio", "direction": "higher_better"},
            {"key": "earnings_stability_cv", "direction": "lower_better", "optional_coverage": True},
            {"key": "positive_quarters_ratio", "direction": "higher_better", "optional_coverage": True},
        ],
        "wachstum": [
            {"key": "revenue_yoy_pct", "direction": "higher_better"},
            {"key": "revenue_cagr_3y", "direction": "higher_better"},
            {"key": "eps_diluted_yoy", "direction": "higher_better"},
            {"key": "eps_cagr_3y", "direction": "higher_better"},
        ],
        "kapitalallokation": [
            {"key": "share_count_yoy_pct", "direction": "lower_better"},
            {"key": "dividend_growth_3y", "direction": "higher_better", "skip_if_no_dividend": True},
            {"key": "payout_discipline", "direction": "target_band", "target_band": [0.20, 0.70], "skip_if_no_dividend": True, "source_metric": "payout_ratio"},
        ],
    },
    "insurance": {
        "bewertung": [
            {"key": "pb_ratio", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pe_ttm", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pb_5y_percentile", "direction": "lower_better", "optional_coverage": True, "requires_price": True},
        ],
        "qualitaet": [
            {"key": "roe", "direction": "higher_better", "require_positive_equity": True},
            {"key": "roa", "direction": "higher_better"},
            {"key": "combined_ratio", "direction": "lower_better"},
            {"key": "loss_ratio", "direction": "lower_better"},
            {"key": "expense_ratio_ins", "direction": "lower_better"},
            {"key": "investment_yield_ins", "direction": "higher_better", "proxy_flag": True},
        ],
        "stabilitaet": [
            {"key": "equity_ratio", "direction": "higher_better"},
            {"key": "reserves_to_equity", "direction": "lower_better"},
            {"key": "interest_coverage", "direction": "higher_better", "cap_at": 100.0},
            {"key": "earnings_stability_cv", "direction": "lower_better", "optional_coverage": True},
            {"key": "positive_quarters_ratio", "direction": "higher_better", "optional_coverage": True},
        ],
        "wachstum": [
            {"key": "premium_growth_yoy", "direction": "higher_better"},
            {"key": "revenue_yoy_pct", "direction": "higher_better"},
            {"key": "eps_diluted_yoy", "direction": "higher_better"},
            {"key": "eps_cagr_3y", "direction": "higher_better"},
        ],
        "kapitalallokation": [
            {"key": "share_count_yoy_pct", "direction": "lower_better"},
            {"key": "dividend_growth_3y", "direction": "higher_better", "skip_if_no_dividend": True},
            {"key": "payout_discipline", "direction": "target_band", "target_band": [0.20, 0.70], "skip_if_no_dividend": True, "source_metric": "payout_ratio"},
        ],
    },
    "reit_sic": {
        "bewertung": [
            {"key": "p_ffo", "direction": "lower_better", "require_positive": True, "requires_price": True, "proxy_flag": True},
            {"key": "ffo_yield", "direction": "higher_better", "requires_price": True, "proxy_flag": True},
            {"key": "pb_ratio", "direction": "lower_better", "require_positive": True, "requires_price": True},
            {"key": "pb_5y_percentile", "direction": "lower_better", "optional_coverage": True, "requires_price": True},
        ],
        "qualitaet": [
            {"key": "roe", "direction": "higher_better", "require_positive_equity": True},
            {"key": "roa", "direction": "higher_better"},
            {"key": "ebit_margin", "direction": "higher_better"},
            {"key": "fcf_margin", "direction": "higher_better"},
        ],
        "stabilitaet": [
            {"key": "reit_net_debt_to_ebitda", "direction": "lower_better"},
            {"key": "interest_coverage", "direction": "higher_better", "cap_at": 100.0},
            {"key": "equity_ratio", "direction": "higher_better"},
            {"key": "ffo_payout_ratio", "direction": "lower_better", "proxy_flag": True},
        ],
        "wachstum": [
            {"key": "revenue_yoy_pct", "direction": "higher_better"},
            {"key": "revenue_cagr_3y", "direction": "higher_better"},
        ],
        "kapitalallokation": [
            {"key": "share_count_yoy_pct", "direction": "lower_better"},
            {"key": "dividend_growth_3y", "direction": "higher_better", "skip_if_no_dividend": True},
        ],
    },
}

# Sichere Spalten-Aliase für direkten Input (z. B. anker_kennzahlen.csv)
INPUT_COLUMN_ALIASES: Dict[str, str] = {
    "company": "company_name",
    "type": "security_type",
    "sector": "sector_text",
    "ev_to_ebitda": "ev_ebitda",
    "ev_to_sales": "ev_revenue",
    "accruals_ratio": "accruals",
    "net_debt_to_ebitda": "net_debt_ebitda",
    "revenue_yoy": "revenue_yoy_pct",
    "own_5y_valuation_pct": "pe_5y_percentile",
    "ebitda": "ebitda_ttm",
    "revenue": "revenue_ttm",
    "net_income": "net_income_ttm",
    "cfo": "cfo_ttm",
    "fcf": "fcf_ttm",
}

US_FORMS_180D = {"10-Q", "10-K", "10-Q/A", "10-K/A", "8-K"}
ANNUAL_FORMS_400D = {"20-F", "20-F/A", "40-F", "40-F/A", "ESEF", "ESEF_ANNUAL"}
DATA_INTEGRITY_BLOCKS = {
    "invalid_zero_shares", "share_count_mismatch", "currency_mismatch",
    "unit_mismatch", "ambiguous_currency",
}


# ---------------------------------------------------------------------------
# 2. Konfiguration (YAML-Lader mit sauberem Fallback)
# ---------------------------------------------------------------------------

@dataclass
class ScoringConfig:
    """Gebündelte Konfiguration für die Scoring-Engine (geladen aus v1.2 + scoring_config_v1)."""

    scoring_version: str = SCORING_ENGINE_VERSION
    min_peer_group_size: int = 30
    winsorize_limits: Tuple[float, float] = (0.01, 0.99)
    winsorize_before_rank: bool = False  # False = laut scoring_config_v1 (Perzentil selbst robust); True = vor Ranking winsorisieren
    allow_small_global_peer: bool = True  # erlaubt Scoring mit Warnflag peer_scope=small_sample bei z. B. 50er-Tests
    min_metric_coverage_per_category: float = 0.50
    min_metrics_per_category_absolute: int = 3  # Wuschel Fix 1: max(3, ceil(50% definierte))
    dq_max_total_deduction: float = 40.0  # Wuschel Fix 2: Abzugs-Cap
    us_annual_only_dq_penalty: float = 15.0
    max_total_deduction: float = 25.0
    min_score_floor: float = 1.0
    adr_annual_only_dq_penalty: float = 10.0
    fx_mismatch_dq_penalty: float = 5.0
    broad_peer_dq_penalty: float = 5.0
    small_sample_dq_penalty: float = 5.0  # broad/small_sample nur einmal -5 (Fix 2)
    include_separate_reits: bool = False  # REITs standardmäßig getrennt halten
    min_dq_for_setup: float = 70.0
    separate_eu_esef_peers: bool = True

    profiles: Dict[str, Dict[str, Any]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_PROFILES))
    category_metrics: Dict[str, List[Dict[str, Any]]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_CATEGORY_METRICS))
    special_category_overrides: Dict[str, Dict[str, List[Dict[str, Any]]]] = field(
        default_factory=lambda: copy.deepcopy(SPECIAL_PROFILE_CATEGORY_OVERRIDES)
    )
    sector_profiles: Dict[str, Dict[str, Any]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_SECTOR_PROFILES))
    reason_precedence: List[Tuple[int, List[str]]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_REASON_PRECEDENCE))
    reason_labels: Dict[str, str] = field(default_factory=lambda: copy.deepcopy(DEFAULT_REASON_LABELS))
    key_aliases: Dict[str, str] = field(default_factory=lambda: copy.deepcopy(DEFAULT_KEY_ALIASES))
    excluded_types: set = field(default_factory=lambda: set(DEFAULT_EXCLUDED_TYPES))
    separate_types: set = field(default_factory=lambda: set(DEFAULT_SEPARATE_TYPES))
    included_types: set = field(default_factory=lambda: set(DEFAULT_INCLUDED_TYPES))
    loaded_sources: List[str] = field(default_factory=lambda: ["builtin_fallback_v1_2"])

    def precedence_rank(self, code: str) -> int:
        for rank, codes in self.reason_precedence:
            if code in codes:
                return rank
        return 50

    def resolve_reason(self, codes: Iterable[str]) -> str:
        valid = [c for c in codes if c]
        if not valid:
            return "missing_input"
        return sorted(set(valid), key=lambda c: (self.precedence_rank(c), c))[0]

    def canonical_metric_key(self, key: str) -> str:
        return self.key_aliases.get(key, key)


def load_scoring_config(
    metrics_yaml_path: Optional[str | Path] = None,
    scoring_yaml_path: Optional[str | Path] = None,
    winsorize_before_rank: bool = False,
    allow_small_global_peer: bool = True,
    include_separate_reits: bool = False,
) -> ScoringConfig:
    """Lädt optional metric_definitions_v1_2.yaml und scoring_config_v1.yaml über PyYAML."""
    cfg = ScoringConfig(
        winsorize_before_rank=winsorize_before_rank,
        allow_small_global_peer=allow_small_global_peer,
        include_separate_reits=include_separate_reits,
    )

    if yaml is None and (metrics_yaml_path or scoring_yaml_path):
        cfg.loaded_sources.append("pyyaml_nicht_installiert_fallback_genutzt")
        return cfg

    if metrics_yaml_path and Path(metrics_yaml_path).exists() and yaml is not None:
        raw_m = yaml.safe_load(Path(metrics_yaml_path).read_text(encoding="utf-8")) or {}
        if isinstance(raw_m, dict):
            if "reason_code_precedence" in raw_m:
                cfg.reason_precedence = [
                    (int(item["rank"]), list(item["codes"]))
                    for item in raw_m["reason_code_precedence"]
                    if "rank" in item and "codes" in item
                ]
            if "reason_codes" in raw_m and isinstance(raw_m["reason_codes"], dict):
                for code, meta in raw_m["reason_codes"].items():
                    if isinstance(meta, dict):
                        cfg.reason_labels[str(code)] = str(meta.get("label_de", code))
            if "key_aliases_scoring_to_metrics" in raw_m and isinstance(raw_m["key_aliases_scoring_to_metrics"], dict):
                cfg.key_aliases.update(raw_m["key_aliases_scoring_to_metrics"])
            if "sector_profiles" in raw_m and isinstance(raw_m["sector_profiles"], dict):
                for sp_name, sp_meta in raw_m["sector_profiles"].items():
                    if isinstance(sp_meta, dict):
                        cfg.sector_profiles[sp_name] = {
                            "sic_ranges": list(sp_meta.get("sic_ranges", [])),
                            "nace_prefixes": list(sp_meta.get("nace_prefixes", [])),
                            "excluded_metrics": set(sp_meta.get("excluded_metrics", [])),
                        }
            if "peer_group_rules" in raw_m and isinstance(raw_m["peer_group_rules"], dict):
                cfg.min_peer_group_size = int(raw_m["peer_group_rules"].get("min_group_size", cfg.min_peer_group_size))
            cfg.scoring_version = str(raw_m.get("formula_version", cfg.scoring_version))
            cfg.loaded_sources = [str(metrics_yaml_path)]

    if scoring_yaml_path and Path(scoring_yaml_path).exists() and yaml is not None:
        raw_s = yaml.safe_load(Path(scoring_yaml_path).read_text(encoding="utf-8")) or {}
        if isinstance(raw_s, dict):
            norm = raw_s.get("normalization", {}) or {}
            if "peer_group_min_size" in norm:
                cfg.min_peer_group_size = int(norm["peer_group_min_size"])
            wlim = norm.get("winsorize_for_display_stats_only")
            if isinstance(wlim, list) and len(wlim) == 2:
                cfg.winsorize_limits = (float(wlim[0]), float(wlim[1]))
            md = raw_s.get("missing_data", {}) or {}
            if "min_metric_coverage_per_category" in md:
                cfg.min_metric_coverage_per_category = float(md["min_metric_coverage_per_category"])
            if "adr_annual_only_dq_penalty" in md:
                cfg.adr_annual_only_dq_penalty = float(md["adr_annual_only_dq_penalty"])
            if "fx_mismatch_dq_penalty" in md:
                cfg.fx_mismatch_dq_penalty = float(md["fx_mismatch_dq_penalty"])
            rf = raw_s.get("red_flags", {}) or {}
            if "max_total_deduction" in rf:
                cfg.max_total_deduction = float(rf["max_total_deduction"])
            if "min_score_floor" in rf:
                cfg.min_score_floor = float(rf["min_score_floor"])
            if "profiles" in raw_s and isinstance(raw_s["profiles"], dict):
                v1_min = int(md.get("v1_min_categories_required", 3))
                v2_min = int(md.get("v2_min_categories_required", 4))
                new_profiles: Dict[str, Dict[str, Any]] = {}
                for pname, pmeta in raw_s["profiles"].items():
                    if not isinstance(pmeta, dict) or "weights" not in pmeta:
                        continue
                    weights = {str(k): float(v) for k, v in pmeta["weights"].items()}
                    total_w = sum(weights.values())
                    if abs(total_w - 100.0) > 1e-6:
                        raise ValueError(f"Scoring-Profil '{pname}' summiert sich auf {total_w}, erwartet 100.")
                    new_profiles[pname] = {
                        "description": str(pmeta.get("description", "")),
                        "min_categories": v1_min if len(weights) <= 4 else v2_min,
                        "weights": weights,
                    }
                if new_profiles:
                    cfg.profiles = new_profiles
            if "builtin_fallback_v1_2" in cfg.loaded_sources:
                cfg.loaded_sources = [str(scoring_yaml_path)]
            else:
                cfg.loaded_sources.append(str(scoring_yaml_path))

    # Profil-Summen-Invariante immer prüfen
    for pname, pmeta in cfg.profiles.items():
        wsum = sum(float(v) for v in pmeta["weights"].values())
        if abs(wsum - 100.0) > 1e-6:
            raise ValueError(f"Profil '{pname}' hat Gewichtssumme {wsum} != 100.")

    return cfg


# ---------------------------------------------------------------------------
# 3. Hilfsfunktionen: Typ-/Sektor-Erkennung, Mathe, Normierung
# ---------------------------------------------------------------------------

def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, (float, np.floating)):
        return bool(np.isnan(val) or np.isinf(val))
    if isinstance(val, str):
        return val.strip() == "" or val.strip().lower() in {"nan", "none", "null"}
    return bool(pd.isna(val))


def _to_float(val: Any) -> Optional[float]:
    if _is_missing(val):
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _to_bool(val: Any) -> bool:
    if _is_missing(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (int, float, np.integer, np.floating)):
        return float(val) != 0.0
    return str(val).strip().lower() in {"1", "true", "yes", "ja", "y", "t"}


def _parse_date(val: Any) -> Optional[date]:
    if _is_missing(val):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:19] if "T" in s else s, fmt).date()
        except ValueError:
            continue
    try:
        return pd.to_datetime(s).date()
    except Exception:
        return None


def _add_months(d: date, months: int) -> date:
    """Kalendermonate addieren (Monatsende klemmen), z. B. period_end + 4 Monate."""
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


def filing_info(row: Mapping[str, Any], as_of_date: Optional[str] = None) -> Dict[str, Any]:
    """
    Wuschel Fix 3: Alter/Veto/Point-in-Time nur ab available_date
    (Filed-/Published-Datum), nie ab period_end und nie ab Abrufdatum.
    Fehlt available_date bei annual (EU/ADR): Schätzung period_end + 4 Monate.
    Legacy: days_since_last_filing wird als Alter akzeptiert (keine Datumsfelder).
    """
    ref = _parse_date(as_of_date) or date.today()
    form = str(row.get("filing_form", "") or "").strip().upper()
    is_annual = form in ANNUAL_FORMS_400D or row.get("_region_cadence") == "EU_ESEF_ANNUAL" \
        or str(row.get("reporting_cadence", "") or "").lower() == "annual_only"
    period_end = None
    for c in ("period_end", "fiscal_period_end", "period_end_date"):
        period_end = _parse_date(row.get(c))
        if period_end:
            break
    available = None
    for c in ("available_date", "filed_date", "filing_date", "published_date", "publication_date"):
        available = _parse_date(row.get(c))
        if available:
            break
    estimated = _to_bool(row.get("available_estimated"))
    if available is None and period_end is not None and is_annual:
        available = _add_months(period_end, 4)
        estimated = True
    days_since = _to_float(row.get("days_since_last_filing"))
    age_days = float((ref - available).days) if available is not None else days_since
    expected = _parse_date(row.get("expected_next_date"))
    if expected is None and is_annual and period_end is not None:
        expected = _add_months(period_end, 16)  # +12 Monate GJ + 4 Monate Frist
    elif expected is None and is_annual and available is not None:
        expected = _add_months(available, 12)
    overdue_days = float((ref - expected).days) if expected is not None else None
    not_yet = bool(available is not None and available > ref)
    return {
        "reference_date": ref, "is_annual": is_annual, "period_end": period_end,
        "available_date": available, "available_estimated": estimated,
        "expected_next_date": expected, "age_days": age_days,
        "overdue_days": overdue_days, "not_yet_available": not_yet,
        "report_overdue": bool(overdue_days is not None and overdue_days > 0 and not not_yet),
        "has_availability_info": bool(available is not None or days_since is not None),
    }


def _parse_sic_int(val: Any) -> Optional[int]:
    if _is_missing(val):
        return None
    s = re.sub(r"\D", "", str(val))
    if not s:
        return None
    return int(s[:4].zfill(4))


def _sic_in_ranges(sic_int: int, ranges: Sequence[str]) -> bool:
    for r in ranges:
        if "-" in r:
            lo_s, hi_s = r.split("-", 1)
            lo, hi = int(lo_s), int(hi_s)
        else:
            lo = hi = int(r)
        if lo <= sic_int <= hi:
            return True
    return False


def detect_sector_profile(row: Mapping[str, Any], cfg: ScoringConfig) -> str:
    """Bestimmt das Sektor-Profil aus explizitem Feld, SIC, NACE oder konservativem Fallback."""
    explicit = row.get("sector_profile")
    if not _is_missing(explicit):
        ep = str(explicit).strip().lower()
        if ep in {"bank", "insurance", "health_insurer", "reit_sic", "standard"}:
            return ep
        if ep == "reit":
            return "reit_sic"

    sec_type = str(row.get("security_type", "")).strip().lower()
    if sec_type == "reit":
        return "reit_sic"

    sic_int = _parse_sic_int(row.get("sic"))
    if sic_int is not None:
        for sp_name in ("bank", "health_insurer", "insurance", "reit_sic"):
            sp = cfg.sector_profiles.get(sp_name, {})
            if _sic_in_ranges(sic_int, sp.get("sic_ranges", [])):
                return sp_name

    nace = str(row.get("nace", "") or "").strip().upper()
    if nace:
        for sp_name in ("bank", "insurance", "reit_sic"):
            sp = cfg.sector_profiles.get(sp_name, {})
            for pref in sp.get("nace_prefixes", []):
                if nace.startswith(pref.upper()):
                    return sp_name

    # Vorsichtiger Text-Fallback nur für klare SIC-Beschreibungen (z. B. anker_kennzahlen.csv)
    sec_text = str(row.get("sector_text", "") or "").lower()
    if "hospital & medical service plans" in sec_text:
        return "health_insurer"
    if any(k in sec_text for k in ["national commercial banks", "state commercial banks", "savings institutions"]):
        return "bank"
    if any(k in sec_text for k in ["fire, marine & casualty insurance", "life insurance", "accident & health insurance"]):
        return "insurance"
    if "real estate investment trust" in sec_text:
        return "reit_sic"

    return "standard"


def derive_region_cadence(row: Mapping[str, Any], separate_eu_esef: bool = True) -> str:
    """Trennt EU/ESEF-Jahresdaten strikt von US-EDGAR-Quartals-TTM-Daten."""
    if not separate_eu_esef:
        return "GLOBAL"
    explicit = row.get("region_cadence")
    if not _is_missing(explicit):
        return str(explicit).strip().upper()

    source = str(row.get("data_source", "") or row.get("source", "") or "").lower()
    region = str(row.get("region_group", "") or row.get("region", "") or "").upper()
    form = str(row.get("filing_form", "") or "").upper()
    cadence = str(row.get("reporting_cadence", "") or "").lower()

    if "esef" in source or form.startswith("ESEF") or (region in {"EU", "EEA_NON_EU"} and cadence == "annual_only"):
        return "EU_ESEF_ANNUAL"
    return "US_TTM"


def normalize_input_dataframe(df: pd.DataFrame, cfg: ScoringConfig) -> pd.DataFrame:
    """Normiert Spaltennamen (Aliase inkl. anker_kennzahlen.csv) ohne Werte zu erfinden."""
    out = df.copy()
    rename_map: Dict[str, str] = {}
    for col in out.columns:
        low = str(col).strip()
        target = INPUT_COLUMN_ALIASES.get(low)
        if target and target not in out.columns:
            rename_map[col] = target
    if rename_map:
        out = out.rename(columns=rename_map)

    if "instrument_id" not in out.columns:
        out["instrument_id"] = [
            str(r.get("isin") or r.get("cik") or r.get("ticker") or f"ROW_{idx}")
            if not _is_missing(r.get("isin") or r.get("cik") or r.get("ticker"))
            else f"ROW_{idx}"
            for idx, r in out.iterrows()
        ]
    if "ticker" not in out.columns:
        out["ticker"] = out["instrument_id"]
    if "company_name" not in out.columns:
        out["company_name"] = ""
    if "security_type" not in out.columns:
        out["security_type"] = "stammaktie"
    else:
        out["security_type"] = out["security_type"].fillna("unbekannt").astype(str).str.strip().str.lower()

    # Abgeleitete Hilfs-Spalten NUR wenn Quellspalten eindeutig vorhanden (niemals schätzen!)
    if "equity_ratio" not in out.columns and "equity" in out.columns and "assets" in out.columns:
        eq = pd.to_numeric(out["equity"], errors="coerce")
        assets = pd.to_numeric(out["assets"], errors="coerce")
        out["equity_ratio"] = np.where((assets.notna()) & (assets > 0) & eq.notna(), eq / assets, np.nan)

    # Explizite Spalte für Sektor-Profil & Peer-Hierarchie
    out["_sector_profile"] = [detect_sector_profile(row, cfg) for _, row in out.iterrows()]
    out["_region_cadence"] = [derive_region_cadence(row, cfg.separate_eu_esef_peers) for _, row in out.iterrows()]

    # Industrie-Hierarchie für Peer-Fallback (industrie_l4 -> l2 -> sector_l1 -> global)
    def _l4(r: pd.Series) -> str:
        for c in ("industry_l4", "sic_4digit"):
            if c in r and not _is_missing(r[c]):
                return str(r[c]).strip()
        sic_i = _parse_sic_int(r.get("sic"))
        if sic_i is not None:
            return f"SIC{sic_i:04d}"
        if not _is_missing(r.get("sector_text")):
            return str(r["sector_text"]).strip()
        return ""

    def _l2(r: pd.Series) -> str:
        for c in ("industry_l2", "sic_2digit"):
            if c in r and not _is_missing(r[c]):
                return str(r[c]).strip()
        sic_i = _parse_sic_int(r.get("sic"))
        if sic_i is not None:
            return f"SIC{sic_i // 100:02d}"
        return ""

    def _l1(r: pd.Series) -> str:
        for c in ("sector_l1", "sector_broad_11", "broad_sector"):
            if c in r and not _is_missing(r[c]):
                return str(r[c]).strip()
        return ""

    out["_industry_l4"] = out.apply(_l4, axis=1)
    out["_industry_l2"] = out.apply(_l2, axis=1)
    out["_sector_l1"] = out.apply(_l1, axis=1)

    # Bekannte Qualitäts-Spalten aus anker_kennzahlen.csv in Grundcode übersetzen
    if "reason_code" not in out.columns:
        out["reason_code"] = ""
    if "shares_quality" in out.columns:
        sq = out["shares_quality"].fillna("").astype(str).str.strip().str.lower()
        rc = out["reason_code"].fillna("").astype(str).str.strip()
        rc = np.where((rc == "") & (sq == "invalid_zero"), "invalid_zero_shares", rc)
        rc = np.where((rc == "") & (sq == "mismatch"), "share_count_mismatch", rc)
        out["reason_code"] = rc

    if "revenue_basis" in out.columns:
        rb = out["revenue_basis"].fillna("").astype(str).str.strip().str.lower()
        rc = out["reason_code"].fillna("").astype(str).str.strip()
        rc = np.where((rc == "") & (rb == "ttm_unvollstaendig"), "ttm_incomplete", rc)
        out["reason_code"] = rc
        if "reporting_cadence" not in out.columns:
            out["reporting_cadence"] = np.where(rb == "jahr", "annual_only", "ttm")

    return out


def winsorize_array(values: np.ndarray, lower_q: float = 0.01, upper_q: float = 0.99) -> Tuple[np.ndarray, float, float]:
    """Winsorisiert ein 1D-Array an den gewünschten Quantilen (z. B. 1. / 99.)."""
    p_lo = float(np.quantile(values, lower_q))
    p_hi = float(np.quantile(values, upper_q))
    clipped = np.clip(values, p_lo, p_hi)
    return clipped, p_lo, p_hi


def percentile_midrank_1_100(value: float, reference: np.ndarray, direction: str) -> float:
    """
    Berechnet den Perzentil-Midrank auf Skala 1..100:
      higher_better: 1 + 99 * ((count_lt + 0.5 * count_eq) / n)
      lower_better:  1 + 99 * ((count_gt + 0.5 * count_eq) / n)
    Bei n == 1 liefert die Formel neutral 50.5.
    """
    n = len(reference)
    if n == 0:
        raise ValueError("Referenzverteilung darf nicht leer sein.")
    tol = 1e-12
    count_eq = float(np.sum(np.abs(reference - value) <= tol))
    if direction == "lower_better":
        count_better = float(np.sum(reference > value + tol))
    else:
        count_better = float(np.sum(reference < value - tol))
    score = 1.0 + 99.0 * ((count_better + 0.5 * count_eq) / n)
    return float(np.clip(score, 1.0, 100.0))


def score_target_band(payout: float, band: Sequence[float] = (0.20, 0.70)) -> float:
    """
    Payout-Disziplin (20–70 % = 100 Punkte):
    - < 20 %: moderater linearer Rückgang bis 50 bei 0 % (reinvestiert statt ausschüttet).
    - > 70 %: linearer Abbau von 100 (70 %) bis 1 (>= 120 %, nicht nachhaltig).
    """
    lo, hi = float(band[0]), float(band[1])
    if lo <= payout <= hi:
        return 100.0
    if payout < lo:
        if lo <= 0:
            return 50.0
        frac = max(0.0, payout / lo)
        return float(np.clip(50.0 + 50.0 * frac, 1.0, 100.0))
    # payout > hi
    upper_zero = hi + 0.50  # 120 % bei hi=70 %
    frac = max(0.0, (upper_zero - payout) / (upper_zero - hi))
    return float(np.clip(1.0 + 99.0 * frac, 1.0, 100.0))


# ---------------------------------------------------------------------------
# 4. Kennzahlen-Auswahl & Einzelwert-Prüfung (Grundcodes statt Null!)
# ---------------------------------------------------------------------------

def get_category_specs_for_profile(sector_profile: str, category: str, cfg: ScoringConfig) -> List[Dict[str, Any]]:
    """Liefert die anwendbaren Kennzahlen-Spezifikationen einer Kategorie für das Sektor-Profil."""
    if sector_profile in cfg.special_category_overrides and category in cfg.special_category_overrides[sector_profile]:
        return cfg.special_category_overrides[sector_profile][category]

    base = cfg.category_metrics.get(category, [])
    sec_excluded = cfg.sector_profiles.get(sector_profile, {}).get("excluded_metrics", set())
    result: List[Dict[str, Any]] = []
    for spec in base:
        key = cfg.canonical_metric_key(spec["key"])
        only_p = spec.get("only_profiles")
        if only_p and sector_profile not in only_p:
            continue
        excl_p = set(spec.get("exclude_profiles", []))
        if sector_profile in excl_p or key in sec_excluded:
            continue
        spec_copy = dict(spec)
        spec_copy["key"] = key
        result.append(spec_copy)
    return result


def evaluate_metric_value_and_reason(
    row: pd.Series,
    spec: Dict[str, Any],
    sector_profile: str,
    cfg: ScoringConfig,
) -> Tuple[Optional[float], Optional[float], str, bool]:
    """
    Prüft eine Einzelkennzahl und gibt (raw_value_uncapped, value_for_scoring, reason_code, skip_for_denominator) zurück.
    skip_for_denominator = True z. B. bei Null-Dividende (keine Bestrafung!).
    """
    source_key = spec.get("source_metric") or spec["key"]
    canon_key = cfg.canonical_metric_key(source_key)

    # Typ-/Sektor-Ausschluss bereits vorgelagert, doppelter Schutz:
    if canon_key in cfg.sector_profiles.get(sector_profile, {}).get("excluded_metrics", set()):
        return None, None, "not_applicable_sector", True

    # Null-Dividenden überspringen (nicht strafen!)
    if spec.get("skip_if_no_dividend"):
        has_div_col = row.get("has_dividend")
        div_yield = _to_float(row.get("dividend_yield"))
        payout = _to_float(row.get("payout_ratio"))
        if (not _is_missing(has_div_col) and not _to_bool(has_div_col)) or (
            div_yield is not None and div_yield == 0.0
        ) or (payout is not None and payout == 0.0):
            return None, None, "ok_skipped_no_dividend", True

    # ESEF MTF-Ausnahme
    row_rc = str(row.get("reason_code", "") or "").strip()
    if row_rc == "esef_mtf_exempt" and not spec.get("requires_price"):
        return None, None, "esef_mtf_exempt", False

    # Wert aus Zeile lesen (kanonischer Key oder explizite Spalten-Option)
    val = _to_float(row.get(canon_key))
    if val is None:
        # Optional nach Alias suchen
        for alias, canon in cfg.key_aliases.items():
            if canon == canon_key and alias in row.index:
                val = _to_float(row.get(alias))
                if val is not None:
                    break

    # Grundcode bei fehlendem Wert ableiten
    if val is None:
        if row_rc in DATA_INTEGRITY_BLOCKS and spec.get("requires_price"):
            return None, None, row_rc, False
        if row_rc == "ttm_incomplete" and not spec.get("requires_price"):
            return None, None, "ttm_incomplete", False
        if spec.get("requires_price"):
            if _to_float(row.get("close_unadj")) is None and _is_missing(row.get("price_date")):
                return None, None, "missing_price", False
            return None, None, "missing_input", False
        # Expliziter Grundcode je Kennzahl (z. B. rc_gross_margin="suspect_outlier") hat Vorrang
        specific_rc = row.get(f"rc_{canon_key}")
        if not _is_missing(specific_rc):
            return None, None, str(specific_rc).strip(), False
        if spec.get("skip_if_no_dividend"):
            # Wenn Dividenden-Spalte leer ist, prüfen ob has_dividend unbekannt → überspringen statt strafen
            return None, None, "ok_skipped_no_dividend", True

        if _to_float(row.get("net_income_ttm")) is not None and _to_float(row.get("net_income_ttm")) <= 0 and spec.get("require_positive_ni"):
            return None, None, "neg_denominator", False
        if _to_float(row.get("equity")) is not None and _to_float(row.get("equity")) <= 0 and spec.get("require_positive_equity"):
            return None, None, "neg_denominator", False
        return None, None, "missing_input", False

    # Logik- & Vorzeichen-Guards
    if spec.get("require_positive") and val <= 0:
        return None, None, "neg_denominator", False
    if spec.get("require_positive_equity"):
        eq = _to_float(row.get("equity"))
        eq_r = _to_float(row.get("equity_ratio"))
        if (eq is not None and eq <= 0) or (eq_r is not None and eq_r <= 0):
            return None, None, "neg_denominator", False
    if spec.get("require_positive_ni"):
        ni = _to_float(row.get("net_income_ttm"))
        if ni is not None and ni <= 0:
            return None, None, "neg_denominator", False
    if spec.get("require_positive_prior_flag") and _to_bool(row.get(spec["require_positive_prior_flag"])):
        return None, None, "neg_denominator", False
    if canon_key == "payout_ratio" and val < 0:
        return None, None, "neg_denominator", False
    if canon_key == "gross_margin":
        ebit_m = _to_float(row.get("ebit_margin"))
        if ebit_m is not None and ebit_m > val + 0.001:
            return None, None, "suspect_outlier", False

    raw_uncapped = val
    scored_val = val
    cap_at = spec.get("cap_at")
    if cap_at is not None:
        scored_val = min(val, float(cap_at))

    return raw_uncapped, scored_val, "ok", False


# ---------------------------------------------------------------------------
# 5. Peer-Gruppen-Fallback-Hierarchie
# ---------------------------------------------------------------------------

def resolve_peer_indices(
    target_idx: Any,
    eligible_df: pd.DataFrame,
    cfg: ScoringConfig,
) -> Tuple[pd.Index, str, str]:
    """
    Sucht die engste Peer-Gruppe >= cfg.min_peer_group_size innerhalb derselben
    (region_cadence, security_type, sector_profile)-Grenze.
    Rückgabe: (indices, peer_group_label, peer_scope)
    """
    row = eligible_df.loc[target_idx]
    reg = row["_region_cadence"]
    st = row["security_type"]
    sp = row["_sector_profile"]
    l4 = row["_industry_l4"]
    l2 = row["_industry_l2"]
    l1 = row["_sector_l1"]

    # Banken/Versicherungen/REITs bleiben innerhalb ihres eigenen Sektor-Profils!
    base_mask = (eligible_df["_region_cadence"] == reg) & (eligible_df["_sector_profile"] == sp)
    if sp == "standard":
        base_mask = base_mask & (eligible_df["security_type"].isin(cfg.included_types))
    else:
        base_mask = base_mask & (eligible_df["security_type"].isin(cfg.included_types | cfg.separate_types))

    levels = [
        ("industry_l4", l4, base_mask & (eligible_df["_industry_l4"] == l4)),
        ("industry_l2", l2, base_mask & (eligible_df["_industry_l2"] == l2)),
        ("sector_l1", l1, base_mask & (eligible_df["_sector_l1"] == l1)),
        ("broad", f"{sp}_global", base_mask),
    ]

    for scope_name, scope_val, mask in levels:
        if not scope_val:
            continue
        idxs = eligible_df.index[mask]
        if len(idxs) >= cfg.min_peer_group_size:
            return idxs, f"{reg}|{sp}|{scope_val}", scope_name

    # Fallback auf gesamte Basis-Gruppe (kleine Stichprobe / Anchor-Tests)
    fallback_idxs = eligible_df.index[base_mask]
    if cfg.allow_small_global_peer and len(fallback_idxs) > 0:
        return fallback_idxs, f"{reg}|{sp}|small_sample_n{len(fallback_idxs)}", "small_sample"

    return pd.Index([]), f"{reg}|{sp}|insufficient", "insufficient_peer_group"


# ---------------------------------------------------------------------------
# 6. Red-Flag-Abzüge, Vetos & Einstiegs-Setups
# ---------------------------------------------------------------------------

def evaluate_red_flags_and_vetoes(
    row: pd.Series,
    sector_profile: str,
    cfg: ScoringConfig,
    as_of_date: Optional[str] = None,
) -> Tuple[float, List[str], bool, List[str], Dict[str, Any]]:
    """Wertet deterministisch alle Red-Flag-Abzüge (Cap -25) und Vetos aus."""
    penalties: List[str] = []
    total_deduction = 0.0

    # --- Red-Flag-Abzüge ---
    nd_ebitda = _to_float(row.get("net_debt_ebitda"))
    if nd_ebitda is not None and nd_ebitda > 4.0 and sector_profile not in {"bank", "insurance", "reit_sic"}:
        total_deduction += 5.0
        penalties.append("rf_high_leverage (-5: Net Debt/EBITDA > 4,0x)")

    eq = _to_float(row.get("equity"))
    eq_r = _to_float(row.get("equity_ratio"))
    if (eq is not None and eq <= 0) or (eq_r is not None and eq_r <= 0):
        total_deduction += 5.0
        penalties.append("rf_neg_equity (-5: Negatives Eigenkapital)")

    sh_yoy = _to_float(row.get("share_count_yoy_pct"))
    if sh_yoy is not None and sh_yoy > 0.05:
        total_deduction += 5.0
        penalties.append("rf_heavy_dilution (-5: Verwässerung > 5 % YoY)")

    cc_2y = _to_float(row.get("cash_conversion_2y_avg"))
    if cc_2y is not None and cc_2y < 0.50 and sector_profile not in {"bank", "insurance"}:
        total_deduction += 5.0
        penalties.append("rf_low_cash_conv (-5: Cash Conversion 2J < 50 %)")

    if _to_bool(row.get("active_8k_item_402")) or _to_bool(row.get("event_flag_402")):
        total_deduction += 10.0
        penalties.append("rf_8k_402 (-10: Restatement-Warnung 8-K Item 4.02)")

    total_deduction = min(total_deduction, cfg.max_total_deduction)

    # --- Vetos ---
    veto_reasons: List[str] = []
    fi = filing_info(row, as_of_date)
    age_days, overdue_days = fi["age_days"], fi["overdue_days"]
    if fi["not_yet_available"]:
        veto_reasons.append("veto_filing_not_yet_available (available_date nach Stichtag)")
    elif age_days is not None:
        if fi["is_annual"]:
            # Fix 3: annual Veto nur age>400 UND overdue>30 (Karenz).
            # Legacy ohne expected_next_date: altes >400-Verhalten als Fallback.
            if age_days > 400 and (overdue_days is None or overdue_days > 30):
                veto_reasons.append("veto_stale_filing_20f_esef (age>400d und overdue>30d)")
        elif age_days > 180:
            veto_reasons.append("veto_stale_filing_us (age>180d ab available_date)")

    close_unadj = _to_float(row.get("close_unadj"))
    mcap_usd = _to_float(row.get("market_cap_usd"))
    if mcap_usd is None:
        mcap_usd = _to_float(row.get("market_cap"))
    if close_unadj is not None and mcap_usd is not None and close_unadj < 1.0 and mcap_usd < 100_000_000:
        veto_reasons.append("veto_penny_micro (Kurs < 1 & Marktkap. < 100 Mio.)")

    adv_20d = _to_float(row.get("adv_usd_20d"))
    if adv_20d is not None and adv_20d < 250_000:
        veto_reasons.append("veto_low_liquidity (ADV 20d < 250k USD)")

    listing_status = str(row.get("listing_status", "") or "").strip().lower()
    if listing_status == "delisted" or _to_bool(row.get("going_concern_flag")):
        veto_reasons.append("veto_delisting_gc (Delisting oder Going-Concern)")

    rc = str(row.get("reason_code", "") or "").strip()
    sq = str(row.get("shares_quality", "") or "").strip().lower()
    if rc in DATA_INTEGRITY_BLOCKS or sq in {"invalid_zero", "mismatch"}:
        detail = rc if rc in DATA_INTEGRITY_BLOCKS else sq
        veto_reasons.append(f"veto_data_integrity ({detail})")

    return total_deduction, penalties, len(veto_reasons) > 0, veto_reasons, fi


def evaluate_momentum_turn(row: pd.Series) -> bool:
    """Deterministische 'Momentum dreht'-Regel laut scoring_config_v1.yaml."""
    if _to_bool(row.get("momentum_turn_signal")):
        return True
    close = _to_float(row.get("close_unadj"))
    if close is None:
        close = _to_float(row.get("close_adj"))
    ema20 = _to_float(row.get("ema20"))
    if close is not None and ema20 is not None and close > ema20:
        return True
    if _to_bool(row.get("rsi14_cross_above_35")):
        return True
    ret20 = _to_float(row.get("return_20d"))
    if ret20 is not None and ret20 > 0:
        return True
    return False


def evaluate_entry_setups(
    row: pd.Series,
    cat_scores: Mapping[str, Optional[float]],
    final_score: Optional[float],
    dq_score: float,
    veto_triggered: bool,
    profile_name: str,
    cfg: ScoringConfig,
) -> List[str]:
    """Prüft die vier Kandidaten-Kombinationen (Kernkandidat, Qualitäts-Rücksetzer, Günstig m. Katalysator, Momentum-Qualität)."""
    if veto_triggered or dq_score < cfg.min_dq_for_setup or final_score is None:
        return []
    # Fix 1: Kandidaten brauchen immer Bewertung + Qualität (incomplete_core sonst).
    if cat_scores.get("bewertung") is None or cat_scores.get("qualitaet") is None:
        return []

    s_bew = cat_scores.get("bewertung")
    s_qua = cat_scores.get("qualitaet")
    s_wac = cat_scores.get("wachstum")
    s_sta = cat_scores.get("stabilitaet")
    s_mom = cat_scores.get("momentum")

    setups: List[str] = []

    # 1. Kernkandidat
    if final_score >= 75 and s_bew is not None and s_bew >= 70 and s_qua is not None and s_qua >= 60:
        setups.append("kernkandidat")

    # 2. Qualitäts-Rücksetzer (dist_52w_high_pct in %, z. B. -18.0 = 18 % unter 52W-Hoch)
    dist_52w = _to_float(row.get("dist_52w_high_pct"))
    if dist_52w is not None:
        # Tolerant falls als Dezimalbruch -0.18 statt -18.0 geliefert wurde
        dist_pct_pts = dist_52w * 100.0 if -1.0 <= dist_52w <= 0.0 and dist_52w != 0.0 else dist_52w
    else:
        dist_pct_pts = None

    if (
        s_qua is not None and s_qua >= 80
        and s_bew is not None and s_bew >= 60
        and dist_pct_pts is not None and dist_pct_pts <= -15.0
        and evaluate_momentum_turn(row)
    ):
        setups.append("qualitaets_ruecksetzer")

    # 3. Günstig mit Katalysator
    if (
        s_bew is not None and s_bew >= 85
        and s_sta is not None and s_sta >= 50
        and _to_bool(row.get("event_within_30d"))
    ):
        setups.append("guenstig_mit_katalysator")

    # 4. Momentum-Qualität (v2 inkl. Wachstum >= 70; in v1 explizit markierte Variante!)
    has_growth_in_profile = "wachstum" in cfg.profiles[profile_name]["weights"]
    if s_qua is not None and s_qua >= 70 and s_mom is not None and s_mom >= 70 and s_bew is not None and s_bew >= 40:
        if has_growth_in_profile:
            if s_wac is not None and s_wac >= 70:
                setups.append("momentum_qualitaet")
        else:
            setups.append("momentum_qualitaet_v1_ohne_wachstum")

    return setups


# ---------------------------------------------------------------------------
# 7. Kernfunktion: Scoring Engine
# ---------------------------------------------------------------------------

def score_universe(
    data: pd.DataFrame | str | Path,
    profile_name: str = "scoring_v1_sofort",
    config: Optional[ScoringConfig] = None,
    as_of_date: Optional[str] = None,
    is_synthetic_test: bool = False,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Berechnet Scores für alle Zeilen einer Kennzahlen-Tabelle.

    Args:
        data: pandas.DataFrame oder Pfad zu einer CSV-Datei.
        profile_name: z. B. "scoring_v1_sofort" (Startmodus, 4 Kat.) oder "ausgewogen_v2" (6 Kat.).
        config: ScoringConfig (Standard: load_scoring_config()).
        as_of_date: optionaler Stichtag (ISO-Datum) für Metadaten.
        is_synthetic_test: explizite Markierung für synthetische Testläufe.

    Returns:
        (scores_df, breakdown_df)
    """
    cfg = config or load_scoring_config()
    if profile_name not in cfg.profiles:
        raise ValueError(f"Unbekanntes Profil '{profile_name}'. Verfügbar: {list(cfg.profiles.keys())}")

    if isinstance(data, (str, Path)):
        raw_df = pd.read_csv(data)
        data_origin = "SYNTHETISCH_TEST" if is_synthetic_test else f"CSV:{Path(data).name}"
    else:
        raw_df = data.copy()
        data_origin = "SYNTHETISCH_TEST" if is_synthetic_test else "DATAFRAME_INPUT"

    df = normalize_input_dataframe(raw_df, cfg)
    profile = cfg.profiles[profile_name]
    profile_weights: Dict[str, float] = {k: float(v) for k, v in profile["weights"].items()}
    min_categories_req = int(profile.get("min_categories", 3 if len(profile_weights) <= 4 else 4))

    # Zulässige Zeilen für Peer-Gruppen bestimmen (ETFs/SPACs/Warrants/etc. strikt raus!)
    def _is_eligible(r: pd.Series) -> bool:
        st = r["security_type"]
        if st in cfg.included_types:
            return True
        if cfg.include_separate_reits and st == "reit":
            return True
        return False

    eligible_mask = df.apply(_is_eligible, axis=1)
    eligible_df = df.loc[eligible_mask]

    # Zwischenspeicher für Peer-Verteilungen: {(tuple(peer_indices), metric_key, direction): stats}
    dist_cache: Dict[Tuple[Tuple[Any, ...], str, str], Dict[str, Any]] = {}

    def _get_peer_dist(peer_idxs: pd.Index, spec: Dict[str, Any], sp: str) -> Dict[str, Any]:
        ck = (tuple(peer_idxs.tolist()), cfg.canonical_metric_key(spec["key"]), spec["direction"], sp)
        if ck in dist_cache:
            return dist_cache[ck]  # type: ignore[return-value]
        vals: List[float] = []
        for pidx in peer_idxs:
            _raw_v, scored_v, rc, skip = evaluate_metric_value_and_reason(eligible_df.loc[pidx], spec, sp, cfg)
            if not skip and rc == "ok" and scored_v is not None:
                vals.append(scored_v)
        if not vals:
            stats: Dict[str, Any] = {"raw": np.array([], dtype=float), "rank_ref": np.array([], dtype=float), "n": 0}
        else:
            arr = np.array(vals, dtype=float)
            wins, p01, p99 = winsorize_array(arr, cfg.winsorize_limits[0], cfg.winsorize_limits[1])
            rank_ref = wins if cfg.winsorize_before_rank else arr
            stats = {
                "raw": arr,
                "rank_ref": rank_ref,
                "n": len(arr),
                "p01": p01,
                "p99": p99,
                "p10": float(np.quantile(arr, 0.10)),
                "median": float(np.median(arr)),
                "p90": float(np.quantile(arr, 0.90)),
            }
        dist_cache[ck] = stats  # type: ignore[index]
        return stats

    score_rows: List[Dict[str, Any]] = []
    breakdown_rows: List[Dict[str, Any]] = []

    for idx, row in df.iterrows():
        st = row["security_type"]
        sp = row["_sector_profile"]
        reg_cad = row["_region_cadence"]

        # Basis-Ausgabezeile
        base_out: Dict[str, Any] = {
            "instrument_id": row["instrument_id"],
            "ticker": row["ticker"],
            "company_name": row["company_name"],
            "security_type": st,
            "sector_profile": sp,
            "region_cadence": reg_cad,
            "profile_name": profile_name,
            "scoring_version": cfg.scoring_version,
            "as_of_date": as_of_date or "",
            "data_origin": data_origin,
        }

        # Ausschluss-Typen (ETFs, SPACs, Warrants, Vorzüge, Anleihen, unbekannt)
        if st in cfg.excluded_types or (not _is_eligible(row)):
            rc = "not_implemented_mvp" if st in cfg.separate_types else "not_applicable_type"
            status = "separate_profile_required" if st in cfg.separate_types else "excluded_type"
            base_out.update({
                "peer_group_used": "",
                "peer_group_size": 0,
                "peer_scope": "",
                "raw_score": np.nan,
                "total_penalty": 0.0,
                "final_score": np.nan,
                "score_status": status,
                "score_reason_code": rc,
                "data_quality_score": np.nan,
                "dq_notes": cfg.reason_labels.get(rc, rc),
                "categories_available": 0,
                "categories_expected": len(profile_weights),
                "red_flags_triggered": "",
                "veto_triggered": False,
                "veto_reasons": "",
                "setups_matched": "",
                "missing_categories": ";".join(profile_weights),
                "categories_coverage": f"0 von {len(profile_weights)}",
                "incomplete_core": True,
                "total_reason_code": "total_insufficient_categories",
                "dq_base_score": np.nan, "dq_deductions_total": 0.0, "dq_deductions_raw": 0.0,
                "period_end": "", "available_date": "", "available_estimated": False,
                "expected_next_date": "", "filing_age_days": np.nan,
                "overdue_days": np.nan, "report_overdue": False,
            })
            for cat in profile_weights:
                base_out[f"score_{cat}"] = np.nan
                base_out[f"cov_{cat}"] = 0.0
                base_out[f"rc_{cat}"] = rc
                base_out[f"eff_weight_{cat}"] = 0.0
                base_out[f"nominal_weight_{cat}"] = profile_weights[cat]
                base_out[f"n_valid_{cat}"] = 0
                base_out[f"n_applicable_{cat}"] = 0
                base_out[f"n_required_{cat}"] = cfg.min_metrics_per_category_absolute
            score_rows.append(base_out)
            continue

        # Peer-Gruppe bestimmen
        peer_idxs, peer_label, peer_scope = resolve_peer_indices(idx, eligible_df, cfg)
        base_out["peer_group_used"] = peer_label
        base_out["peer_group_size"] = len(peer_idxs)
        base_out["peer_scope"] = peer_scope

        cat_scores: Dict[str, Optional[float]] = {}
        cat_coverages: Dict[str, float] = {}
        cat_reasons: Dict[str, str] = {}
        cat_underlying_reasons: Dict[str, str] = {}
        cat_valid_counts: Dict[str, int] = {}
        cat_applicable_counts: Dict[str, int] = {}
        cat_required_counts: Dict[str, int] = {}
        total_expected_metrics = 0
        total_valid_metrics = 0

        for cat, nom_weight in profile_weights.items():
            specs = get_category_specs_for_profile(sp, cat, cfg)
            valid_scores_in_cat: List[float] = []
            applicable_count = 0
            cat_rc_candidates: List[str] = []
            cat_breakdown_buffer: List[Dict[str, Any]] = []

            for spec in specs:
                mkey = cfg.canonical_metric_key(spec["key"])
                raw_val, scored_val, m_rc, skip = evaluate_metric_value_and_reason(row, spec, sp, cfg)
                if skip:
                    # Bewusst aus Nenner ausgeschlossen (z. B. Null-Dividende oder Sektor-Ausschluss)
                    cat_breakdown_buffer.append({
                        "instrument_id": row["instrument_id"],
                        "ticker": row["ticker"],
                        "category": cat,
                        "metric_key": mkey,
                        "raw_value": np.nan,
                        "capped_value": np.nan,
                        "is_capped": False,
                        "winsorized_value": np.nan,
                        "direction": spec["direction"],
                        "peer_group_used": peer_label,
                        "peer_n": 0,
                        "peer_winsor_p01": np.nan,
                        "peer_winsor_p99": np.nan,
                        "peer_p10": np.nan,
                        "peer_median": np.nan,
                        "peer_p90": np.nan,
                        "percentile_score_1_100": np.nan,
                        "included_in_category": False,
                        "is_median_pivot": False,
                        "nominal_weight_in_category_pct": 0.0,
                        "metric_reason_code": m_rc,
                        "proxy_flag": bool(spec.get("proxy_flag", False)),
                        "data_origin": data_origin,
                    })
                    continue

                # Optionale Kennzahlen (z. B. 5J-Perzentil bei junger Historie) nur zählen, wenn vorhanden
                is_opt = bool(spec.get("optional_coverage", False))
                if not is_opt:
                    applicable_count += 1
                    total_expected_metrics += 1

                if m_rc != "ok" or raw_val is None:
                    if not is_opt:
                        cat_rc_candidates.append(m_rc)
                    cat_breakdown_buffer.append({
                        "instrument_id": row["instrument_id"],
                        "ticker": row["ticker"],
                        "category": cat,
                        "metric_key": mkey,
                        "raw_value": np.nan if raw_val is None else raw_val,
                        "capped_value": np.nan if scored_val is None else scored_val,
                        "is_capped": bool(raw_val is not None and scored_val is not None and abs(raw_val - scored_val) > 1e-12),
                        "winsorized_value": np.nan,
                        "direction": spec["direction"],
                        "peer_group_used": peer_label,
                        "peer_n": 0,
                        "peer_winsor_p01": np.nan,
                        "peer_winsor_p99": np.nan,
                        "peer_p10": np.nan,
                        "peer_median": np.nan,
                        "peer_p90": np.nan,
                        "percentile_score_1_100": np.nan,
                        "included_in_category": False,
                        "is_median_pivot": False,
                        "nominal_weight_in_category_pct": 0.0,
                        "metric_reason_code": m_rc,
                        "proxy_flag": bool(spec.get("proxy_flag", False)),
                        "data_origin": data_origin,
                    })
                    continue

                # Scoring der Einzelkennzahl
                eff_val = scored_val if scored_val is not None else raw_val
                if spec["direction"] == "target_band":
                    m_score = score_target_band(eff_val, spec.get("target_band", [0.20, 0.70]))
                    wins_val = eff_val
                    p_n = len(peer_idxs)
                    p01 = p99 = p10 = pmed = p90 = np.nan
                else:
                    dist = _get_peer_dist(peer_idxs, spec, sp)
                    if dist["n"] == 0:
                        cat_rc_candidates.append("missing_input")
                        continue
                    wins_val = float(np.clip(eff_val, dist["p01"], dist["p99"]))
                    val_for_rank = wins_val if cfg.winsorize_before_rank else eff_val
                    m_score = percentile_midrank_1_100(val_for_rank, dist["rank_ref"], spec["direction"])
                    p_n = dist["n"]
                    p01, p99 = dist["p01"], dist["p99"]
                    p10, pmed, p90 = dist["p10"], dist["median"], dist["p90"]

                if is_opt:
                    applicable_count += 1
                    total_expected_metrics += 1
                total_valid_metrics += 1
                valid_scores_in_cat.append(m_score)
                cat_breakdown_buffer.append({
                    "instrument_id": row["instrument_id"],
                    "ticker": row["ticker"],
                    "category": cat,
                    "metric_key": mkey,
                    "raw_value": raw_val,
                    "capped_value": eff_val,
                    "is_capped": bool(abs(raw_val - eff_val) > 1e-12),
                    "winsorized_value": wins_val,
                    "direction": spec["direction"],
                    "peer_group_used": peer_label,
                    "peer_n": p_n,
                    "peer_winsor_p01": p01,
                    "peer_winsor_p99": p99,
                    "peer_p10": p10,
                    "peer_median": pmed,
                    "peer_p90": p90,
                    "percentile_score_1_100": round(m_score, 2),
                    "included_in_category": True,
                    "is_median_pivot": False,
                    "nominal_weight_in_category_pct": 0.0,
                    "metric_reason_code": "ok",
                    "proxy_flag": bool(spec.get("proxy_flag", False)),
                    "data_origin": data_origin,
                })

            cov = (len(valid_scores_in_cat) / applicable_count) if applicable_count > 0 else 0.0
            cat_coverages[cat] = cov
            # Fix 1: mind. max(3, ceil(50% definierte/applicable Kennzahlen))
            required_metrics = max(
                cfg.min_metrics_per_category_absolute,
                math.ceil(cfg.min_metric_coverage_per_category * applicable_count),
            )
            cat_valid_counts[cat] = len(valid_scores_in_cat)
            cat_applicable_counts[cat] = applicable_count
            cat_required_counts[cat] = required_metrics
            cat_underlying_reasons[cat] = cfg.resolve_reason(cat_rc_candidates) if cat_rc_candidates else "missing_input"

            if applicable_count == 0 or len(valid_scores_in_cat) < required_metrics:
                cat_scores[cat] = None
                cat_reasons[cat] = "category_insufficient_metrics"
                for b in cat_breakdown_buffer:
                    b["included_in_category"] = False
            elif valid_scores_in_cat:
                c_med = float(np.median(valid_scores_in_cat))
                cat_scores[cat] = round(c_med, 2)
                cat_reasons[cat] = "ok"
                # Nominalgewicht je gültiger Kennzahl + Median-Pivot markieren
                nom_m_w = 100.0 / len(valid_scores_in_cat)
                for b in cat_breakdown_buffer:
                    if b["included_in_category"]:
                        b["nominal_weight_in_category_pct"] = round(nom_m_w, 2)
                        b["is_median_pivot"] = abs(b["percentile_score_1_100"] - round(c_med, 2)) <= 0.51
            breakdown_rows.extend(cat_breakdown_buffer)

        # Red Flags & Vetos auswerten
        total_deduction, rf_list, veto_triggered, veto_reasons, fi = evaluate_red_flags_and_vetoes(row, sp, cfg, as_of_date=as_of_date)

        # Gesamtscore (Renormierung nur bei >= Mindestanzahl Kategorien)
        available_cats = [c for c, sc in cat_scores.items() if sc is not None]
        missing_cats = [c for c in profile_weights if cat_scores.get(c) is None]
        avail_w_sum = sum(profile_weights[c] for c in available_cats)
        # Fix 1: effektive Gewichte immer sichtbar (proportionale Umverteilung)
        eff_weights: Dict[str, float] = {
            c: (round(profile_weights[c] / avail_w_sum * 100.0, 2) if c in available_cats and avail_w_sum > 0 else 0.0)
            for c in profile_weights
        }
        incomplete_core = cat_scores.get("bewertung") is None or cat_scores.get("qualitaet") is None

        if len(available_cats) >= min_categories_req and avail_w_sum > 0 and peer_scope != "insufficient_peer_group":
            raw_score = round(sum(
                (profile_weights[c] / avail_w_sum) * float(cat_scores[c]) for c in available_cats  # type: ignore[arg-type]
            ), 2)
            final_score = round(max(cfg.min_score_floor, raw_score - total_deduction), 2)
            score_status = "vetoed" if veto_triggered else "scored"
            score_reason_code = "annual_only" if reg_cad == "EU_ESEF_ANNUAL" else "ok"
            total_reason_code = "ok"
        else:
            raw_score = np.nan
            final_score = np.nan
            score_status = "insufficient_categories"
            total_reason_code = "total_insufficient_categories"
            failed_rcs = [cat_underlying_reasons[c] for c in missing_cats]
            score_reason_code = (
                "insufficient_history_new_cik" if peer_scope == "insufficient_peer_group"
                else cfg.resolve_reason(failed_rcs)
            )

        # Datenqualitäts-Score (Fix 2: region-/taktungskalibriert, Cap 40, einzeln ausgewiesen)
        dq_base = (total_valid_metrics / total_expected_metrics * 100.0) if total_expected_metrics > 0 else 0.0
        deductions: List[Tuple[float, str]] = []
        cad = str(row.get("reporting_cadence", "") or "").lower()
        row_rc = str(row.get("reason_code", "") or "")
        # annual_only: EU-annual ist Normalfall (0), ADR -10, US-Stammaktie ohne Quartale -15
        if reg_cad == "EU_ESEF_ANNUAL":
            pass
        elif st == "adr" and cad == "annual_only":
            deductions.append((cfg.adr_annual_only_dq_penalty, "annual_only"))
        elif cad == "annual_only":
            deductions.append((cfg.us_annual_only_dq_penalty, "annual_only_us_expected_quarterly"))
        if fi["available_estimated"]:
            deductions.append((5.0, "available_date_estimated"))
        elif not fi["has_availability_info"]:
            deductions.append((10.0, "available_date_missing"))
        if _to_bool(row.get("fx_missing")) or row_rc == "missing_fx_rate":
            deductions.append((10.0, "fx_missing"))
        elif _to_bool(row.get("fx_unverified")) or (
            not _is_missing(row.get("reporting_currency"))
            and not _is_missing(row.get("trading_currency"))
            and str(row["reporting_currency"]).upper() != str(row["trading_currency"]).upper()
            and not _to_bool(row.get("fx_verified"))
        ):
            deductions.append((cfg.fx_mismatch_dq_penalty, "fx_unverified"))
        if _to_bool(row.get("ads_ratio_missing")) or row_rc == "ads_ratio_missing":
            deductions.append((15.0, "ads_ratio_missing"))
        elif row_rc == "eps_ads_basis_unverified" or _to_bool(row.get("eps_ads_basis_unverified")):
            deductions.append((10.0, "eps_ads_basis_unverified"))
        if peer_scope in {"broad", "small_sample"}:  # nur einmal, nicht doppelt
            deductions.append((5.0, f"peer_scope={peer_scope}"))
        anchor_share = _to_float(row.get("extension_anchor_share"))
        if anchor_share is None:
            anchor_share = _to_float(row.get("anchor_share"))
        if anchor_share is not None and anchor_share > 1.0 / 3.0:
            deductions.append((5.0, "extension_anchor_share_gt_1_3"))
        if _to_bool(row.get("consistency_violation")) or row_rc == "consistency_violation":
            deductions.append((10.0, "consistency_violation"))
        if fi["report_overdue"]:
            deductions.append((10.0, "report_overdue"))
        dq_deductions_raw = sum(a for a, _ in deductions)
        dq_deductions_total = min(dq_deductions_raw, cfg.dq_max_total_deduction)
        dq_penalties = [f"-{a:.0f}: {label}" for a, label in deductions]
        if dq_deductions_raw > cfg.dq_max_total_deduction:
            dq_penalties.append(f"cap_{cfg.dq_max_total_deduction:.0f}: Abzüge gedeckelt (roh {dq_deductions_raw:.0f})")
        dq_score = round(float(np.clip(dq_base - dq_deductions_total, 0.0, 100.0)), 1)

        # Einstiegs-Setups
        setups = evaluate_entry_setups(
            row=row,
            cat_scores=cat_scores,
            final_score=None if np.isnan(final_score) else final_score,
            dq_score=dq_score,
            veto_triggered=veto_triggered,
            profile_name=profile_name,
            cfg=cfg,
        )

        # Zusammenbau Score-Zeile
        base_out.update({
            "raw_score": raw_score,
            "total_penalty": round(total_deduction, 2),
            "final_score": final_score,
            "score_status": score_status,
            "score_reason_code": score_reason_code,
            "data_quality_score": dq_score,
            "dq_notes": "; ".join(dq_penalties) if dq_penalties else "OK",
            "categories_available": len(available_cats),
            "categories_expected": len(profile_weights),
            "red_flags_triggered": "; ".join(rf_list),
            "veto_triggered": veto_triggered,
            "veto_reasons": "; ".join(veto_reasons),
            "setups_matched": "; ".join(setups),
            "missing_categories": ";".join(missing_cats),
            "categories_coverage": f"{len(available_cats)} von {len(profile_weights)}",
            "incomplete_core": incomplete_core,
            "total_reason_code": total_reason_code,
            "dq_base_score": round(dq_base, 1),
            "dq_deductions_total": round(dq_deductions_total, 1),
            "dq_deductions_raw": round(dq_deductions_raw, 1),
            "period_end": fi["period_end"].isoformat() if fi["period_end"] else "",
            "available_date": fi["available_date"].isoformat() if fi["available_date"] else "",
            "available_estimated": bool(fi["available_estimated"]),
            "expected_next_date": fi["expected_next_date"].isoformat() if fi["expected_next_date"] else "",
            "filing_age_days": fi["age_days"] if fi["age_days"] is not None else np.nan,
            "overdue_days": fi["overdue_days"] if fi["overdue_days"] is not None else np.nan,
            "report_overdue": bool(fi["report_overdue"]),
        })
        for cat in profile_weights:
            base_out[f"score_{cat}"] = cat_scores[cat] if cat_scores[cat] is not None else np.nan
            base_out[f"cov_{cat}"] = round(cat_coverages[cat], 3)
            base_out[f"rc_{cat}"] = cat_reasons[cat]
            base_out[f"eff_weight_{cat}"] = eff_weights[cat]
            base_out[f"nominal_weight_{cat}"] = profile_weights[cat]
            base_out[f"n_valid_{cat}"] = cat_valid_counts[cat]
            base_out[f"n_applicable_{cat}"] = cat_applicable_counts[cat]
            base_out[f"n_required_{cat}"] = cat_required_counts[cat]

        score_rows.append(base_out)

    scores_df = pd.DataFrame(score_rows)
    breakdown_df = pd.DataFrame(breakdown_rows)
    return scores_df, breakdown_df


# ---------------------------------------------------------------------------
# 8. Deterministisches AI-Erklärungs-Payload (AI kommentiert, Code rechnet!)
# ---------------------------------------------------------------------------

def build_ai_payload(
    instrument_id: str,
    scores_df: pd.DataFrame,
    breakdown_df: pd.DataFrame,
) -> Dict[str, Any]:
    """Erzeugt ein streng deterministisches JSON-Payload für eine spätere AI-Erklärungsschicht."""
    matches = scores_df.loc[scores_df["instrument_id"] == instrument_id]
    if matches.empty:
        raise KeyError(f"Instrument '{instrument_id}' nicht in scores_df gefunden.")
    s = matches.iloc[0].to_dict()
    b = breakdown_df.loc[breakdown_df["instrument_id"] == instrument_id]

    valid_b = b.loc[b["included_in_category"] == True].sort_values("percentile_score_1_100", ascending=False)
    missing_b = b.loc[(b["included_in_category"] == False) & (~b["metric_reason_code"].isin(["ok", "ok_skipped_no_dividend"]))]

    def _clean(v: Any) -> Any:
        if isinstance(v, (np.floating, float)):
            return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.bool_,)):
            return bool(v)
        return v

    payload: Dict[str, Any] = {
        "contract": {
            "ai_role": "explain_only_no_score_changes_no_invented_numbers",
            "scoring_version": s.get("scoring_version"),
            "profile_name": s.get("profile_name"),
            "data_origin": s.get("data_origin"),
        },
        "instrument": {
            "instrument_id": s.get("instrument_id"),
            "ticker": s.get("ticker"),
            "company_name": s.get("company_name"),
            "security_type": s.get("security_type"),
            "sector_profile": s.get("sector_profile"),
            "region_cadence": s.get("region_cadence"),
        },
        "result": {
            "score_status": s.get("score_status"),
            "score_reason_code": s.get("score_reason_code"),
            "raw_score": _clean(s.get("raw_score")),
            "total_penalty": _clean(s.get("total_penalty")),
            "final_score": _clean(s.get("final_score")),
            "data_quality_score": _clean(s.get("data_quality_score")),
            "peer_group_used": s.get("peer_group_used"),
            "peer_scope": s.get("peer_scope"),
            "setups_matched": [x for x in str(s.get("setups_matched", "")).split("; ") if x],
            "categories_coverage": s.get("categories_coverage"),
            "missing_categories": [x for x in str(s.get("missing_categories", "")).split(";") if x],
            "incomplete_core": bool(s.get("incomplete_core", False)),
            "dq_notes": s.get("dq_notes"),
            "available_date": s.get("available_date"),
            "available_estimated": bool(s.get("available_estimated", False)),
            "filing_age_days": _clean(s.get("filing_age_days")),
            "overdue_days": _clean(s.get("overdue_days")),
            "red_flags_triggered": [x for x in str(s.get("red_flags_triggered", "")).split("; ") if x],
            "veto_triggered": bool(s.get("veto_triggered", False)),
            "veto_reasons": [x for x in str(s.get("veto_reasons", "")).split("; ") if x],
        },
        "top_strengths": [
            {
                "category": r["category"],
                "metric_key": r["metric_key"],
                "raw_value": _clean(r["raw_value"]),
                "peer_median": _clean(r["peer_median"]),
                "percentile_score": _clean(r["percentile_score_1_100"]),
            }
            for _, r in valid_b.head(5).iterrows()
        ],
        "top_weaknesses": [
            {
                "category": r["category"],
                "metric_key": r["metric_key"],
                "raw_value": _clean(r["raw_value"]),
                "peer_median": _clean(r["peer_median"]),
                "percentile_score": _clean(r["percentile_score_1_100"]),
            }
            for _, r in valid_b.tail(5).sort_values("percentile_score_1_100", ascending=True).iterrows()
        ],
        "missing_or_flagged_metrics": [
            {
                "category": r["category"],
                "metric_key": r["metric_key"],
                "reason_code": r["metric_reason_code"],
            }
            for _, r in missing_b.iterrows()
        ],
    }
    return payload


# ---------------------------------------------------------------------------
# 9. Synthetische Selbsttests (EXPLIZIT SYNTHETISCH_TEST – keine echten Kurse!)
# ---------------------------------------------------------------------------

def _make_synthetic_universe() -> pd.DataFrame:
    """Erzeugt einen deterministischen synthetischen Testdatensatz (KEINE echten Kurse/Unternehmen)."""
    rng = np.random.default_rng(42)
    rows: List[Dict[str, Any]] = []

    # 35 synthetische US-Tech-Stammaktien (Peer-Gruppe >= 30)
    for i in range(35):
        rows.append({
            "instrument_id": f"SYN_TECH_{i:02d}",
            "ticker": f"ST{i:02d}",
            "company_name": f"SYNTHETISCH Tech AG {i:02d}",
            "security_type": "stammaktie",
            "sic": 7372,
            "sector_l1": "Technology",
            "region_group": "US",
            "reporting_currency": "USD",
            "trading_currency": "USD",
            "filing_form": "10-Q",
            "days_since_last_filing": 45,
            "close_unadj": 50.0 + i,
            "market_cap_usd": 5_000_000_000.0,
            "adv_usd_20d": 15_000_000.0,
            "listing_status": "active",
            "ev_ebitda": 8.0 + i * 0.6,
            "ev_revenue": 2.0 + i * 0.2,
            "pe_ttm": 12.0 + i * 0.8,
            "fcf_yield": 0.08 - i * 0.0015,
            "roic": 0.30 - i * 0.006,
            "roe": 0.32 - i * 0.006,
            "gross_margin": 0.78 - i * 0.008,
            "ebit_margin": 0.36 - i * 0.006,
            "fcf_margin": 0.30 - i * 0.005,
            "cash_conversion": 1.30 - i * 0.015,
            "cash_conversion_2y_avg": 1.25 - i * 0.015,
            "accruals": -0.05 + i * 0.002,
            "revenue_yoy_pct": 0.25 - i * 0.006,
            "revenue_cagr_3y": 0.22 - i * 0.005,
            "eps_diluted_yoy": 0.28 - i * 0.007,
            "eps_cagr_3y": 0.24 - i * 0.006,
            "fcf_yoy": 0.26 - i * 0.006,
            "net_debt_ebitda": -1.0 + i * 0.12,
            "interest_coverage": 40.0 - i * 0.9,
            "current_ratio": 2.8 - i * 0.04,
            "equity_ratio": 0.65 - i * 0.01,
            "equity": 1_000_000_000.0,
            "earnings_stability_cv": 0.08 + i * 0.01,
            "positive_quarters_ratio": 1.0 - (0.08 if i > 28 else 0.0),
            "ret_12m_excl_1m": 0.40 - i * 0.015,
            "ret_6m_excl_1m": 0.22 - i * 0.01,
            "ret_3m": 0.10 - i * 0.006,
            "dist_sma200_pct": 0.15 - i * 0.008,
            "dist_52w_high_pct": -2.0 - i * 0.8,
            "rel_strength_sector_6m": 0.10 - i * 0.005,
            "share_count_yoy_pct": -0.03 + i * 0.0015,
            "buyback_balance_to_fcf": 0.50 - i * 0.015,
            "has_dividend": (i % 2 == 0),
            "dividend_growth_3y": 0.08 if i % 2 == 0 else np.nan,
            "payout_ratio": 0.35 if i % 2 == 0 else 0.0,
            "net_income_ttm": 500_000_000.0,
            "event_within_30d": False,
            "momentum_turn_signal": False,
        })

    # Gezielte Härtetest-Sonderfälle (SYNTHETISCH_TEST):
    # A) Top-Qualitäts-Rücksetzer + Ausreißer für Winsorisierungs-Test
    rows[0].update({
        "instrument_id": "SYN_PULLBACK",
        "ticker": "SPB",
        "dist_52w_high_pct": -22.0,
        "return_20d": 0.03,  # Momentum dreht!
        "ev_ebitda": 0.5,  # extremer Ausreißer (unten)
    })
    # B) Günstig mit Katalysator
    rows[1].update({
        "instrument_id": "SYN_CATALYST",
        "ticker": "SCAT",
        "event_within_30d": True,
    })
    # C) Red-Flag-Kandidat + 8-K 4.02 + stark verwässert + neg. EK
    rows[33].update({
        "instrument_id": "SYN_REDFLAG",
        "ticker": "SRF",
        "net_debt_ebitda": 5.2,
        "equity": -100_000_000.0,
        "equity_ratio": -0.05,
        "share_count_yoy_pct": 0.09,
        "cash_conversion_2y_avg": 0.35,
        "active_8k_item_402": True,
        "roe": 9.9,  # muss wegen neg. EK -> neg_denominator werden!
    })
    # D) Veto: Veraltetes US-Filing (>180 Tage)
    rows[34].update({
        "instrument_id": "SYN_VETO_US",
        "ticker": "SVUS",
        "filing_form": "10-Q",
        "days_since_last_filing": 210,
    })
    # E) 20-F-ADR mit 250 Tagen (DARF NICHT vetoiert werden! Frist 400 Tage)
    adr_row = dict(rows[2])
    adr_row.update({
        "instrument_id": "SYN_ADR_20F",
        "ticker": "SADR",
        "security_type": "adr",
        "filing_form": "20-F",
        "reporting_cadence": "annual_only",
        "days_since_last_filing": 250,
    })
    rows.append(adr_row)

    # F) Bank-Spezialprofil (SIC 6021) – darf kein EV/EBITDA nutzen
    for j in range(3):
        rows.append({
            "instrument_id": f"SYN_BANK_{j}",
            "ticker": f"SBK{j}",
            "company_name": f"SYNTHETISCH Bank {j}",
            "security_type": "stammaktie",
            "sic": 6021,
            "sector_l1": "Financials",
            "region_group": "US",
            "filing_form": "10-Q",
            "days_since_last_filing": 30,
            "close_unadj": 120.0,
            "market_cap_usd": 50_000_000_000.0,
            "adv_usd_20d": 100_000_000.0,
            "ev_ebitda": 99.0,  # muss ignoriert werden!
            "p_tbv": 1.2 + j * 0.4,
            "pb_ratio": 1.0 + j * 0.3,
            "pe_ttm": 10.0 + j * 2.0,
            "rotce": 0.18 - j * 0.03,
            "roe": 0.14 - j * 0.02,
            "roa": 0.012 - j * 0.002,
            "nim": 0.032 - j * 0.003,
            "efficiency_ratio": 0.52 + j * 0.06,
            "equity_ratio": 0.09 - j * 0.01,
            "equity": 10_000_000_000.0,
            "loan_to_deposit_ratio": 0.72 + j * 0.10,
            "credit_cost_ratio": 0.004 + j * 0.002,
            "allowance_coverage_ratio": 0.018 - j * 0.002,
            "net_income_ttm": 5_000_000_000.0,
        })

    # G) ETF & SPAC (müssen ausgeschlossen sein)
    rows.append({
        "instrument_id": "SYN_ETF",
        "ticker": "SETF",
        "company_name": "SYNTHETISCH World ETF",
        "security_type": "etf",
    })
    rows.append({
        "instrument_id": "SYN_SPAC",
        "ticker": "SSPC",
        "company_name": "SYNTHETISCH Acquisition Corp",
        "security_type": "spac",
    })
    rows.append({
        "instrument_id": "SYN_REIT",
        "ticker": "SRT",
        "company_name": "SYNTHETISCH Realty Trust",
        "security_type": "reit",
        "sic": 6798,
    })

    # H) EU/ESEF-Jahreswert (strikt getrennte Peer-Gruppe!) + MTF-Ausnahme
    rows.append({
        "instrument_id": "SYN_EU_ESEF",
        "ticker": "SEU",
        "company_name": "SYNTHETISCH Europe SA",
        "security_type": "stammaktie",
        "sic": 7372,
        "region_group": "EU",
        "data_source": "esef_filings_xbrl_org",
        "reporting_cadence": "annual_only",
        "filing_form": "ESEF_ANNUAL",
        "days_since_last_filing": 120,
        "ev_ebitda": 11.0, "ev_revenue": 2.5, "pe_ttm": 15.0, "fcf_yield": 0.06,
        "roic": 0.18, "roe": 0.20, "gross_margin": 0.60, "ebit_margin": 0.22,
        "fcf_margin": 0.18, "cash_conversion": 1.1, "accruals": -0.02,
        "net_debt_ebitda": 0.8, "interest_coverage": 15.0, "current_ratio": 1.8,
        "equity_ratio": 0.50, "equity": 500_000_000.0, "net_income_ttm": 100_000_000.0,
    })
    rows.append({
        "instrument_id": "SYN_EU_MTF",
        "ticker": "SMTF",
        "company_name": "SYNTHETISCH Growth MTF",
        "security_type": "stammaktie",
        "sic": 7372,
        "region_group": "EU",
        "data_source": "esef_filings_xbrl_org",
        "reporting_cadence": "annual_only",
        "reason_code": "esef_mtf_exempt",
    })

    # I) Datenintegritäts-Veto (SHOP-Analogie: shares=0) & fehlender Kurs
    no_price = dict(rows[4])
    no_price.update({
        "instrument_id": "SYN_NO_PRICE",
        "ticker": "SNP",
        "close_unadj": np.nan,
        "ev_ebitda": np.nan, "ev_revenue": np.nan, "pe_ttm": np.nan, "fcf_yield": np.nan,
        "ret_12m_excl_1m": np.nan, "ret_6m_excl_1m": np.nan, "ret_3m": np.nan,
        "dist_sma200_pct": np.nan, "dist_52w_high_pct": np.nan, "rel_strength_sector_6m": np.nan,
    })
    rows.append(no_price)

    zero_sh = dict(rows[5])
    zero_sh.update({
        "instrument_id": "SYN_ZERO_SH",
        "ticker": "SZSH",
        "reason_code": "invalid_zero_shares",
        "shares_quality": "invalid_zero",
    })
    rows.append(zero_sh)

    # J) Verlust-Unternehmen mit fehlender Bruttomarge (kein Imputieren!)
    loss_co = dict(rows[6])
    loss_co.update({
        "instrument_id": "SYN_LOSS",
        "ticker": "SLOS",
        "net_income_ttm": -50_000_000.0,
        "pe_ttm": -12.0,
        "cash_conversion": np.nan,
        "gross_margin": np.nan,
    })
    rows.append(loss_co)

    _ = rng  # deterministisch
    return pd.DataFrame(rows)


def run_synthetic_tests(
    metrics_yaml_path: Optional[str | Path] = None,
    scoring_yaml_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Führt alle Selbsttests auf EXPLIZIT SYNTHETISCHEN Testdaten aus."""
    cfg = load_scoring_config(metrics_yaml_path, scoring_yaml_path, winsorize_before_rank=False)
    syn = _make_synthetic_universe()

    # Test 1: Profil-Summen == 100
    for pname, pmeta in cfg.profiles.items():
        wsum = sum(pmeta["weights"].values())
        assert abs(wsum - 100.0) < 1e-6, f"Profil {pname} summiert sich nicht auf 100: {wsum}"

    # Test 2: v1 Startmodus (4 Kategorien)
    s_v1, b_v1 = score_universe(syn, profile_name="scoring_v1_sofort", config=cfg, is_synthetic_test=True, as_of_date="2026-12-26")
    by_id = s_v1.set_index("instrument_id")

    assert by_id.loc["SYN_ETF", "score_status"] == "excluded_type"
    assert by_id.loc["SYN_ETF", "score_reason_code"] == "not_applicable_type"
    assert math.isnan(by_id.loc["SYN_ETF", "final_score"])
    assert by_id.loc["SYN_SPAC", "score_status"] == "excluded_type"
    assert by_id.loc["SYN_REIT", "score_status"] == "separate_profile_required"

    # Peer-Trennung US vs. EU/ESEF + MTF-Ausnahme
    assert str(by_id.loc["SYN_PULLBACK", "peer_group_used"]).startswith("US_TTM|standard|")
    assert by_id.loc["SYN_PULLBACK", "peer_scope"] == "industry_l4"
    assert str(by_id.loc["SYN_EU_ESEF", "peer_group_used"]).startswith("EU_ESEF_ANNUAL|standard|")
    assert by_id.loc["SYN_EU_MTF", "score_status"] == "insufficient_categories"
    assert by_id.loc["SYN_EU_MTF", "score_reason_code"] == "esef_mtf_exempt"

    # Red-Flags Cap (-25) + neg. EK Guard auf ROE
    rf_row = by_id.loc["SYN_REDFLAG"]
    assert rf_row["total_penalty"] == 25.0, f"Erwartet Cap 25, erhalten {rf_row['total_penalty']}"
    assert abs((rf_row["raw_score"] - rf_row["final_score"]) - 25.0) < 1e-6 or rf_row["final_score"] == 1.0
    rf_roe = b_v1.loc[(b_v1["instrument_id"] == "SYN_REDFLAG") & (b_v1["metric_key"] == "roe"), "metric_reason_code"].iloc[0]
    assert rf_roe == "neg_denominator", f"Erwartet neg_denominator für ROE bei neg. EK, erhalten {rf_roe}"

    # Veto-Logik: US >180d vs. 20-F 250d (<400d)
    assert bool(by_id.loc["SYN_VETO_US", "veto_triggered"]) is True
    assert "veto_stale_filing_us" in str(by_id.loc["SYN_VETO_US", "veto_reasons"])
    assert bool(by_id.loc["SYN_ADR_20F", "veto_triggered"]) is False
    assert "annual_only" in str(by_id.loc["SYN_ADR_20F", "dq_notes"])

    # Datenintegritäts-Veto
    assert bool(by_id.loc["SYN_ZERO_SH", "veto_triggered"]) is True
    assert "invalid_zero_shares" in str(by_id.loc["SYN_ZERO_SH", "veto_reasons"])

    # Fehlende Kurse -> keine Fake-Werte, insufficient_categories mit missing_price
    assert by_id.loc["SYN_NO_PRICE", "score_status"] == "insufficient_categories"
    assert by_id.loc["SYN_NO_PRICE", "score_reason_code"] == "missing_price"

    # Bank nutzt Spezialset (kein EV/EBITDA)
    bk_metrics = set(b_v1.loc[(b_v1["instrument_id"] == "SYN_BANK_0") & (b_v1["included_in_category"]), "metric_key"])
    assert "ev_ebitda" not in bk_metrics
    assert {"p_tbv", "rotce", "nim", "efficiency_ratio"}.issubset(bk_metrics)

    # Setups in v1
    assert "qualitaets_ruecksetzer" in str(by_id.loc["SYN_PULLBACK", "setups_matched"])
    assert "kernkandidat" in str(by_id.loc["SYN_PULLBACK", "setups_matched"])
    assert "guenstig_mit_katalysator" in str(by_id.loc["SYN_CATALYST", "setups_matched"])
    assert "momentum_qualitaet_v1_ohne_wachstum" in str(by_id.loc["SYN_CATALYST", "setups_matched"])

    # Negativer KGV -> neg_denominator (niemals billig gerankt!)
    loss_pe = b_v1.loc[(b_v1["instrument_id"] == "SYN_LOSS") & (b_v1["metric_key"] == "pe_ttm"), "metric_reason_code"].iloc[0]
    assert loss_pe == "neg_denominator"

    # Test 3: Vollmodell v2 (6 Kategorien, inkl. momentum_qualitaet mit Wachstum)
    s_v2, b_v2 = score_universe(syn, profile_name="ausgewogen_v2", config=cfg, is_synthetic_test=True, as_of_date="2026-12-26")
    by_id_v2 = s_v2.set_index("instrument_id")
    assert by_id_v2.loc["SYN_PULLBACK", "categories_expected"] == 6
    assert by_id_v2.loc["SYN_PULLBACK", "categories_available"] == 6
    assert "momentum_qualitaet" in str(by_id_v2.loc["SYN_CATALYST", "setups_matched"])
    assert "momentum_qualitaet_v1_ohne_wachstum" not in str(by_id_v2.loc["SYN_CATALYST", "setups_matched"])

    # Test 4: Winsorisierung vor Ranking (Option aktiv) + Payout-Target-Band
    cfg_w = load_scoring_config(metrics_yaml_path, scoring_yaml_path, winsorize_before_rank=True)
    _, b_w = score_universe(syn, profile_name="ausgewogen_v2", config=cfg_w, is_synthetic_test=True)
    spb_ev = b_w.loc[(b_w["instrument_id"] == "SYN_PULLBACK") & (b_w["metric_key"] == "ev_ebitda")].iloc[0]
    assert spb_ev["winsorized_value"] > spb_ev["raw_value"], "Ausreißer unten muss winsorisiert sein"
    assert score_target_band(0.45) == 100.0
    assert score_target_band(1.25) == 1.0

    # Test 5: Alle weiteren Profile ausführbar
    for pname in ("value_qualitaet", "wachstum_compounder", "turnaround_ruecksetzer"):
        sp_df, _ = score_universe(syn, profile_name=pname, config=cfg, is_synthetic_test=True)
        assert not sp_df.empty

    # Test 6: AI-Payload deterministisch & unveränderte Scores
    payload = build_ai_payload("SYN_PULLBACK", s_v2, b_v2)
    assert payload["contract"]["data_origin"] == "SYNTHETISCH_TEST"
    assert payload["result"]["final_score"] == round(float(by_id_v2.loc["SYN_PULLBACK", "final_score"]), 4)
    assert len(payload["top_strengths"]) == 5
    json_str = json.dumps(payload, allow_nan=False, ensure_ascii=False)
    assert '"SYNTHETISCH_TEST"' in json_str

    # Test 7: Alle Datenursprünge strikt als SYNTHETISCH_TEST markiert
    assert (s_v1["data_origin"] == "SYNTHETISCH_TEST").all()
    assert (b_v1["data_origin"] == "SYNTHETISCH_TEST").all()

    # Test 8: Fix 1 Mindestkategorien / effektive Gewichte / incomplete_core
    syn8 = syn.copy()
    def _set_nan(df, iid, cols):
        m = df["instrument_id"] == iid
        for c in cols:
            df.loc[m, c] = np.nan
    _set_nan(syn8, "SYN_TECH_10", ["ev_revenue", "fcf_yield"])  # Bewertung 2/4
    _set_nan(syn8, "SYN_TECH_11", ["ev_revenue"])  # Bewertung 3/4
    _set_nan(syn8, "SYN_TECH_12", [  # nur Bewertung+Qualität übrig
        "revenue_yoy_pct", "revenue_cagr_3y", "eps_diluted_yoy", "eps_cagr_3y", "fcf_yoy",
        "net_debt_ebitda", "interest_coverage", "current_ratio", "equity_ratio",
        "earnings_stability_cv", "positive_quarters_ratio",
        "ret_12m_excl_1m", "ret_6m_excl_1m", "ret_3m", "dist_sma200_pct",
        "dist_52w_high_pct", "rel_strength_sector_6m",
        "share_count_yoy_pct", "buyback_balance_to_fcf", "dividend_growth_3y", "payout_ratio",
    ])
    _set_nan(syn8, "SYN_TECH_13", [  # Wachstum+Kapitalallokation fehlen -> 4/6
        "revenue_yoy_pct", "revenue_cagr_3y", "eps_diluted_yoy", "eps_cagr_3y", "fcf_yoy",
        "share_count_yoy_pct", "buyback_balance_to_fcf", "dividend_growth_3y", "payout_ratio",
    ])
    _set_nan(syn8, "SYN_TECH_14", [  # Qualität fehlt komplett
        "roic", "roe", "gross_margin", "ebit_margin", "fcf_margin", "cash_conversion", "accruals",
    ])
    syn8.loc[syn8["instrument_id"] == "SYN_TECH_14", ["event_within_30d", "momentum_turn_signal"]] = True
    s8, _ = score_universe(syn8, profile_name="ausgewogen_v2", config=cfg, is_synthetic_test=True, as_of_date="2026-12-26")
    by8 = s8.set_index("instrument_id")
    assert math.isnan(by8.loc["SYN_TECH_10", "score_bewertung"])
    assert by8.loc["SYN_TECH_10", "rc_bewertung"] == "category_insufficient_metrics"
    assert by8.loc["SYN_TECH_10", "n_valid_bewertung"] == 2
    assert by8.loc["SYN_TECH_10", "n_required_bewertung"] == 3
    assert not math.isnan(by8.loc["SYN_TECH_11", "score_bewertung"])  # 3/4 bewertbar
    assert by8.loc["SYN_TECH_12", "categories_available"] == 2
    assert math.isnan(by8.loc["SYN_TECH_12", "final_score"])
    assert by8.loc["SYN_TECH_12", "total_reason_code"] == "total_insufficient_categories"
    r13 = by8.loc["SYN_TECH_13"]
    assert r13["categories_coverage"] == "4 von 6"
    assert "wachstum" in str(r13["missing_categories"]) and "kapitalallokation" in str(r13["missing_categories"])
    assert abs(r13["eff_weight_bewertung"] - 33.33) < 0.01
    assert abs(r13["eff_weight_stabilitaet"] - 20.0) < 0.01
    eff_sum = sum(r13[f"eff_weight_{c}"] for c in ("bewertung", "qualitaet", "wachstum", "stabilitaet", "momentum", "kapitalallokation"))
    assert abs(eff_sum - 100.0) < 0.05
    repro = sum(r13[f"eff_weight_{c}"] / 100.0 * r13[f"score_{c}"]
                for c in ("bewertung", "qualitaet", "stabilitaet", "momentum"))
    assert abs(repro - r13["raw_score"]) < 0.05
    assert bool(by8.loc["SYN_TECH_14", "incomplete_core"]) is True
    assert str(by8.loc["SYN_TECH_14", "setups_matched"]) == ""  # kein Kandidat ohne Qualität

    # Test 9: Fix 2 Datenqualität kalibriert (EU annual 0, Cap 40, einzeln)
    assert "annual_only" not in str(by_id.loc["SYN_EU_ESEF", "dq_notes"])
    syn9 = syn.copy()
    for _c in ("fx_missing", "eps_ads_basis_unverified", "consistency_violation"):
        syn9[_c] = False
    syn9["period_end"] = ""
    syn9["extension_anchor_share"] = np.nan
    m9 = syn9["instrument_id"] == "SYN_TECH_15"
    syn9.loc[m9, "reporting_cadence"] = "annual_only"  # US-Stammaktie: -15
    syn9.loc[m9, "period_end"] = "2025-12-31"  # available geschätzt: -5
    syn9.loc[m9, "fx_missing"] = True  # -10
    syn9.loc[m9, "eps_ads_basis_unverified"] = True  # -10
    syn9.loc[m9, "consistency_violation"] = True  # -10
    syn9.loc[m9, "extension_anchor_share"] = 0.5  # -5
    s9, _ = score_universe(syn9, profile_name="scoring_v1_sofort", config=cfg, is_synthetic_test=True, as_of_date="2026-12-26")
    r9 = s9.set_index("instrument_id").loc["SYN_TECH_15"]
    assert r9["dq_deductions_raw"] >= 50.0, r9["dq_notes"]
    assert r9["dq_deductions_total"] == 40.0
    assert abs(r9["data_quality_score"] - max(0.0, r9["dq_base_score"] - 40.0)) < 0.11
    for label in ("annual_only_us_expected_quarterly", "fx_missing", "consistency_violation", "cap_40"):
        assert label in str(r9["dq_notes"]), label
    assert bool(r9["available_estimated"]) is True and r9["available_date"] == "2026-04-30"

    # Test 10: Fix 3 Filing-Alter ab available_date + Karenz + Schätzung
    def _veto(row_dict, as_of):
        row = pd.Series({"_region_cadence": "EU_ESEF_ANNUAL", "filing_form": "ESEF_ANNUAL", **row_dict})
        _, _, vetoed, reasons, fi_ = evaluate_red_flags_and_vetoes(row, "standard", cfg, as_of_date=as_of)
        return vetoed, reasons, fi_
    dec = {"period_end": "2025-12-31", "available_date": "2026-04-15"}
    v, _, fi_mar = _veto(dec, "2027-03-15")  # period_end >400d her, available ~334d: KEIN Veto
    assert v is False and fi_mar["age_days"] < 400
    v, reasons, fi_jun = _veto(dec, "2027-06-15")  # age>400 und overdue>30: Veto
    assert v is True and any("veto_stale_filing_20f_esef" in r for r in reasons)
    v, _, fi_warn = _veto(dec, "2027-05-15")  # overdue>0, age<400: Warnung, kein Veto
    assert v is False and fi_warn["report_overdue"] is True
    v, reasons, fi_est = _veto({"period_end": "2025-12-31"}, "2026-03-01")  # vor geschätzter Verfügbarkeit
    assert fi_est["available_estimated"] is True and str(fi_est["available_date"]) == "2026-04-30"
    assert v is True and any("not_yet_available" in r for r in reasons)
    v, _, _ = _veto({**dec, "available_date": "2025-04-15", "period_end": "2024-12-31",
                     "retrieved_at": "2027-06-01"}, "2027-06-15")  # Abrufdatum zählt nie
    assert v is True
    us_row = pd.Series({"_region_cadence": "US_TTM", "filing_form": "10-Q",
                        "period_end": "2025-12-31", "available_date": "2026-01-15"})
    _, _, v_us, reasons_us, _ = evaluate_red_flags_and_vetoes(us_row, "standard", cfg, as_of_date="2026-08-01")
    assert v_us is True and any("veto_stale_filing_us" in r for r in reasons_us)

    # Test 11: v1-Mindestkategorien 3/4 (2 Kategorien reichen nicht)
    s11, _ = score_universe(syn8, profile_name="scoring_v1_sofort", config=cfg, is_synthetic_test=True, as_of_date="2026-12-26")
    by11 = s11.set_index("instrument_id")
    assert by11.loc["SYN_TECH_12", "categories_available"] == 2
    assert math.isnan(by11.loc["SYN_TECH_12", "final_score"])
    assert not math.isnan(by11.loc["SYN_TECH_13", "final_score"])  # v1: 4/4 vorhanden


    return {
        "status": "ok",
        "tests_passed": 11,
        "synthetic_rows": len(syn),
        "v1_scored": int((s_v1["score_status"] == "scored").sum()),
        "v1_vetoed": int((s_v1["score_status"] == "vetoed").sum()),
        "v1_excluded": int((s_v1["score_status"] == "excluded_type").sum()),
        "v1_separate": int((s_v1["score_status"] == "separate_profile_required").sum()),
        "v1_insufficient": int((s_v1["score_status"] == "insufficient_categories").sum()),
        "v2_scored": int((s_v2["score_status"] == "scored").sum()),
    }


# ---------------------------------------------------------------------------
# 10. CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Trade – Markt-Scanner Scoring-Engine (Code-Skelett)")
    parser.add_argument("--input", type=str, help="Pfad zur Kennzahlen-CSV")
    parser.add_argument("--output-dir", type=str, default=".", help="Zielordner für scores/breakdown CSVs")
    parser.add_argument("--metrics-yaml", type=str, default=None, help="Pfad zu metric_definitions_v1_2.yaml")
    parser.add_argument("--scoring-yaml", type=str, default=None, help="Pfad zu scoring_config_v1.yaml")
    parser.add_argument("--profile", type=str, default="scoring_v1_sofort", help="Scoring-Profil (Standard: scoring_v1_sofort)")
    parser.add_argument("--as-of-date", type=str, default=None, help="Stichtag ISO (YYYY-MM-DD)")
    parser.add_argument("--winsorize-before-rank", action="store_true", help="Rohwerte vor Perzentil-Ranking an 1./99. Perzentil winsorisieren")
    parser.add_argument("--include-separate-reits", action="store_true", help="REITs in eigener Peer-Gruppe scoren")
    parser.add_argument("--run-self-test", action="store_true", help="Synthetische Selbsttests ausführen")
    args = parser.parse_args(argv)

    if args.run_self_test:
        res = run_synthetic_tests(args.metrics_yaml, args.scoring_yaml)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if not args.input:
        parser.error("Entweder --input <csv> oder --run-self-test angeben.")

    cfg = load_scoring_config(
        metrics_yaml_path=args.metrics_yaml,
        scoring_yaml_path=args.scoring_yaml,
        winsorize_before_rank=args.winsorize_before_rank,
        include_separate_reits=args.include_separate_reits,
    )
    scores_df, breakdown_df = score_universe(
        data=args.input,
        profile_name=args.profile,
        config=cfg,
        as_of_date=args.as_of_date,
    )
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scores_path = out_dir / f"scores_{args.profile}.csv"
    breakdown_path = out_dir / f"scores_breakdown_{args.profile}.csv"
    scores_df.to_csv(scores_path, index=False, encoding="utf-8")
    breakdown_df.to_csv(breakdown_path, index=False, encoding="utf-8")
    print(f"Fertig: {len(scores_df)} Zeilen -> {scores_path}, {len(breakdown_df)} Zerlegungszeilen -> {breakdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
