"""dashboard_core.py – Reine Daten-, Formatierungs- & Chart-Logik fuer Trade Dashboard (MVP v2).

Strikt getrennt von Streamlit (UI liegt in trade_dashboard_app.py), damit alle
Funktionen lokal per pytest / Python importiert und unit-getestet werden koennen.

Prinzipien:
- Keine gefaelschten Kurse: load_prices_for_ticker() liefert bei fehlender Kursquelle
  ein leeres DataFrame mit Grundcode 'missing_price'.
- Grundcode-Formatter liest metric_definitions_v1.yaml (+ optionales v1.1 Addendum),
  inkl. vollstaendigem eingebautem Fallback fuer alle Grundcodes.
- Provenienz-Disziplin: fehlende Herkunftsfelder werden ehrlich als
  'im Prototyp nicht exportiert' markiert (nie erfunden).
- Lightweight Charts Attribution-Logo bleibt strikt AN (Apache-2.0-Bedingung).
"""

from __future__ import annotations

import html
import json
import math
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

try:
    import yaml  # type: ignore
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

try:
    import plotly.graph_objects as go  # type: ignore
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False


# ============================================================
# Konstanten & eingebaute Fallbacks (aus metric_definitions_v1.yaml + v1.1)
# ============================================================
SCHEMA_VERSION = "2.0.0"
DEFAULT_FORMULA_VERSION = "v1.0"

# Empfehlung fuer Produktivbetrieb: exaktes v5.x-Bundle lokal unter static/ ablegen.
LWC_CDN_URL = "https://unpkg.com/lightweight-charts@5.0.0/dist/lightweight-charts.standalone.production.js"

# Steuer-/Domizil-Conduits: ISIN-Praefix != automatisch Heimatboerse!
CONDUIT_ISIN_PREFIXES = {"IE", "LU", "JE", "GG", "IM", "KY", "BM", "VG", "CY", "NL"}

# Untereinheiten -> ISO-4217 Hauptwaehrung (Faktor 0.01)
SUBCURRENCY_MAP: Dict[str, Tuple[str, float]] = {
    "GBX": ("GBP", 0.01),
    "GBP_PENCE": ("GBP", 0.01),
    "USX": ("USD", 0.01),
    "USC": ("USD", 0.01),
    "EUX": ("EUR", 0.01),
    "EUC": ("EUR", 0.01),
    "ZAC": ("ZAR", 0.01),
}

# Banken-/Versicherungs-/REIT-Ausschluesse (identisch zu metric_definitions_v1.yaml)
DEFAULT_SECTOR_PROFILES: Dict[str, Dict[str, Any]] = {
    "bank": {
        "label_de": "Banken",
        "sic_ranges": ["6020-6036", "6090-6099", "6140-6163"],
        "excluded_metrics": [
            "gross_margin", "ebit_margin", "ebitda_ttm", "fcf_ttm", "fcf_margin",
            "fcf_yield", "ev", "ev_revenue", "ev_ebitda", "ev_ebit",
            "net_debt_ebitda", "interest_coverage", "current_ratio",
            "cash_conversion", "accruals", "capex_intensity",
        ],
    },
    "insurance": {
        "label_de": "Versicherungen",
        "sic_ranges": ["6310-6321", "6330-6361"],
        "excluded_metrics": ["gross_margin", "ebitda_ttm", "ev_ebitda", "current_ratio", "net_debt_ebitda"],
    },
    "health_insurer": {
        "label_de": "Krankenversicherung / Managed Care",
        "sic_ranges": ["6324-6324"],
        "excluded_metrics": ["gross_margin", "ev_ebitda"],
    },
    "reit_sic": {
        "label_de": "REIT (SIC 6798)",
        "sic_ranges": ["6798-6798"],
        "excluded_metrics": ["pe_ttm", "ev_ebitda", "gross_margin"],
    },
}

# Bekannte Anker-Sektor-Zuordnungen als Fallback (wenn SIC nicht in anker_kennzahlen.csv steht)
ANCHOR_SECTOR_PROFILE_HINTS: Dict[str, str] = {
    "JPM": "bank",
    "CFR": "bank",
    "IBOC": "bank",
    "FRBA": "bank",
    "BRK.B": "insurance",
    "UNH": "health_insurer",
}

# Eingebauter Fallback fuer alle 27 Grundcodes aus v1.0 + 3 aus v1.1 Addendum
DEFAULT_REASON_CODES: Dict[str, Dict[str, str]] = {
    "ok": {"label_de": "OK", "ui_display": "", "severity": "ok", "category": "status", "description": "Wert plausibel und vollstaendig berechnet."},
    "missing_cik": {"label_de": "Ohne CIK", "ui_display": "n.v.", "severity": "warn", "category": "master_data", "description": "Kein SEC-CIK zugeordnet (z. B. Nicht-US-Titel oder FDIC-Bank ohne Holding)."},
    "no_filing": {"label_de": "Kein Filing", "ui_display": "n.v.", "severity": "warn", "category": "source", "description": "Kein passendes XBRL-Filing (10-K/10-Q/20-F/40-F) vorhanden."},
    "missing_tag": {"label_de": "Tag fehlt", "ui_display": "n.v.", "severity": "info", "category": "mapping", "description": "Keines der priorisierten XBRL-Tags im Filing gefunden."},
    "missing_period": {"label_de": "Periode fehlt", "ui_display": "n.v.", "severity": "warn", "category": "period", "description": "Kein gueltiger Periodenkontext im erlaubten Tagesfenster."},
    "missing_input": {"label_de": "Eingangswert fehlt", "ui_display": "n.v.", "severity": "info", "category": "calc", "description": "Mindestens ein benoetigter Bestandteil der Formel fehlt."},
    "missing_price": {"label_de": "Kurs fehlt", "ui_display": "n.v.", "severity": "warn", "category": "market", "description": "Kein Schlusskurs fuer den Stichtag vorhanden (Kursquelle noch nicht angebunden)."},
    "stale_price": {"label_de": "Kurs veraltet", "ui_display": "ALT", "severity": "warn", "category": "market", "description": "Letzter Schlusskurs aelter als 1 Handelstag."},
    "missing_fx_rate": {"label_de": "FX-Kurs fehlt", "ui_display": "n.v.", "severity": "warn", "category": "currency", "description": "Kein Wechselkurs in fx_rates fuer Waehrungsumrechnung vorhanden."},
    "insufficient_history_new_cik": {"label_de": "Neue CIK / zu kurz", "ui_display": "n.v.", "severity": "warn", "category": "period", "description": "Neue Holding-/Reorg-CIK ohne Vorjahreshistorie (z. B. XOM 2026); predecessor_cik pruefen."},
    "ttm_incomplete": {"label_de": "TTM unvollstaendig", "ui_display": "n.v.", "severity": "warn", "category": "period", "description": "Keine 4 lueckenlosen Quartale und kein passender YTD+FY-Vorjahresabgleich."},
    "annual_only": {"label_de": "Nur Jahreswerte", "ui_display": "FY", "severity": "info", "category": "period", "description": "Nur Jahresfilings (z. B. 20-F bei ADRs); kein echtes Quartals-TTM."},
    "fiscal_change": {"label_de": "GJ-Umstellung", "ui_display": "GJ!", "severity": "warn", "category": "period", "description": "Uebergangsperiode durch Wechsel des Geschaeftsjahresendes."},
    "period_mismatch": {"label_de": "Perioden-Mismatch", "ui_display": "!", "severity": "error", "category": "period", "description": "Zaehler/Nenner oder Differenz-Terme stammen von unterschiedlichen period_end bzw. TTM-Basen."},
    "neg_denominator": {"label_de": "Nicht sinnvoll (Nenner <= 0)", "ui_display": "n.s.", "severity": "muted", "category": "math", "description": "Negative oder nicht sinnvolle Bezugsgroesse (z. B. Verlust bei KGV/Payout oder negatives EK bei ROE)."},
    "zero_denominator": {"label_de": "Nicht sinnvoll (Nenner = 0)", "ui_display": "n.s.", "severity": "muted", "category": "math", "description": "Division durch Null verhindert."},
    "invalid_zero_shares": {"label_de": "Aktienzahl = 0", "ui_display": "!", "severity": "error", "category": "quality", "description": "Aktienzahl als 0 gemeldet (z. B. SHOP-Anomalie) - gesperrt fuer Marktkap."},
    "share_count_mismatch": {"label_de": "Aktienzahl unplausibel", "ui_display": "!", "severity": "error", "category": "quality", "description": "Abweichung zwischen Deckblatt-Aktienzahl und NetIncome/EPS > 20 % (z. B. Dual-Class BRK.B, V, MA, CMCSA)."},
    "currency_mismatch": {"label_de": "Waehrungs-Mismatch", "ui_display": "FX!", "severity": "error", "category": "currency", "description": "Unterschiedliche Waehrungen innerhalb derselben Kennzahl erkannt (z. B. TSM Payout TWD/USD)."},
    "ambiguous_currency": {"label_de": "Waehrung/Untereinheit unklar", "ui_display": "FX?", "severity": "error", "category": "currency", "description": "Untereinheit unklar (z. B. GBX Pence vs. GBP Pfund an LSE oder Faktor-100-Sprung)."},
    "eps_ads_basis_unverified": {"label_de": "ADS-Basis ungeprueft", "ui_display": "ADS?", "severity": "warn", "category": "adr", "description": "Unklar ob EPS/Aktienzahl je Stammaktie oder je ADS gemeldet ist (z. B. BABA 8:1)."},
    "not_applicable_type": {"label_de": "Nicht anwendbar (Typ)", "ui_display": "–", "severity": "muted", "category": "applicability", "description": "Kennzahl fuer diesen Wertpapiertyp nicht sinnvoll (z. B. KGV bei ETF/SPAC/Warrant)."},
    "not_applicable_sector": {"label_de": "Nicht anwendbar (Sektor)", "ui_display": "–", "severity": "muted", "category": "applicability", "description": "Kennzahl fuer diese Branche nicht sinnvoll (z. B. EV/EBITDA bei Banken, Bruttomarge bei Krankenversicherern)."},
    "not_implemented_mvp": {"label_de": "Spaetere Stufe", "ui_display": "MVP+", "severity": "info", "category": "roadmap", "description": "Spezialkennzahl fuer Stufe 2/3 vorgesehen (z. B. FFO/AFFO, CET1, Yield to Call)."},
    "restatement_warning": {"label_de": "Restatement-Warnung", "ui_display": "8-K 4.02", "severity": "error", "category": "event", "description": "8-K Item 4.02 aktiv - fruehere Abschluesse ggf. nicht mehr verlaesslich."},
    "earnings_preview_only": {"label_de": "8-K Vorschau", "ui_display": "8-K 2.02", "severity": "info", "category": "event", "description": "Vorlaeufige Earnings-Meldung; Kennzahlen erst nach 10-Q/10-K aktualisieren."},
    "suspect_outlier": {"label_de": "Unplausibler Ausreisser", "ui_display": "Pruef!", "severity": "warn", "category": "quality", "description": "Logik- oder Schwellwertverletzung (z. B. EBIT-Marge > Bruttomarge oder Zinsdeckung > 100x)."},
    # v1.1 Addendum Ergaenzungen
    "source_tag_unapproved": {"label_de": "Tag ungeprueft", "ui_display": "Tag?", "severity": "warn", "category": "mapping", "description": "Neuer XBRL-Tag noch nicht in tag_governance freigegeben."},
    "delisted_no_data": {"label_de": "Delisted ohne Daten", "ui_display": "DEL", "severity": "muted", "category": "master_data", "description": "Wertpapier delisted; keine aktiven Kurse mehr."},
    "unit_mismatch": {"label_de": "Einheiten-Mismatch", "ui_display": "Unit!", "severity": "error", "category": "quality", "description": "Unerwartete Einheit im Rohfakt (z. B. shares statt USD)."},
}

SEVERITY_COLORS: Dict[str, Tuple[str, str]] = {
    # severity -> (text_hex, bg_rgba)
    "ok": ("#10b981", "rgba(16, 185, 129, 0.14)"),
    "info": ("#38bdf8", "rgba(56, 189, 248, 0.14)"),
    "warn": ("#f59e0b", "rgba(245, 158, 11, 0.16)"),
    "error": ("#ef4444", "rgba(239, 68, 68, 0.16)"),
    "muted": ("#94a3b8", "rgba(148, 163, 184, 0.16)"),
}

UI_COLOR_NAME_MAP: Dict[str, str] = {
    "muted_grey": "muted",
    "error_red": "error",
    "warn_amber": "warn",
    "info_blue": "info",
    "ok_green": "ok",
}

US_EXCHANGE_HINTS = {
    "NASDAQ", "NYSE", "NYSE_AMERICAN", "NYSE AMERICAN", "NYSE_ARCA", "NYSE ARCA",
    "CBOE_BZX", "CBOE BZX", "TXSE", "IEX",
}

EXCLUDED_UNIVERSE_FILENAMES = {
    "universum_schema_template.csv",
}

NON_EU_EUROPEAN_COUNTRIES = {"GB", "UK", "CH", "NO", "IS"}


# ============================================================
# Pfad-Suche & Laden (Env-Variablen + Standard-Repo-Pfade)
# ============================================================
def get_candidate_dirs(app_dir: Path, env_var: str, rel_paths: List[str]) -> List[Path]:
    dirs: List[Path] = []
    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        dirs.append(Path(env_val).expanduser())
    for rel in rel_paths:
        dirs.append(app_dir / rel)
        dirs.append(app_dir.parent / rel)
    # Deduplizieren unter Beibehaltung der Reihenfolge
    seen: set[str] = set()
    unique: List[Path] = []
    for d in dirs:
        key = str(d.resolve()) if d.exists() else str(d)
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def find_first_existing(candidates: List[Path]) -> Optional[Path]:
    for p in candidates:
        if p.exists():
            return p
    return None


def read_csv_robust(path: Path) -> Tuple[pd.DataFrame, str]:
    """Liest CSV mit UTF-8-BOM/UTF-8/Latin-1 Fallback und meldet das genutzte Encoding."""
    last_err: Optional[Exception] = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            df = pd.read_csv(path, dtype=str, encoding=enc).fillna("")
            return df, enc
        except UnicodeDecodeError as exc:
            last_err = exc
    if last_err:
        raise last_err
    return pd.read_csv(path, dtype=str).fillna(""), "unknown"


# ============================================================
# Validierung: ISIN (ISO 6166), Subcurrency, Region, Mojibake
# ============================================================
def validate_isin(isin: str) -> bool:
    """Prueft ISO-6166-Format und Luhn-Pruefziffer einer ISIN."""
    code = (isin or "").strip().upper()
    if not re.match(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", code):
        return False
    digits_str = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in code)
    total = 0
    for idx, ch in enumerate(reversed(digits_str)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (total % 10) == 0


def detect_subcurrency(currency_raw: str) -> Tuple[str, float, bool]:
    """Gibt (currency_norm, scale_factor, is_subcurrency) zurueck."""
    raw = (currency_raw or "").strip()
    if not raw:
        return "", 1.0, False
    # Case-sensitive Check fuer 'GBp', 'USc', 'EUc', 'ZAc' vor upper()
    if raw in ("GBp", "GBX", "gbx", "p"):
        return "GBP", 0.01, True
    if raw in ("USc", "USX", "usx"):
        return "USD", 0.01, True
    if raw in ("EUc", "EUX", "eux"):
        return "EUR", 0.01, True
    if raw in ("ZAc", "ZAC", "zac"):
        return "ZAR", 0.01, True
    up = raw.upper()
    if up in SUBCURRENCY_MAP:
        norm, factor = SUBCURRENCY_MAP[up]
        return norm, factor, True
    return up, 1.0, False


def infer_region_group(row_exchange: str, exchange_country: str, source_file: str) -> str:
    ex_up = (row_exchange or "").strip().upper()
    ctry = (exchange_country or "").strip().upper()
    fname = (source_file or "").lower()
    if ex_up in US_EXCHANGE_HINTS or ctry == "US":
        return "US"
    if ctry == "GB" or "lse_london" in fname:
        return "UK_NON_EU"
    if ctry == "CH" or "six_" in fname:
        return "CH_NON_EU"
    if ctry in ("NO", "IS") or "oslo" in fname or "island" in fname:
        return "EEA_NON_EU"
    return "EU"


def has_possible_mojibake(text: str) -> bool:
    """Erkennt typische Fragezeichen-/Replacement-Artefakte mitten in Werten (z. B. '?sar hf.', 'Bl?a L?ni?')."""
    s = (text or "").strip()
    if not s:
        return False
    if "\ufffd" in s:
        return True
    if re.search(r"(^|\s)\?[A-Za-z]|[A-Za-z]\?[A-Za-z]", s):
        return True
    return False


# ============================================================
# Universum-Lader (US + Xetra + alle 30 EU-CSVs ohne Doppelzaehlung!)
# ============================================================
def _base_exchange_stem(filename: str) -> Tuple[str, bool]:
    """'universum_nasdaq_enriched.csv' -> ('universum_nasdaq', True)."""
    stem = Path(filename).stem.lower()
    if stem.endswith("_enriched"):
        return stem[:-9], True
    return stem, False


def discover_universe_csvs(search_dirs: List[Path]) -> List[Path]:
    """Findet alle universum_*.csv Dateien und bevorzugt *_enriched.csv vor Basisdateien."""
    by_stem: Dict[str, Tuple[Path, bool]] = {}
    for d in search_dirs:
        if not d.exists() or not d.is_dir():
            continue
        for f in sorted(d.glob("universum_*.csv")):
            if f.name.lower() in EXCLUDED_UNIVERSE_FILENAMES:
                continue
            base_stem, is_enriched = _base_exchange_stem(f.name)
            prev = by_stem.get(base_stem)
            if prev is None:
                by_stem[base_stem] = (f, is_enriched)
            elif is_enriched and not prev[1]:
                by_stem[base_stem] = (f, True)
    return [pair[0] for pair in sorted(by_stem.values(), key=lambda x: x[0].name)]


def load_universe(search_dirs: List[Path]) -> Tuple[pd.DataFrame, List[Dict[str, Any]], List[str]]:
    """Laedt US-, Xetra- und alle 30 EU-CSV-Dateien, normalisiert Hilfsspalten und prueft ISIN-Dubletten."""
    csv_files = discover_universe_csvs(search_dirs)
    frames: List[pd.DataFrame] = []
    file_meta: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for f in csv_files:
        try:
            df, enc = read_csv_robust(f)
            base_stem, is_enriched = _base_exchange_stem(f.name)
            df["_source_file"] = f.name
            df["_base_stem"] = base_stem
            df["_is_enriched"] = is_enriched
            df["_encoding"] = enc

            # Fehlende Standardspalten sicher anlegen
            for col in [
                "company_name", "ticker", "exchange", "mic", "exchange_country",
                "hq_city", "hq_country", "hq_state", "isin", "cik", "currency",
                "sector", "security_type", "is_primary_listing", "dual_listing_note",
                "yf_symbol", "listing_status", "source", "fetched_at",
                "verification_status", "cik_match_method", "sic",
            ]:
                if col not in df.columns:
                    df[col] = ""

            frames.append(df)
            file_meta.append({
                "file": f.name,
                "path": str(f),
                "rows": len(df),
                "is_enriched": is_enriched,
                "encoding": enc,
            })
        except Exception as exc:
            warnings.append(f"Konnte {f.name} nicht laden: {exc}")

    if not frames:
        return pd.DataFrame(), file_meta, warnings

    uni = pd.concat(frames, ignore_index=True)

    # Standardisierte Hilfsspalten fuer Screener, Dedup & Datenqualitaet
    uni["_region_group"] = [
        infer_region_group(ex, ct, sf)
        for ex, ct, sf in zip(uni["exchange"], uni["exchange_country"], uni["_source_file"])
    ]
    sub_info = [detect_subcurrency(c) for c in uni["currency"]]
    uni["_currency_norm"] = [x[0] for x in sub_info]
    uni["_price_scale_factor"] = [x[1] for x in sub_info]
    uni["_is_subcurrency"] = [x[2] for x in sub_info]

    isin_clean = uni["isin"].astype(str).str.strip().str.upper()
    uni["_has_isin"] = isin_clean.str.len() > 0
    uni["_isin_valid"] = [validate_isin(x) if x else False for x in isin_clean]
    uni["_isin_prefix"] = isin_clean.str[:2]
    uni["_is_conduit_isin"] = uni["_isin_prefix"].isin(CONDUIT_ISIN_PREFIXES) & uni["_has_isin"]
    uni["_has_cik"] = uni["cik"].astype(str).str.strip().str.len() > 0
    uni["_has_ticker"] = uni["ticker"].astype(str).str.strip().str.len() > 0
    uni["_has_sector"] = uni["sector"].astype(str).str.strip().str.len() > 0
    uni["_has_hq"] = uni["hq_country"].astype(str).str.strip().str.len() > 0
    uni["_has_mojibake"] = [has_possible_mojibake(x) for x in uni["company_name"]]

    # Cross-File- & In-File-Mehrfachlistungen ueber ISIN markieren
    non_empty_isins = isin_clean[uni["_has_isin"]]
    isin_counts = non_empty_isins.value_counts()
    uni["_isin_total_count"] = isin_clean.map(isin_counts).fillna(0).astype(int)
    uni["_is_multi_listed_isin"] = uni["_isin_total_count"] > 1

    # Duplikat-Pruefung innerhalb derselben Datei
    isin_file_counts = (
        uni[uni["_has_isin"]]
        .assign(_isin_u=isin_clean[uni["_has_isin"]])
        .groupby(["_source_file", "_isin_u"])
        .size()
    )
    uni["_isin_in_file_dup"] = False
    if not isin_file_counts.empty:
        dup_pairs = set(isin_file_counts[isin_file_counts > 1].index)
        uni["_isin_in_file_dup"] = [
            (sf, iu) in dup_pairs if hi else False
            for sf, iu, hi in zip(uni["_source_file"], isin_clean, uni["_has_isin"])
        ]

    # Typ-Normalisierung (leer -> unbekannt)
    uni["security_type"] = uni["security_type"].astype(str).str.strip().str.lower().replace("", "unbekannt")
    return uni, file_meta, warnings


# ============================================================
# YAML-Konfiguration (metric_definitions_v1.yaml + v1.1 + scoring_config_v1.yaml)
# ============================================================
def load_metric_config(config_dirs: List[Path]) -> Tuple[Dict[str, Any], List[str]]:
    """Laedt metric_definitions_v1.yaml und optional v1_1_addendum, mit eingebautem Fallback."""
    loaded_sources: List[str] = []
    reason_codes: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in DEFAULT_REASON_CODES.items()}
    ui_formatting: Dict[str, Dict[str, Any]] = {}
    sector_profiles: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in DEFAULT_SECTOR_PROFILES.items()}
    metric_defs: Dict[str, Dict[str, Any]] = {}
    formula_version = DEFAULT_FORMULA_VERSION

    if YAML_AVAILABLE:
        v1_path = find_first_existing([d / "metric_definitions_v1.yaml" for d in config_dirs])
        if v1_path:
            try:
                raw_v1 = yaml.safe_load(v1_path.read_text(encoding="utf-8")) or {}
                formula_version = str(raw_v1.get("formula_version", formula_version))
                for code, meta in (raw_v1.get("reason_codes") or {}).items():
                    if isinstance(meta, dict):
                        reason_codes[code] = dict(meta)
                if isinstance(raw_v1.get("ui_formatting"), dict):
                    ui_formatting.update(raw_v1["ui_formatting"])
                if isinstance(raw_v1.get("sector_profiles"), dict):
                    for sp, meta in raw_v1["sector_profiles"].items():
                        sector_profiles[sp] = dict(meta)
                for m in (raw_v1.get("metric_definitions") or []):
                    if isinstance(m, dict) and m.get("id"):
                        metric_defs[m["id"]] = dict(m)
                loaded_sources.append(str(v1_path))
            except Exception as exc:
                loaded_sources.append(f"FEHLER beim Lesen von {v1_path.name}: {exc}")

        v11_path = find_first_existing([d / "metric_definitions_v1_1_addendum.yaml" for d in config_dirs])
        if v11_path:
            try:
                raw_v11 = yaml.safe_load(v11_path.read_text(encoding="utf-8")) or {}
                formula_version = str(raw_v11.get("formula_version", formula_version))
                # Delta-Reason-Codes oder zusaetzliche Sektoren uebernehmen
                for section_key in ("reason_codes", "additional_reason_codes", "failure_reason_codes"):
                    sec = raw_v11.get(section_key)
                    if isinstance(sec, dict):
                        for code, meta in sec.items():
                            if isinstance(meta, dict):
                                reason_codes[code] = {**reason_codes.get(code, {}), **meta}
                loaded_sources.append(str(v11_path))
            except Exception as exc:
                loaded_sources.append(f"FEHLER beim Lesen von {v11_path.name}: {exc}")

    return {
        "formula_version": formula_version,
        "reason_codes": reason_codes,
        "ui_formatting": ui_formatting,
        "sector_profiles": sector_profiles,
        "metric_definitions": metric_defs,
    }, loaded_sources


def load_anchors(search_dirs: List[Path]) -> Tuple[pd.DataFrame, Optional[str]]:
    p = find_first_existing([d / "anker_kennzahlen.csv" for d in search_dirs])
    if not p:
        return pd.DataFrame(), None
    df = pd.read_csv(p)
    return df, str(p)


def load_scoring_config(config_dirs: List[Path]) -> Tuple[Optional[dict], Optional[str]]:
    if not YAML_AVAILABLE:
        return None, None
    p = find_first_existing([d / "scoring_config_v1.yaml" for d in config_dirs])
    if not p:
        return None, None
    return yaml.safe_load(p.read_text(encoding="utf-8")), str(p)


def load_summary_jsons(search_dirs: List[Path]) -> Dict[str, Tuple[Optional[dict], Optional[str]]]:
    result: Dict[str, Tuple[Optional[dict], Optional[str]]] = {}
    for fname in ("universum_summary_enriched.json", "universum_eu_summary.json"):
        p = find_first_existing([d / fname for d in search_dirs])
        if p:
            try:
                result[fname] = (json.loads(p.read_text(encoding="utf-8")), str(p))
            except Exception:
                result[fname] = (None, str(p))
        else:
            result[fname] = (None, None)
    return result


# ============================================================
# Grundcode-Formatter & Provenienz-Badges
# ============================================================
def get_reason_meta(reason_code: str, metric_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    rc_key = (reason_code or "ok").strip()
    rc_map = (metric_cfg or {}).get("reason_codes") or DEFAULT_REASON_CODES
    ui_fmt = (metric_cfg or {}).get("ui_formatting") or {}

    base = dict(rc_map.get(rc_key) or DEFAULT_REASON_CODES.get(rc_key) or {
        "label_de": rc_key,
        "ui_display": rc_key,
        "severity": "warn",
        "category": "unknown",
        "description": f"Unbekannter Grundcode: {rc_key}",
    })
    if rc_key in ui_fmt and isinstance(ui_fmt[rc_key], dict):
        u = ui_fmt[rc_key]
        if u.get("text") is not None:
            base["ui_display"] = str(u["text"])
        if u.get("color"):
            base["severity"] = UI_COLOR_NAME_MAP.get(str(u["color"]), base.get("severity", "muted"))
    return base


def format_metric_with_reason(
    value: Any,
    fmt: str = "pct_1f",
    reason_code: str = "ok",
    currency: str = "",
    metric_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Formatiert einen Kennzahlenwert gemaess metric_definitions_v1.yaml.

    Liefert dict mit: display, raw_value, reason_code, label_de, description, severity, color_hex, bg_rgba.
    """
    rc = (reason_code or "ok").strip()

    # Pruefe ob ein nicht-ok Grundcode die Zahl ersetzt
    if rc not in ("ok", "", "annual_only", "earnings_preview_only"):
        meta = get_reason_meta(rc, metric_cfg)
        sev = str(meta.get("severity", "muted"))
        color_hex, bg_rgba = SEVERITY_COLORS.get(sev, SEVERITY_COLORS["muted"])
        return {
            "display": meta.get("ui_display") or "n.v.",
            "raw_value": value,
            "reason_code": rc,
            "label_de": meta.get("label_de", rc),
            "description": meta.get("description", ""),
            "severity": sev,
            "color_hex": color_hex,
            "bg_rgba": bg_rgba,
        }

    # Wert leer -> Fallback auf missing_input (ausser reason_code explizit gesetzt)
    is_empty = (
        value is None
        or (isinstance(value, float) and math.isnan(value))
        or str(value).strip() == ""
    )
    if is_empty:
        fallback_rc = "missing_input"
        meta = get_reason_meta(fallback_rc, metric_cfg)
        sev = str(meta.get("severity", "info"))
        color_hex, bg_rgba = SEVERITY_COLORS.get(sev, SEVERITY_COLORS["info"])
        return {
            "display": meta.get("ui_display") or "n.v.",
            "raw_value": None,
            "reason_code": fallback_rc,
            "label_de": meta.get("label_de", fallback_rc),
            "description": meta.get("description", ""),
            "severity": sev,
            "color_hex": color_hex,
            "bg_rgba": bg_rgba,
        }

    try:
        num = float(value)
    except (TypeError, ValueError):
        return {
            "display": str(value),
            "raw_value": value,
            "reason_code": "ok",
            "label_de": "OK",
            "description": "",
            "severity": "ok",
            "color_hex": SEVERITY_COLORS["ok"][0],
            "bg_rgba": SEVERITY_COLORS["ok"][1],
        }

    # Formate gemaess metric_definitions_v1.yaml
    eff_rc = rc if rc in ("annual_only", "earnings_preview_only") else "ok"
    if fmt in ("pct", "pct_1f"):
        disp = f"{num * 100:.1f} %".replace(".", ",")
    elif fmt == "pct_2f":
        disp = f"{num * 100:.2f} %".replace(".", ",")
    elif fmt == "pct_0f":
        disp = f"{num * 100:.0f} %"
    elif fmt in ("x", "1f_x"):
        disp = f"{num:.1f}×".replace(".", ",")
    elif fmt == "2f_x":
        disp = f"{num:.2f}×".replace(".", ",")
    elif fmt == "1f_x_cap_100":
        if num > 100.0:
            disp = ">100×"
            eff_rc = "suspect_outlier" if rc == "ok" else rc
        else:
            disp = f"{num:.1f}×".replace(".", ",")
    elif fmt == "currency_abbrev":
        sign = "-" if num < 0 else ""
        a = abs(num)
        if a >= 1e12:
            disp = f"{sign}{a / 1e12:.2f}".replace(".", ",") + " Bio."
        elif a >= 1e9:
            disp = f"{sign}{a / 1e9:.2f}".replace(".", ",") + " Mrd."
        elif a >= 1e6:
            disp = f"{sign}{a / 1e6:.1f}".replace(".", ",") + " Mio."
        else:
            disp = f"{sign}{a:,.0f}".replace(",", ".")
        if currency:
            disp = f"{disp} {currency}"
    else:
        disp = f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    if eff_rc == "annual_only":
        disp = f"{disp} (FY)"

    meta = get_reason_meta(eff_rc, metric_cfg)
    sev = str(meta.get("severity", "ok"))
    color_hex, bg_rgba = SEVERITY_COLORS.get(sev, SEVERITY_COLORS["ok"])
    return {
        "display": disp,
        "raw_value": num,
        "reason_code": eff_rc,
        "label_de": meta.get("label_de", eff_rc),
        "description": meta.get("description", ""),
        "severity": sev,
        "color_hex": color_hex,
        "bg_rgba": bg_rgba,
    }


def _safe_float(val: Any) -> Optional[float]:
    if val is None or (isinstance(val, float) and math.isnan(val)) or str(val).strip() == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def infer_anchor_metric_reason(row: Dict[str, Any], metric_id: str, metric_cfg: Optional[Dict[str, Any]] = None) -> str:
    """Leitet fuer Prototyp-Ankerzeilen (ohne eigene reason_code-Spalte) ehrliche Grundcodes ab."""
    ticker = str(row.get("ticker", "")).upper()
    sp = ANCHOR_SECTOR_PROFILE_HINTS.get(ticker, "")
    profiles = (metric_cfg or {}).get("sector_profiles") or DEFAULT_SECTOR_PROFILES
    if sp and sp in profiles:
        if metric_id in (profiles[sp].get("excluded_metrics") or []):
            return "not_applicable_sector"

    if ticker == "XOM" and str(row.get("revenue_basis", "")) == "ttm_unvollstaendig":
        if metric_id not in ("cash", "debt", "equity", "assets", "shares_outstanding", "current_ratio"):
            return "insufficient_history_new_cik"

    val = _safe_float(row.get(metric_id))
    sq = str(row.get("shares_quality", "")).strip().lower()
    if metric_id == "shares_outstanding":
        if sq == "invalid_zero" or (val is not None and val == 0):
            return "invalid_zero_shares"
        if sq == "mismatch":
            return "share_count_mismatch"

    if metric_id in ("pe_ttm", "ev_ebitda", "ev_revenue", "pb_ratio", "ps_ratio", "fcf_yield", "dividend_yield", "market_cap"):
        if val is None:
            return "missing_price"

    net_inc = _safe_float(row.get("net_income_ttm"))
    equity = _safe_float(row.get("equity"))
    if metric_id == "roe" and equity is not None and equity <= 0:
        return "neg_denominator"
    if metric_id in ("payout_ratio", "cash_conversion") and net_inc is not None and net_inc <= 0:
        return "neg_denominator"
    if metric_id == "gross_margin" and val is None and _safe_float(row.get("ebit_margin")) is not None:
        return "suspect_outlier"

    rev_b = str(row.get("revenue_basis", "")).strip().lower()
    cfo_b = str(row.get("cfo_basis", "")).strip().lower()
    if metric_id in ("cash_conversion", "fcf_margin") and rev_b and cfo_b and rev_b != cfo_b:
        if val is not None:
            return "ok"  # Anzeigen, aber im Provenienz-Badge Warnung vermerken
        return "period_mismatch"

    if val is None:
        if rev_b == "ttm_unvollstaendig":
            return "ttm_incomplete"
        return "missing_input"

    if rev_b == "jahr" and metric_id in ("gross_margin", "ebit_margin", "net_margin", "fcf_margin", "roe", "roa", "cash_conversion", "payout_ratio"):
        return "annual_only"
    return "ok"


def build_provenance_dict(
    row: Dict[str, Any],
    metric_id: str,
    reason_code: str,
    source_override: str = "",
    formula_version: str = DEFAULT_FORMULA_VERSION,
) -> Dict[str, str]:
    """Erstellt ein vollst. Provenienz-Objekt (nie erfundene Werte!)."""
    rev_b = str(row.get("revenue_basis", "") or "").strip()
    cfo_b = str(row.get("cfo_basis", "") or "").strip()
    basis_note = rev_b
    if rev_b and cfo_b and rev_b != cfo_b:
        basis_note = f"{rev_b} / CFO={cfo_b} (gemischt!)"
    return {
        "metric_id": metric_id,
        "source": source_override or str(row.get("source") or "SEC EDGAR companyfacts (Anker-Prototyp)"),
        "reporting_currency": str(row.get("reporting_currency") or "im Prototyp nicht exportiert"),
        "period_end": str(row.get("period_end") or "im Prototyp nicht exportiert"),
        "filed_date": str(row.get("filed_date") or "im Prototyp nicht exportiert"),
        "accession": str(row.get("accession") or "im Prototyp nicht exportiert"),
        "accounting_standard": str(row.get("accounting_standard") or "im Prototyp nicht exportiert"),
        "source_tag_used": str(row.get("source_tag_used") or "im Prototyp nicht exportiert"),
        "basis": basis_note or "im Prototyp nicht exportiert",
        "formula_version": str(row.get("formula_version") or formula_version),
        "restatement_view": str(row.get("restatement_view") or "latest_restated (Prototyp)"),
        "reason_code": reason_code,
    }


def render_badge_html(text: str, severity: str = "muted", title_tooltip: str = "") -> str:
    color_hex, bg_rgba = SEVERITY_COLORS.get(severity, SEVERITY_COLORS["muted"])
    safe_text = html.escape(str(text))
    safe_tip = html.escape(str(title_tooltip), quote=True)
    return (
        f'<span title="{safe_tip}" style="display:inline-block;padding:2px 8px;'
        f'border-radius:999px;font-size:11px;font-weight:600;line-height:1.4;'
        f'color:{color_hex};background:{bg_rgba};border:1px solid {color_hex}44;'
        f'margin-right:4px;margin-bottom:3px;white-space:nowrap;">{safe_text}</span>'
    )


# ============================================================
# OHLCV-Loader (STRIKT KEINE FAKE-KURSE per Default!)
# ============================================================
def normalize_price_df(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    """Normalisiert OHLCV inkl. GBX/USX/EUX/ZAC -> Hauptwaehrung (* 0.01) + Faktor-100-Jump-Guard."""
    out = df.copy()
    flags: List[str] = []
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    for col in ["open", "high", "low", "close", "volume"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    if "adj_close" in out.columns:
        out["adj_close"] = pd.to_numeric(out["adj_close"], errors="coerce")
    else:
        out["adj_close"] = out["close"]
    if "currency" not in out.columns:
        out["currency"] = ""

    # Subcurrency-Normalisierung vor jeder Bewertung/FX-Umrechnung
    raw_cur = out["currency"].astype(str)
    for idx in out.index:
        norm_c, factor, is_sub = detect_subcurrency(raw_cur.at[idx])
        if is_sub:
            for col in ["open", "high", "low", "close", "adj_close"]:
                if pd.notna(out.at[idx, col]):
                    out.at[idx, col] = float(out.at[idx, col]) * factor
            out.at[idx, "currency"] = norm_c
            if "subcurrency_scaled_x0.01" not in flags:
                flags.append("subcurrency_scaled_x0.01")

    out = out.dropna(subset=["date", "open", "high", "low", "close"]).sort_values("date").reset_index(drop=True)

    # Faktor-100-Plausibilitaets-Guard (GBX/GBP-Provider-Glitch)
    if len(out) >= 2:
        prev = out["close"].shift(1)
        ratio = out["close"] / prev.replace(0.0, float("nan"))
        susp = ((ratio >= 80.0) & (ratio <= 125.0)) | ((ratio >= (1.0 / 125.0)) & (ratio <= (1.0 / 80.0)))
        if bool(susp.any()):
            flags.append("ambiguous_currency")

    return out, flags


def load_prices_for_ticker(
    prices_dirs: List[Path],
    ticker: str,
    isin: str = "",
    yf_symbol: str = "",
) -> Tuple[pd.DataFrame, bool, str, List[str], Optional[str]]:
    """Sucht ECHTE Kursdaten in data/prices/. Liefert bei Fehlen leeres DataFrame + 'missing_price'."""
    keys = []
    for raw in (ticker, yf_symbol, isin):
        k = (raw or "").strip().upper()
        if k and k not in keys:
            keys.append(k)
    for d in prices_dirs:
        if not d.exists() or not d.is_dir():
            continue
        for k in keys:
            for ext in (".parquet", ".csv"):
                cand = d / f"{k}{ext}"
                if cand.exists():
                    try:
                        raw_df = pd.read_parquet(cand) if ext == ".parquet" else pd.read_csv(cand)
                        norm_df, flags = normalize_price_df(raw_df)
                        rc = "ambiguous_currency" if "ambiguous_currency" in flags else "ok"
                        return norm_df, True, rc, flags, str(cand)
                    except Exception as exc:
                        return pd.DataFrame(), False, "missing_price", [f"read_error:{exc}"], str(cand)
    return pd.DataFrame(), False, "missing_price", [], None


def make_layout_test_ohlcv(seed_text: str = "LAYOUT_TEST", n_days: int = 260) -> pd.DataFrame:
    """NUR fuer explizit aktivierten UI-Layout-Test (OFF per Default!). Keine echten Marktdaten!"""
    seed = sum(ord(c) for c in (seed_text or "TEST")) % 10_000
    x = 100.0 + (seed % 40)
    rows = []
    cur = date.today() - timedelta(days=int(n_days * 1.45))
    state = seed + 31
    while len(rows) < n_days:
        if cur.weekday() < 5:
            state = (1103515245 * state + 12345) & 0x7FFFFFFF
            r = ((state / 0x7FFFFFFF) - 0.495) * 0.035
            op = round(x, 2)
            cl = round(max(1.0, op * (1.0 + r)), 2)
            hi = round(max(op, cl) * (1.0 + abs(r) * 0.35 + 0.002), 2)
            lo = round(min(op, cl) * (1.0 - abs(r) * 0.35 - 0.002), 2)
            vol = int(400_000 + (state % 1_800_000))
            rows.append({
                "date": cur.strftime("%Y-%m-%d"),
                "open": op, "high": hi, "low": lo, "close": cl,
                "adj_close": cl, "volume": vol, "currency": "TEST",
            })
            x = cl
        cur += timedelta(days=1)
    return pd.DataFrame(rows)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df.copy()
    out = df.copy()
    close = out["close"]
    out["ema20"] = close.ewm(span=20, adjust=False).mean()
    out["ema50"] = close.ewm(span=50, adjust=False).mean()
    out["ema200"] = close.ewm(span=200, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0.0, float("nan"))
    out["rsi14"] = 100.0 - (100.0 / (1.0 + rs))
    return out


def filter_timeframe(df: pd.DataFrame, preset: str) -> pd.DataFrame:
    if df.empty or preset == "Max":
        return df
    days_map = {"3M": 92, "6M": 183, "1J": 366, "3J": 1096, "5J": 1826}
    days = days_map.get(preset, 366)
    cutoff = (pd.to_datetime(df["date"]).max() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    return df[df["date"] >= cutoff].reset_index(drop=True)


def normalize_base_100(series: pd.Series) -> pd.Series:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if clean.empty or clean.iloc[0] == 0:
        return series * float("nan")
    return (pd.to_numeric(series, errors="coerce") / clean.iloc[0]) * 100.0


def compute_drawdown_pct(equity: pd.Series) -> pd.Series:
    eq = pd.to_numeric(equity, errors="coerce")
    peak = eq.cummax()
    return ((eq / peak.replace(0.0, float("nan"))) - 1.0) * 100.0


def prepare_lwc_payload(df: pd.DataFrame) -> dict:
    candles, volume, ema20, ema50, ema200, rsi = [], [], [], [], [], []
    for row in df.itertuples(index=False):
        t = str(row.date)
        candles.append({
            "time": t,
            "open": round(float(row.open), 4),
            "high": round(float(row.high), 4),
            "low": round(float(row.low), 4),
            "close": round(float(row.close), 4),
        })
        up = float(row.close) >= float(row.open)
        volume.append({
            "time": t,
            "value": float(row.volume),
            "color": "rgba(38,166,154,0.45)" if up else "rgba(239,83,80,0.45)",
        })
        if hasattr(row, "ema20") and pd.notna(row.ema20):
            ema20.append({"time": t, "value": round(float(row.ema20), 4)})
        if hasattr(row, "ema50") and pd.notna(row.ema50):
            ema50.append({"time": t, "value": round(float(row.ema50), 4)})
        if hasattr(row, "ema200") and pd.notna(row.ema200):
            ema200.append({"time": t, "value": round(float(row.ema200), 4)})
        if hasattr(row, "rsi14") and pd.notna(row.rsi14):
            rsi.append({"time": t, "value": round(float(row.rsi14), 2)})
    return {"candles": candles, "volume": volume, "ema20": ema20, "ema50": ema50, "ema200": ema200, "rsi": rsi}


# ============================================================
# Datenstatus, Coverage & Qualitaets-Checks (US + Xetra + EU)
# ============================================================
def compute_exchange_coverage(uni: pd.DataFrame) -> pd.DataFrame:
    """Berechnet vollstaendige Abdeckungs-Metriken je Boerse / Datei."""
    if uni.empty:
        return pd.DataFrame()
    rows: List[Dict[str, Any]] = []
    for (sf, ex, reg), g in uni.groupby(["_source_file", "exchange", "_region_group"], dropna=False):
        n = len(g)
        non_empty_mics = sorted({m.strip() for m in g["mic"].astype(str) if m.strip()})
        unique_isin = int(g.loc[g["_has_isin"], "isin"].str.strip().str.upper().nunique())
        rows.append({
            "Börse": ex or sf,
            "Region": reg,
            "MIC": ", ".join(non_empty_mics) if non_empty_mics else "(leer!)",
            "Datei": sf,
            "Einträge": n,
            "Stammaktien": int((g["security_type"] == "stammaktie").sum()),
            "ETFs": int((g["security_type"] == "etf").sum()),
            "Unique ISIN": unique_isin,
            "ISIN %": round(float(g["_has_isin"].mean()) * 100, 1),
            "ISIN valide %": round(float(g["_isin_valid"].mean()) * 100, 1),
            "Ticker %": round(float(g["_has_ticker"].mean()) * 100, 1),
            "CIK %": round(float(g["_has_cik"].mean()) * 100, 1),
            "Sektor %": round(float(g["_has_sector"].mean()) * 100, 1),
            "HQ %": round(float(g["_has_hq"].mean()) * 100, 1),
            "Unbekannt": int((g["security_type"] == "unbekannt").sum()),
            "GBX/Sub": int(g["_is_subcurrency"].sum()),
            "Encoding?": int(g["_has_mojibake"].sum()),
        })
    return pd.DataFrame(rows).sort_values("Einträge", ascending=False).reset_index(drop=True)


def run_data_quality_checks(
    uni: pd.DataFrame,
    summaries: Dict[str, Tuple[Optional[dict], Optional[str]]],
) -> List[Dict[str, str]]:
    """Fuehrt automatische Regressions- und Datenqualitaets-Checks aus."""
    checks: List[Dict[str, str]] = []
    if uni.empty:
        return [{"check": "Universum", "status": "warn", "detail": "Keine universum_*.csv geladen."}]

    # 1. Regressionstest LEN / EVN / KTN (duerfen auf Nicht-US-Boersen keine falsche US-CIK tragen!)
    non_us = uni[uni["_region_group"] != "US"]
    reg_hits = non_us[
        non_us["ticker"].str.upper().isin(["LEN", "EVN", "KTN"])
        & non_us["_has_cik"]
    ]
    if reg_hits.empty:
        checks.append({
            "check": "Regressions-Test Non-US SEC (LEN/EVN/KTN)",
            "status": "ok",
            "detail": "Keine falsche US-CIK bei LEN, EVN oder KTN auf XETRA/EU-Boersen.",
        })
    else:
        checks.append({
            "check": "Regressions-Test Non-US SEC (LEN/EVN/KTN)",
            "status": "error",
            "detail": f"KOLLISION bei: {reg_hits[['exchange', 'ticker', 'isin', 'cik']].to_dict('records')}",
        })

    # 2. GBX/Subcurrency-Warnung (z. B. LSE)
    sub_n = int(uni["_is_subcurrency"].sum())
    if sub_n > 0:
        checks.append({
            "check": "Untereinheiten-Warnung (GBX/USX/EUX/ZAC)",
            "status": "warn",
            "detail": f"{sub_n} Eintraege in Untereinheiten – Faktor-0,01-Normalisierung vor Bewertung/FX zwingend!",
        })
    else:
        checks.append({
            "check": "Untereinheiten-Warnung (GBX/USX/EUX/ZAC)",
            "status": "ok",
            "detail": "Keine Untereinheiten-Waehrungen im geladenen Ausschnitt.",
        })

    # 3. ESMA FIRDS Ticker-Luecke
    no_ticker = int((~uni["_has_ticker"]).sum())
    if no_ticker > 0:
        top_src = uni[~uni["_has_ticker"]]["_source_file"].value_counts().head(5).to_dict()
        checks.append({
            "check": "Fehlende Ticker (z. B. ESMA FIRDS)",
            "status": "warn",
            "detail": f"{no_ticker} Eintraege ohne Ticker (Identifikation ueber ISIN). Top-Quellen: {top_src}",
        })

    # 4. In-File & Cross-File ISIN-Duplikate
    in_file_dups = int(uni["_isin_in_file_dup"].sum())
    multi_unique = int(uni.loc[uni["_is_multi_listed_isin"], "isin"].str.strip().str.upper().nunique())
    if in_file_dups > 0:
        checks.append({
            "check": "ISIN-Duplikate innerhalb derselben Datei",
            "status": "warn",
            "detail": f"{in_file_dups} Zeilen gehoeren zu innerhalb derselben Datei doppelt gefuehrten ISINs (z. B. Mehrwaehrungs-ETFs an LSE/Milan/Amsterdam).",
        })
    checks.append({
        "check": "Cross-File Mehrfachlistungen (ISIN)",
        "status": "info",
        "detail": f"{multi_unique} eindeutige ISINs erscheinen in mehr als 1 Zeile/Datei – Dedup + is_primary_listing beachten.",
    })

    # 5. Leere MICs & Encoding/Mojibake
    empty_mic_files = sorted(uni.loc[uni["mic"].astype(str).str.strip() == "", "_source_file"].unique().tolist())
    if empty_mic_files:
        checks.append({
            "check": "Leere MIC-Spalte",
            "status": "warn",
            "detail": f"Dateien mit fehlendem MIC in Zeilen: {empty_mic_files}",
        })

    moj_n = int(uni["_has_mojibake"].sum())
    if moj_n > 0:
        moj_files = uni.loc[uni["_has_mojibake"], "_source_file"].value_counts().head(4).to_dict()
        checks.append({
            "check": "Encoding / Mojibake-Verdacht",
            "status": "warn",
            "detail": f"{moj_n} Namen mit '?'/Ersatzzeichen (z. B. Island UTF-8 pruefen): {moj_files}",
        })

    # 6. Conduit-ISINs (IE/LU/JE/GG/IM/KY/BM/VG/CY/NL)
    conduit_n = int(uni["_is_conduit_isin"].sum())
    if conduit_n > 0:
        checks.append({
            "check": "Conduit-ISINs erkannt",
            "status": "info",
            "detail": f"{conduit_n} Eintraege mit ISIN-Praefix {sorted(CONDUIT_ISIN_PREFIXES)} – nie blind als Primaernotierung werten.",
        })

    # 7. Summary-JSON Drift-Check (z. B. Xetra 44 vs. 239 oder US CIK-Stand)
    us_sum, us_sum_path = summaries.get("universum_summary_enriched.json", (None, None))
    if us_sum and isinstance(us_sum.get("exchanges"), dict):
        xetra_info = us_sum["exchanges"].get("universum_xetra.csv", {})
        if xetra_info.get("with_cik") == 239:
            checks.append({
                "check": "Summary-JSON Drift (US/Xetra)",
                "status": "warn",
                "detail": "universum_summary_enriched.json zeigt noch veraltete 239 Xetra-CIKs statt 44!",
            })
        else:
            checks.append({
                "check": "Summary-JSON (US/Xetra)",
                "status": "info",
                "detail": f"Stand {us_sum.get('fetched_at', '?')} (Xetra with_cik={xetra_info.get('with_cik', '?')}).",
            })

    eu_sum, _ = summaries.get("universum_eu_summary.json", (None, None))
    if eu_sum:
        bad_mics = [
            f"{e.get('file')}:{e.get('mic') or '(leer)'}"
            for e in eu_sum.get("exchanges", [])
            if e.get("mic") in ("", "ETFP", "ABUL", "XECM")
        ]
        if bad_mics:
            checks.append({
                "check": "EU-Summary MIC-Pruefung",
                "status": "warn",
                "detail": f"Auffaellige/fehlende MICs in universum_eu_summary.json: {', '.join(bad_mics)}",
            })

    return checks


# ============================================================
# Lightweight Charts v5/v4 (Apache 2.0, Attribution PFLICHT!)
# & TradingView Overview Widget (nur Anzeige, opt-in)
# ============================================================
def _safe_json_for_script(obj: Any) -> str:
    return json.dumps(obj).replace("</", "<\/")


def render_lightweight_chart_html(
    payload: dict,
    title: str,
    chart_type: str = "candlestick",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_ema200: bool = False,
    show_volume: bool = True,
    show_rsi: bool = True,
    height_px: int = 520,
    local_js_inline: Optional[str] = None,
) -> str:
    """Rendert Lightweight Charts v5/v4 HTML/JS. attributionLogo: true ist STRIKT AN."""
    safe_title = html.escape(title)
    data_json = _safe_json_for_script(payload)
    opts_json = _safe_json_for_script({
        "title": title,
        "chartType": chart_type,
        "ema20": show_ema20,
        "ema50": show_ema50,
        "ema200": show_ema200,
        "volume": show_volume,
        "rsi": show_rsi,
        "height": height_px,
    })
    if local_js_inline:
        script_tag = f"<script>{local_js_inline}</script>"
    else:
        script_tag = f'<script src="{LWC_CDN_URL}"></script>'

    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8" />
{script_tag}
<style>
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f172a; color: #e2e8f0; }}
  #legend {{ padding: 6px 10px; font-size: 12px; display: flex; gap: 14px; flex-wrap: wrap; border-bottom: 1px solid #1e293b; }}
  #chart {{ width: 100%; height: {height_px - 56}px; }}
  #attrib {{ font-size: 11px; color: #94a3b8; padding: 4px 10px; text-align: right; background: #0b1120; border-top: 1px solid #1e293b; }}
  #attrib a {{ color: #60a5fa; text-decoration: none; }}
</style>
</head>
<body>
<div id="legend"><span><b>{safe_title}</b></span><span id="ohlc">Crosshair bewegen...</span></div>
<div id="chart"></div>
<div id="attrib">Charts powered by <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">TradingView Lightweight Charts</a> (Apache 2.0)</div>
<script>
(function() {{
  const payload = {data_json};
  const opts = {opts_json};
  const el = document.getElementById("chart");
  const ohlcEl = document.getElementById("ohlc");

  if (!window.LightweightCharts) {{
    el.innerHTML = "<div style='padding:16px;color:#fca5a5;'>Lightweight Charts konnte nicht geladen werden (CDN/Offline?). Bitte Plotly-Fallback aktivieren oder JS-Bundle lokal unter static/lightweight-charts.standalone.production.js ablegen.</div>";
    return;
  }}

  const LWC = window.LightweightCharts;
  const chart = LWC.createChart(el, {{
    layout: {{
      background: {{ color: "#0f172a" }},
      textColor: "#cbd5e1",
      attributionLogo: true
    }},
    grid: {{
      vertLines: {{ color: "#1e293b" }},
      horzLines: {{ color: "#1e293b" }}
    }},
    crosshair: {{ mode: 0 }},
    rightPriceScale: {{ borderColor: "#334155" }},
    timeScale: {{ borderColor: "#334155" }},
    height: opts.height - 56
  }});

  const isV5 = (typeof chart.addSeries === "function" && !!LWC.CandlestickSeries);
  let mainSeries = null;

  if (isV5) {{
    if (opts.chartType === "line") {{
      mainSeries = chart.addSeries(LWC.LineSeries, {{ color: "#38bdf8", lineWidth: 2 }}, 0);
      mainSeries.setData(payload.candles.map(c => ({{ time: c.time, value: c.close }})));
    }} else {{
      mainSeries = chart.addSeries(LWC.CandlestickSeries, {{
        upColor: "#26a69a", downColor: "#ef5350",
        borderVisible: false, wickUpColor: "#26a69a", wickDownColor: "#ef5350"
      }}, 0);
      mainSeries.setData(payload.candles);
    }}
    if (opts.ema20) {{
      const s = chart.addSeries(LWC.LineSeries, {{ color: "#f59e0b", lineWidth: 1.5, title: "EMA20" }}, 0);
      s.setData(payload.ema20);
    }}
    if (opts.ema50) {{
      const s = chart.addSeries(LWC.LineSeries, {{ color: "#a855f7", lineWidth: 1.5, title: "EMA50" }}, 0);
      s.setData(payload.ema50);
    }}
    if (opts.ema200) {{
      const s = chart.addSeries(LWC.LineSeries, {{ color: "#e11d48", lineWidth: 1.5, title: "EMA200" }}, 0);
      s.setData(payload.ema200);
    }}
    let nextPane = 1;
    if (opts.volume) {{
      const v = chart.addSeries(LWC.HistogramSeries, {{ priceFormat: {{ type: "volume" }} }}, nextPane);
      v.setData(payload.volume);
      nextPane += 1;
    }}
    if (opts.rsi) {{
      const r = chart.addSeries(LWC.LineSeries, {{ color: "#22d3ee", lineWidth: 1.5, title: "RSI14" }}, nextPane);
      r.setData(payload.rsi);
    }}
  }} else {{
    mainSeries = (opts.chartType === "line")
      ? chart.addLineSeries({{ color: "#38bdf8", lineWidth: 2 }})
      : chart.addCandlestickSeries({{ upColor: "#26a69a", downColor: "#ef5350", borderVisible: false }});
    mainSeries.setData(opts.chartType === "line"
      ? payload.candles.map(c => ({{ time: c.time, value: c.close }}))
      : payload.candles);
  }}

  chart.subscribeCrosshairMove(param => {{
    if (!param || !param.time || !param.seriesData) return;
    const d = param.seriesData.get(mainSeries);
    if (!d) return;
    if (d.open !== undefined) {{
      ohlcEl.textContent = `${{param.time}} | O: ${{d.open.toFixed(2)}} H: ${{d.high.toFixed(2)}} L: ${{d.low.toFixed(2)}} C: ${{d.close.toFixed(2)}}`;
    }} else if (d.value !== undefined) {{
      ohlcEl.textContent = `${{param.time}} | Close: ${{d.value.toFixed(2)}}`;
    }}
  }});

  chart.timeScale().fitContent();
  window.addEventListener("resize", () => chart.applyOptions({{ width: el.clientWidth }}));
}})();
</script>
</body>
</html>"""


def render_tradingview_overview_widget_html(height_px: int = 380) -> str:
    """Legales TradingView-Embed-Widget (mit Branding, reine Anzeige, nie Datenbasis)."""
    cfg = _safe_json_for_script({
        "symbols": [
            ["S&P 500 ETF", "AMEX:SPY|12M"],
            ["Nasdaq 100 ETF", "NASDAQ:QQQ|12M"],
            ["DAX", "XETR:DAX|12M"],
            ["MSCI World ETF", "XETR:EUNL|12M"],
        ],
        "chartOnly": False,
        "width": "100%",
        "height": height_px - 20,
        "locale": "de_DE",
        "colorTheme": "dark",
        "autosize": True,
        "showVolume": False,
        "isTransparent": False,
    })
    return f"""<div class="tradingview-widget-container">
  <div class="tradingview-widget-container__widget"></div>
  <script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-symbol-overview.js" async>
  {cfg}
  </script>
</div>"""


# ============================================================
# Plotly Analyse-Charts (echte Daten aus anker_kennzahlen.csv & Universum)
# ============================================================
def build_plotly_margin_chart(row: Dict[str, Any], ticker: str):
    if not PLOTLY_AVAILABLE:
        return None
    items = [
        ("Bruttomarge", _safe_float(row.get("gross_margin"))),
        ("EBIT-Marge", _safe_float(row.get("ebit_margin"))),
        ("Nettomarge", _safe_float(row.get("net_margin"))),
        ("FCF-Marge", _safe_float(row.get("fcf_margin"))),
    ]
    labels = [x[0] for x in items if x[1] is not None]
    vals = [round(x[1] * 100, 1) for x in items if x[1] is not None]
    if not labels:
        return None
    colors = ["#10b981" if v >= 0 else "#ef4444" for v in vals]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors, text=[f"{v:.1f} %" for v in vals], textposition="auto"))
    fig.update_layout(
        title=f"Margen-Profil {ticker} (SEC EDGAR, %)",
        yaxis_title="Marge (%)",
        height=320,
        template="plotly_dark",
        margin=dict(l=30, r=20, t=45, b=30),
    )
    return fig


def build_plotly_balance_chart(row: Dict[str, Any], ticker: str):
    if not PLOTLY_AVAILABLE:
        return None
    curr = str(row.get("reporting_currency") or "Währung")
    items = [
        ("Cash", _safe_float(row.get("cash"))),
        ("Schulden", _safe_float(row.get("debt"))),
        ("Eigenkapital", _safe_float(row.get("equity"))),
        ("Bilanzsumme", _safe_float(row.get("assets"))),
    ]
    labels = [x[0] for x in items if x[1] is not None]
    vals = [round(x[1] / 1e9, 2) for x in items if x[1] is not None]
    if not labels:
        return None
    colors = ["#38bdf8", "#f59e0b", "#10b981", "#64748b"][:len(labels)]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors, text=[f"{v:.1f} Mrd." for v in vals], textposition="auto"))
    fig.update_layout(
        title=f"Bilanz-Struktur {ticker} (Mrd. {curr})",
        yaxis_title=f"Mrd. {curr}",
        height=320,
        template="plotly_dark",
        margin=dict(l=30, r=20, t=45, b=30),
    )
    return fig


def build_plotly_exchange_coverage_chart(cov_df: pd.DataFrame, top_n: int = 18):
    if not PLOTLY_AVAILABLE or cov_df.empty:
        return None
    sub = cov_df.head(top_n).sort_values("Einträge", ascending=True)
    fig = go.Figure()
    fig.add_trace(go.Bar(y=sub["Börse"], x=sub["Einträge"], name="Einträge gesamt", orientation="h", marker_color="#38bdf8"))
    fig.add_trace(go.Bar(y=sub["Börse"], x=sub["Unbekannt"], name="Unbekannt", orientation="h", marker_color="#f59e0b"))
    fig.update_layout(
        title=f"Top {min(top_n, len(sub))} Börsen: Einträge vs. Unbekannt",
        barmode="overlay",
        height=max(360, len(sub) * 26),
        template="plotly_dark",
        margin=dict(l=20, r=20, t=45, b=30),
    )
    return fig


def build_plotly_security_type_chart(uni: pd.DataFrame):
    if not PLOTLY_AVAILABLE or uni.empty:
        return None
    vc = uni["security_type"].value_counts().head(12)
    fig = go.Figure(go.Bar(x=vc.index.tolist(), y=vc.values.tolist(), marker_color="#8b5cf6"))
    fig.update_layout(
        title="Wertpapiertyp-Verteilung (geladenes Universum)",
        yaxis_title="Einträge",
        height=320,
        template="plotly_dark",
        margin=dict(l=30, r=20, t=45, b=40),
    )
    return fig


def build_plotly_candlestick_fallback(
    df: pd.DataFrame,
    title: str,
    chart_type: str = "candlestick",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_ema200: bool = False,
):
    if not PLOTLY_AVAILABLE or df.empty:
        return None
    fig = go.Figure()
    if chart_type == "line":
        fig.add_trace(go.Scatter(x=df["date"], y=df["close"], name="Close", mode="lines", line=dict(color="#38bdf8")))
    else:
        fig.add_trace(go.Candlestick(
            x=df["date"], open=df["open"], high=df["high"], low=df["low"], close=df["close"], name="OHLC"
        ))
    if show_ema20 and "ema20" in df:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ema20"], name="EMA20", line=dict(width=1.2, color="#f59e0b")))
    if show_ema50 and "ema50" in df:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ema50"], name="EMA50", line=dict(width=1.2, color="#a855f7")))
    if show_ema200 and "ema200" in df:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ema200"], name="EMA200", line=dict(width=1.2, color="#e11d48")))
    fig.update_layout(title=title, xaxis_rangeslider_visible=False, height=460, template="plotly_dark")
    return fig
