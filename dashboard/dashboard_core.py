"""dashboard_core.py / dashboard_core_v2_1.py – Reine Daten-, Formatierungs-, Chart- & Live-Quote-Logik (MVP v2.1).

Strikt getrennt von Streamlit (UI liegt in trade_dashboard_app_v2_1.py), damit alle
Funktionen lokal per pytest / Python importiert und unit-getestet werden koennen.
Nach Uebernahme ins Repo kann diese Datei einfach als `dashboard_core.py` gespeichert werden.

Prinzipien:
- Keine gefaelschten Kurse: load_prices_for_ticker() liefert bei fehlender Kursquelle
  ein leeres DataFrame mit Grundcode 'missing_price'.
- Live-Kurse (v2.1): Finnhub REST /quote (US) + Sparcero last-prices per ISIN+MIC (EU).
  API-Keys werden ausschliesslich aus FINNHUB_API_KEY und SPARCERO_API_KEY gelesen,
  niemals hardcoded, niemals geloggt und in Fehlermeldungen geschwaerzt.
- Sparcero-Endpoint (verifiziert 26.12.2026 aus offizieller Doku
  https://sparcero.com/apis/eu-uk-exchanges): Basis https://mifid.sparcero.com/api/1.0,
  GET cgi/last-prices/?pairs=MIC:ISIN&api_key=... (bis 500 Paare), Antwort
  verschachtelt ISIN -> MIC -> Waehrung -> {p: Preis, t: Zeitstempel}.
  Der Key steht laut Doku als Query-Parameter in der URL: nur serverseitig
  verwenden, niemals loggen/anzeigen; Fehlermeldungen schwaerzen ihn.
  SPARCERO_BASE_URL kann die Basis ueberschreiben; leer = api_endpoint_unconfigured.
- Grundcode-Formatter liest metric_definitions_v1_2.yaml (Fallback: v1 + v1.1 Addendum),
  inkl. eingebautem Fallback fuer alle Grundcodes.
- Attribution: "Data by Sparcero" fuer EU-Live-Kurse, TradingView attributionLogo: true
  fuer Lightweight Charts (Apache-2.0-Bedingung).
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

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
# Konstanten & eingebaute Fallbacks (v1.0 / v1.1 / v1.2 + v2.1 Live)
# ============================================================
SCHEMA_VERSION = "2.1.0"
DEFAULT_FORMULA_VERSION = "v1.2"

# Empfehlung fuer Produktivbetrieb: exaktes v5.x-Bundle lokal unter static/ ablegen.
LWC_CDN_URL = "https://unpkg.com/lightweight-charts@5.0.0/dist/lightweight-charts.standalone.production.js"

# Live-Quote Konstanten (Keys NUR in Env-Vars!)
ENV_FINNHUB_API_KEY = "FINNHUB_API_KEY"
ENV_FINNHUB_BASE_URL = "FINNHUB_BASE_URL"
ENV_SPARCERO_API_KEY = "SPARCERO_API_KEY"
ENV_SPARCERO_BASE_URL = "SPARCERO_BASE_URL"
ENV_SPARCERO_LAST_PRICES_PATH = "SPARCERO_LAST_PRICES_PATH"
ENV_SPARCERO_AUTH_HEADER = "SPARCERO_AUTH_HEADER"
ENV_SPARCERO_AUTH_SCHEME = "SPARCERO_AUTH_SCHEME"
ENV_SPARCERO_PARAM_ISIN = "SPARCERO_PARAM_ISIN"
ENV_SPARCERO_PARAM_MIC = "SPARCERO_PARAM_MIC"
ENV_SPARCERO_USE_POST = "SPARCERO_USE_POST"
ENV_LIVE_TTL_US = "LIVE_QUOTE_TTL_US_SEC"
ENV_LIVE_TTL_EU = "LIVE_QUOTE_TTL_EU_SEC"
ENV_LIVE_TTL_ERROR = "LIVE_QUOTE_ERROR_TTL_SEC"

FINNHUB_DEFAULT_BASE_URL = "https://finnhub.io/api/v1"
FINNHUB_ATTRIBUTION = "Data by Finnhub"
SPARCERO_ATTRIBUTION = "Data by Sparcero"
SPARCERO_DEFAULT_BASE_URL = "https://mifid.sparcero.com/api/1.0"
SPARCERO_DEFAULT_LAST_PRICES_PATH = "cgi/last-prices/"
EU_DELAY_MINUTES = 15
EU_DELAY_NOTICE_DE = "EU: 15 Min. verzögert"
US_DELAY_NOTICE_DE = "US: Echtzeit / API-Zeitstempel"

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

# Banken-/Versicherungs-/REIT-Ausschluesse (identisch zu metric_definitions)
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

ANCHOR_SECTOR_PROFILE_HINTS: Dict[str, str] = {
    "JPM": "bank",
    "CFR": "bank",
    "IBOC": "bank",
    "FRBA": "bank",
    "BRK.B": "insurance",
    "UNH": "health_insurer",
}

# Grundcodes: 27 (v1.0) + 3 (v1.1) + 12 (v2.1 live_market)
DEFAULT_REASON_CODES: Dict[str, Dict[str, str]] = {
    "ok": {"label_de": "OK", "ui_display": "", "severity": "ok", "category": "status", "description": "Wert plausibel und vollstaendig berechnet."},
    "missing_cik": {"label_de": "Ohne CIK", "ui_display": "n.v.", "severity": "warn", "category": "master_data", "description": "Kein SEC-CIK zugeordnet (z. B. Nicht-US-Titel oder FDIC-Bank ohne Holding)."},
    "no_filing": {"label_de": "Kein Filing", "ui_display": "n.v.", "severity": "warn", "category": "source", "description": "Kein passendes XBRL-Filing (10-K/10-Q/20-F/40-F) vorhanden."},
    "missing_tag": {"label_de": "Tag fehlt", "ui_display": "n.v.", "severity": "info", "category": "mapping", "description": "Keines der priorisierten XBRL-Tags im Filing gefunden."},
    "missing_period": {"label_de": "Periode fehlt", "ui_display": "n.v.", "severity": "warn", "category": "period", "description": "Kein gueltiger Periodenkontext im erlaubten Tagesfenster."},
    "missing_input": {"label_de": "Eingangswert fehlt", "ui_display": "n.v.", "severity": "info", "category": "calc", "description": "Mindestens ein benoetigter Bestandteil der Formel fehlt."},
    "missing_price": {"label_de": "Kurs fehlt", "ui_display": "n.v.", "severity": "warn", "category": "market", "description": "Kein Schlusskurs fuer den Stichtag vorhanden (EOD-Kursquelle noch nicht angebunden)."},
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
    # v2.1 Live-Quote Grundcodes (Finnhub / Sparcero)
    "api_key_missing": {"label_de": "API-Key fehlt", "ui_display": "KEY?", "severity": "warn", "category": "live_market", "description": "Umgebungsvariable FINNHUB_API_KEY oder SPARCERO_API_KEY ist nicht gesetzt."},
    "api_endpoint_unconfigured": {"label_de": "Endpoint nicht konfiguriert", "ui_display": "CFG?", "severity": "warn", "category": "live_market", "description": "SPARCERO_BASE_URL ist leer. Aus Sicherheitsgruenden wird der API-Key niemals an eine geratene URL gesendet."},
    "api_rate_limit": {"label_de": "Rate-Limit (429)", "ui_display": "429", "severity": "warn", "category": "live_market", "description": "API-Rate-Limit erreicht; bei vorhandenem Cache wird der letzte Stand als ALT ausgeliefert."},
    "api_auth_error": {"label_de": "Auth-Fehler (401/403)", "ui_display": "AUTH!", "severity": "error", "category": "live_market", "description": "API-Key ungueltig, abgelaufen oder ohne Berechtigung fuer diesen Markt."},
    "api_timeout": {"label_de": "API-Timeout", "ui_display": "TIME", "severity": "warn", "category": "live_market", "description": "Zeitueberschreitung beim Live-Quote-Abruf."},
    "api_network_error": {"label_de": "Netzwerkfehler", "ui_display": "NET!", "severity": "warn", "category": "live_market", "description": "Keine Verbindung zum Live-Anbieter oder TLS-/DNS-Fehler."},
    "api_http_error": {"label_de": "HTTP-Fehler", "ui_display": "HTTP!", "severity": "error", "category": "live_market", "description": "Unerwarteter HTTP-Statuscode vom Live-Anbieter (z. B. 404/5xx)."},
    "api_parse_error": {"label_de": "Antwortformat ungueltig", "ui_display": "JSON!", "severity": "error", "category": "live_market", "description": "Antwort des Live-Anbieters konnte nicht als erwartetes Quote-JSON gelesen werden."},
    "quote_not_found": {"label_de": "Kein Live-Kurs", "ui_display": "n.v.", "severity": "warn", "category": "live_market", "description": "Anbieter meldet keinen gueltigen Live-Kurs (z. B. Finnhub c=0/t=0 oder leere Sparcero-Antwort)."},
    "invalid_identifier": {"label_de": "ISIN/MIC ungueltig", "ui_display": "ID?", "severity": "warn", "category": "live_market", "description": "Fuer Sparcero EU-Abruf fehlen gueltige ISO-6166-ISIN oder 4-stelliger MIC."},
    "stale_live_quote": {"label_de": "Live-Kurs veraltet", "ui_display": "ALT", "severity": "warn", "category": "live_market", "description": "Frischer Abruf fehlgeschlagen; zeige letzten gueltigen Cache-Stand."},
    "unsupported_region_provider": {"label_de": "Kein Live-Anbieter", "ui_display": "n.v.", "severity": "info", "category": "live_market", "description": "Kein Live-Anbieter fuer diese Region/Identifikatoren zugeordnet."},
}

LIVE_MARKET_REASON_CODES = {
    k: v for k, v in DEFAULT_REASON_CODES.items() if v.get("category") == "live_market"
}

SEVERITY_COLORS: Dict[str, Tuple[str, str]] = {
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
# Sicherheits-Helfer (Key-Redaktion & URL-Pruefung)
# ============================================================
def _redact_secret(text: str, secret: str) -> str:
    msg = str(text or "")
    if secret and len(secret) >= 4:
        msg = msg.replace(secret, "***REDACTED***")
        encoded = urllib.parse.quote(secret, safe="")
        if encoded and encoded != secret:
            msg = msg.replace(encoded, "***REDACTED***")
    msg = re.sub(r"(?i)(token|api_?key|apikey)=([^&\s]+)", r"\1=***REDACTED***", msg)
    return msg


def _is_allowed_url_scheme(url: str) -> bool:
    """Erlaubt HTTPS generell sowie HTTP ausschliesslich fuer localhost/127.0.0.1 (Mock-Tests)."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https":
        return bool(host)
    if scheme == "http" and host in ("127.0.0.1", "localhost"):
        return True
    return False


def _env_int(name: str, default: int, min_val: int = 0, max_val: int = 86400) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return max(min_val, min(max_val, val))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "ja", "on")


def _utc_now_iso(ts: Optional[float] = None) -> str:
    dt = datetime.fromtimestamp(time.time() if ts is None else ts, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_any_timestamp_to_utc_iso(raw_ts: Any) -> Optional[str]:
    if raw_ts is None or (isinstance(raw_ts, float) and math.isnan(raw_ts)):
        return None
    if isinstance(raw_ts, (int, float)):
        val = float(raw_ts)
        if val <= 0:
            return None
        if val > 1e12:
            val /= 1000.0
        try:
            dt = datetime.fromtimestamp(val, tz=timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OSError, OverflowError, ValueError):
            return None
    s = str(raw_ts).strip()
    if not s:
        return None
    if re.match(r"^\d+(\.\d+)?$", s):
        return _parse_any_timestamp_to_utc_iso(float(s))
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return s


# ============================================================
# Live-Quote Schema, Konfiguration & TTL-Cache (MVP v2.1)
# ============================================================
@dataclass
class LiveQuote:
    provider: str = ""
    symbol_key: str = ""
    ticker: str = ""
    isin: str = ""
    mic: str = ""
    region_group: str = ""
    price: Optional[float] = None
    prev_close: Optional[float] = None
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None  # Dezimalbruch (z. B. 0.0152 = +1,52 %)
    currency: str = ""
    currency_raw: str = ""
    is_subcurrency_scaled: bool = False
    quote_timestamp_utc: Optional[str] = None
    fetched_at_utc: str = ""
    delay_minutes: int = 0
    delay_notice_de: str = ""
    attribution: str = ""
    source_endpoint: str = ""
    reason_code: str = "quote_not_found"
    error_detail: str = ""
    from_cache: bool = False
    cache_age_sec: float = 0.0
    is_stale_cache: bool = False
    is_mock: bool = False
    data_origin: str = "ERROR"  # LIVE_API | CACHE_TTL | CACHE_STALE_FALLBACK | SYNTHETISCH_MOCK | ERROR

    @property
    def is_valid(self) -> bool:
        return self.price is not None and math.isfinite(self.price) and self.price > 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def copy(self, **updates: Any) -> "LiveQuote":
        d = asdict(self)
        d.update(updates)
        return LiveQuote(**d)


@dataclass
class FinnhubConfig:
    base_url: str = FINNHUB_DEFAULT_BASE_URL
    timeout_sec: float = 8.0
    env_key_name: str = ENV_FINNHUB_API_KEY
    api_key_override: Optional[str] = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> "FinnhubConfig":
        base = os.environ.get(ENV_FINNHUB_BASE_URL, FINNHUB_DEFAULT_BASE_URL).strip()
        return cls(base_url=base.rstrip("/") or FINNHUB_DEFAULT_BASE_URL)

    def resolve_api_key(self) -> str:
        if self.api_key_override is not None:
            return self.api_key_override.strip()
        return os.environ.get(self.env_key_name, "").strip()


@dataclass
class SparceroConfig:
    """Konfiguration fuer Sparcero last-prices (EU, ISIN+MIC).

    Default ist die verifizierte offizielle Basis-URL (siehe Modulkopf).
    SPARCERO_BASE_URL ueberschreibt sie; leer schaltet den Abruf ehrlich
    mit api_endpoint_unconfigured ab. Auth-Header-Felder bleiben nur aus
    Kompatibilitaet bestehen: Die Doku erwartet api_key als Query-Parameter.
    """
    base_url: str = SPARCERO_DEFAULT_BASE_URL
    last_prices_path: str = SPARCERO_DEFAULT_LAST_PRICES_PATH
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"  # leer lassen fuer rohen Header (z. B. X-API-Key: <key>)
    param_isin: str = "isin"
    param_mic: str = "mic"
    use_post: bool = False
    timeout_sec: float = 10.0
    change_pct_is_percent_points: bool = True
    env_key_name: str = ENV_SPARCERO_API_KEY
    api_key_override: Optional[str] = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> "SparceroConfig":
        return cls(
            base_url=os.environ.get(ENV_SPARCERO_BASE_URL, SPARCERO_DEFAULT_BASE_URL).strip().rstrip("/"),
            last_prices_path=os.environ.get(ENV_SPARCERO_LAST_PRICES_PATH, SPARCERO_DEFAULT_LAST_PRICES_PATH).strip().lstrip("/"),
            auth_header=os.environ.get(ENV_SPARCERO_AUTH_HEADER, "Authorization").strip(),
            auth_scheme=os.environ.get(ENV_SPARCERO_AUTH_SCHEME, "Bearer").strip(),
            param_isin=os.environ.get(ENV_SPARCERO_PARAM_ISIN, "isin").strip() or "isin",
            param_mic=os.environ.get(ENV_SPARCERO_PARAM_MIC, "mic").strip() or "mic",
            use_post=_env_bool(ENV_SPARCERO_USE_POST, False),
        )

    def resolve_api_key(self) -> str:
        if self.api_key_override is not None:
            return self.api_key_override.strip()
        return os.environ.get(self.env_key_name, "").strip()

    @property
    def is_endpoint_configured(self) -> bool:
        return bool(self.base_url and self.last_prices_path)

    @property
    def full_last_prices_url(self) -> str:
        if not self.is_endpoint_configured:
            return ""
        return f"{self.base_url.rstrip('/')}/{self.last_prices_path.lstrip('/')}"


class QuoteCache:
    """Thread-sicherer In-Memory-TTL-Cache mit Stale-Fallback und Negativ-Caching."""

    def __init__(
        self,
        max_entries: int = 500,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._max_entries = max(10, int(max_entries))
        self._clock = clock
        self._lock = threading.RLock()
        self._store: Dict[str, Tuple[float, float, LiveQuote]] = {}
        self._last_good: Dict[str, Tuple[float, LiveQuote]] = {}
        self._hits = 0
        self._misses = 0
        self._stale_serves = 0

    def get(self, key: str) -> Optional[LiveQuote]:
        now = self._clock()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self._misses += 1
                return None
            stored_at, ttl, quote = item
            age = max(0.0, now - stored_at)
            if age <= ttl:
                self._hits += 1
                return quote.copy(
                    from_cache=True,
                    cache_age_sec=round(age, 1),
                    is_stale_cache=quote.is_stale_cache,
                    data_origin="SYNTHETISCH_MOCK" if quote.is_mock else (quote.data_origin if quote.is_stale_cache else ("CACHE_TTL" if quote.is_valid else "ERROR")),
                )
            self._misses += 1
            return None

    def get_last_good(self, key: str) -> Optional[LiveQuote]:
        now = self._clock()
        with self._lock:
            item = self._last_good.get(key)
            if item is None:
                return None
            stored_at, quote = item
            age = max(0.0, now - stored_at)
            self._stale_serves += 1
            return quote.copy(
                from_cache=True,
                cache_age_sec=round(age, 1),
                is_stale_cache=True,
                data_origin="SYNTHETISCH_MOCK" if quote.is_mock else "CACHE_STALE_FALLBACK",
            )

    def set(self, key: str, quote: LiveQuote, ttl_sec: float) -> None:
        now = self._clock()
        with self._lock:
            if len(self._store) >= self._max_entries and key not in self._store:
                oldest_key = min(self._store.items(), key=lambda kv: kv[1][0])[0]
                self._store.pop(oldest_key, None)
            self._store[key] = (now, max(0.0, float(ttl_sec)), quote.copy())
            if quote.is_valid and not quote.is_stale_cache:
                if len(self._last_good) >= self._max_entries and key not in self._last_good:
                    oldest_g = min(self._last_good.items(), key=lambda kv: kv[1][0])[0]
                    self._last_good.pop(oldest_g, None)
                self._last_good[key] = (now, quote.copy())

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._last_good.clear()
            self._hits = 0
            self._misses = 0
            self._stale_serves = 0

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._store),
                "last_good_entries": len(self._last_good),
                "hits": self._hits,
                "misses": self._misses,
                "stale_serves": self._stale_serves,
            }


def _default_http_json_request(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    method: str = "GET",
    body_bytes: Optional[bytes] = None,
    timeout_sec: float = 8.0,
) -> Tuple[int, Any]:
    if not _is_allowed_url_scheme(url):
        raise ValueError("Nur HTTPS-URLs erlaubt (HTTP nur fuer localhost/127.0.0.1 in Tests).")
    req = urllib.request.Request(
        url=url,
        data=body_bytes,
        headers={"Accept": "application/json", "User-Agent": "TradeDashboard/2.1", **(headers or {})},
        method=method.upper(),
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        status = int(getattr(resp, "status", resp.getcode()))
        raw = resp.read().decode("utf-8", errors="replace")
        return status, json.loads(raw)


def _map_http_status_to_reason(code: int) -> str:
    if code in (401, 403):
        return "api_auth_error"
    if code == 429:
        return "api_rate_limit"
    if code == 404:
        return "quote_not_found"
    return "api_http_error"


def _is_transient_reason(rc: str) -> bool:
    return rc in ("api_rate_limit", "api_timeout", "api_network_error", "api_http_error")


def _safe_float_strict(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str) and val.strip() == "":
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _pick_first_present(d: Dict[str, Any], aliases: List[str]) -> Any:
    for k in aliases:
        if k in d and d[k] is not None and str(d[k]).strip() != "":
            return d[k]
    return None


def _finalize_change(
    price: Optional[float],
    prev_close: Optional[float],
    raw_change: Optional[float],
    raw_change_pct: Optional[float],
    pct_is_percent_points: bool = True,
) -> Tuple[Optional[float], Optional[float]]:
    ch = raw_change
    ch_pct = raw_change_pct
    if ch is None and price is not None and prev_close is not None:
        ch = round(price - prev_close, 6)
    if price is not None and prev_close is not None and prev_close > 0:
        ch_pct = (price - prev_close) / prev_close
    elif ch_pct is not None and pct_is_percent_points:
        ch_pct = ch_pct / 100.0
    return ch, ch_pct


def parse_finnhub_quote_payload(
    payload: Any,
    symbol: str,
    symbol_key: str,
    fetched_at_utc: str,
    currency: str = "USD",
) -> LiveQuote:
    sym = symbol.strip().upper()
    base = dict(
        provider="finnhub",
        symbol_key=symbol_key,
        ticker=sym,
        region_group="US",
        currency=currency,
        currency_raw=currency,
        fetched_at_utc=fetched_at_utc,
        delay_minutes=0,
        delay_notice_de=US_DELAY_NOTICE_DE,
        attribution=FINNHUB_ATTRIBUTION,
        source_endpoint=f"{FINNHUB_DEFAULT_BASE_URL}/quote",
    )
    if not isinstance(payload, dict):
        return LiveQuote(**base, reason_code="api_parse_error", error_detail="Unerwartetes JSON-Format (kein Objekt).")

    c = _safe_float_strict(payload.get("c"))
    d = _safe_float_strict(payload.get("d"))
    dp = _safe_float_strict(payload.get("dp"))
    h = _safe_float_strict(payload.get("h"))
    l = _safe_float_strict(payload.get("l"))
    o = _safe_float_strict(payload.get("o"))
    pc = _safe_float_strict(payload.get("pc"))
    t_raw = payload.get("t")
    q_ts = _parse_any_timestamp_to_utc_iso(t_raw)

    if c is None or c <= 0 or ((pc is None or pc <= 0) and q_ts is None):
        return LiveQuote(
            **base,
            reason_code="quote_not_found",
            error_detail=f"Finnhub lieferte keinen gueltigen Kurs fuer {sym} (c={c}, t={t_raw}).",
        )

    ch, ch_pct = _finalize_change(c, pc, d, dp, pct_is_percent_points=True)
    return LiveQuote(
        **base,
        price=c,
        prev_close=pc if (pc is not None and pc > 0) else None,
        open_price=o if (o is not None and o > 0) else None,
        high_price=h if (h is not None and h > 0) else None,
        low_price=l if (l is not None and l > 0) else None,
        change=ch,
        change_pct=ch_pct,
        quote_timestamp_utc=q_ts,
        reason_code="ok",
        data_origin="LIVE_API",
    )


def parse_sparcero_last_price_payload(
    payload: Any,
    isin: str,
    mic: str,
    ticker: str,
    region_group: str,
    symbol_key: str,
    fetched_at_utc: str,
    currency_hint: str = "",
    pct_is_percent_points: bool = True,
    source_endpoint: str = "sparcero:last-prices",
) -> LiveQuote:
    isin_u = (isin or "").strip().upper()
    mic_u = (mic or "").strip().upper()
    base = dict(
        provider="sparcero",
        symbol_key=symbol_key,
        ticker=(ticker or "").strip().upper(),
        isin=isin_u,
        mic=mic_u,
        region_group=region_group or "EU",
        fetched_at_utc=fetched_at_utc,
        delay_minutes=EU_DELAY_MINUTES,
        delay_notice_de=EU_DELAY_NOTICE_DE,
        attribution=SPARCERO_ATTRIBUTION,
        source_endpoint=source_endpoint,
    )

    records: List[Dict[str, Any]] = []
    if isinstance(payload, dict) and isinstance(payload.get(isin_u), dict):
        # Offizielles Format: {ISIN: {MIC: {CCY: {"p": Preis, "t": Zeit}}}}
        by_mic = payload[isin_u]
        by_ccy = by_mic.get(mic_u)
        if not isinstance(by_ccy, dict) or not by_ccy:
            return LiveQuote(**base, reason_code="quote_not_found", error_detail=f"Sparcero lieferte keinen Kurs fuer {isin_u}/{mic_u}.")
        ccy = (currency_hint or "").strip().upper()
        if ccy not in by_ccy:
            ccy = sorted(by_ccy.keys())[0]
        leaf = by_ccy.get(ccy) or {}
        if not isinstance(leaf, dict):
            return LiveQuote(**base, reason_code="api_parse_error", error_detail="Unerwartetes Sparcero-JSON-Format (Waehrungsebene).")
        records = [{"isin": isin_u, "mic": mic_u, "price": leaf.get("p"), "currency": ccy, "timestamp": leaf.get("t")}]
    elif isinstance(payload, list):
        records = [x for x in payload if isinstance(x, dict)]
    elif isinstance(payload, dict):
        for container_key in ("data", "results", "prices", "items", "quotes", "last_prices"):
            if container_key in payload:
                inner = payload[container_key]
                if isinstance(inner, list):
                    records = [x for x in inner if isinstance(x, dict)]
                    break
                if isinstance(inner, dict):
                    records = [inner]
                    break
        if not records and _pick_first_present(payload, ["price", "last_price", "lastPrice", "last", "close", "c"]) is not None:
            records = [payload]
        elif not records and any(k in payload for k in ("data", "results", "prices", "items", "quotes", "last_prices")):
            return LiveQuote(**base, reason_code="quote_not_found", error_detail=f"Sparcero lieferte leere Trefferliste fuer {isin_u}/{mic_u}.")
        elif not records:
            return LiveQuote(**base, reason_code="api_parse_error", error_detail="Sparcero-JSON enthielt kein bekanntes Preisfeld (Feld-Mapping pruefen).")
    else:
        return LiveQuote(**base, reason_code="api_parse_error", error_detail="Unerwartetes Sparcero-JSON-Format.")

    if not records:
        return LiveQuote(**base, reason_code="quote_not_found", error_detail=f"Kein Datensatz fuer {isin_u}/{mic_u}.")

    chosen: Optional[Dict[str, Any]] = None
    for rec in records:
        r_isin = str(_pick_first_present(rec, ["isin", "ISIN"]) or "").strip().upper()
        r_mic = str(_pick_first_present(rec, ["mic", "MIC", "exchange_mic", "market"]) or "").strip().upper()
        if r_isin == isin_u and r_mic == mic_u:
            chosen = rec
            break
    if chosen is None:
        for rec in records:
            r_isin = str(_pick_first_present(rec, ["isin", "ISIN"]) or "").strip().upper()
            if r_isin == isin_u:
                chosen = rec
                break
    if chosen is None:
        chosen = records[0]

    raw_price = _safe_float_strict(_pick_first_present(chosen, ["price", "last_price", "lastPrice", "last", "close", "c"]))
    if raw_price is None or raw_price <= 0:
        return LiveQuote(**base, reason_code="quote_not_found", error_detail=f"Sparcero meldete keinen positiven Preis fuer {isin_u}/{mic_u}.")

    raw_prev = _safe_float_strict(_pick_first_present(chosen, ["previous_close", "previousClose", "prev_close", "prevClose", "close_prev", "pc"]))
    raw_open = _safe_float_strict(_pick_first_present(chosen, ["open", "open_price", "openPrice", "o"]))
    raw_high = _safe_float_strict(_pick_first_present(chosen, ["high", "high_price", "highPrice", "h"]))
    raw_low = _safe_float_strict(_pick_first_present(chosen, ["low", "low_price", "lowPrice", "l"]))
    raw_ch = _safe_float_strict(_pick_first_present(chosen, ["change", "abs_change", "price_change", "d"]))
    raw_ch_pct = _safe_float_strict(_pick_first_present(chosen, ["change_pct", "changePercent", "change_percent", "pct_change", "dp"]))
    raw_curr = str(_pick_first_present(chosen, ["currency", "ccy", "curr"]) or currency_hint or "").strip()
    raw_ts = _pick_first_present(chosen, ["timestamp", "quote_time", "quoteTime", "as_of", "asOf", "datetime", "updated_at", "time", "date", "t"])

    norm_curr, scale, is_sub = detect_subcurrency(raw_curr)
    if is_sub:
        raw_price *= scale
        raw_prev = raw_prev * scale if raw_prev is not None else None
        raw_open = raw_open * scale if raw_open is not None else None
        raw_high = raw_high * scale if raw_high is not None else None
        raw_low = raw_low * scale if raw_low is not None else None
        raw_ch = raw_ch * scale if raw_ch is not None else None

    ch, ch_pct = _finalize_change(raw_price, raw_prev, raw_ch, raw_ch_pct, pct_is_percent_points=pct_is_percent_points)
    return LiveQuote(
        **base,
        price=raw_price,
        prev_close=raw_prev if (raw_prev is not None and raw_prev > 0) else None,
        open_price=raw_open if (raw_open is not None and raw_open > 0) else None,
        high_price=raw_high if (raw_high is not None and raw_high > 0) else None,
        low_price=raw_low if (raw_low is not None and raw_low > 0) else None,
        change=ch,
        change_pct=ch_pct,
        currency=norm_curr,
        currency_raw=raw_curr,
        is_subcurrency_scaled=is_sub,
        quote_timestamp_utc=_parse_any_timestamp_to_utc_iso(raw_ts),
        reason_code="ok",
        data_origin="LIVE_API",
    )


class FinnhubClient:
    """Client fuer Finnhub REST /quote (US-Aktien/ETFs)."""

    def __init__(
        self,
        config: Optional[FinnhubConfig] = None,
        http_fn: Callable[..., Tuple[int, Any]] = _default_http_json_request,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config or FinnhubConfig.from_env()
        self._http_fn = http_fn
        self._clock = clock

    def fetch_quote(self, symbol: str, currency_hint: str = "USD") -> LiveQuote:
        sym = (symbol or "").strip().upper()
        sym_key = f"US:{sym}"
        now_iso = _utc_now_iso(self._clock())
        base_err = dict(
            provider="finnhub",
            symbol_key=sym_key,
            ticker=sym,
            region_group="US",
            currency=currency_hint or "USD",
            fetched_at_utc=now_iso,
            delay_minutes=0,
            delay_notice_de=US_DELAY_NOTICE_DE,
            attribution=FINNHUB_ATTRIBUTION,
            source_endpoint=f"{self.config.base_url.rstrip('/')}/quote",
            data_origin="ERROR",
        )
        if not sym:
            return LiveQuote(**base_err, reason_code="invalid_identifier", error_detail="US-Ticker ist leer.")

        api_key = self.config.resolve_api_key()
        if not api_key:
            return LiveQuote(
                **base_err,
                reason_code="api_key_missing",
                error_detail=f"Umgebungsvariable {self.config.env_key_name} nicht gesetzt.",
            )

        url = f"{self.config.base_url.rstrip('/')}/quote?{urllib.parse.urlencode({'symbol': sym})}"
        headers = {"X-Finnhub-Token": api_key}
        try:
            status, payload = self._http_fn(url=url, headers=headers, method="GET", timeout_sec=self.config.timeout_sec)
        except urllib.error.HTTPError as exc:
            rc = _map_http_status_to_reason(int(exc.code))
            return LiveQuote(**base_err, reason_code=rc, error_detail=_redact_secret(f"Finnhub HTTP {exc.code}", api_key))
        except (TimeoutError, urllib.error.URLError) as exc:
            is_to = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()
            rc = "api_timeout" if is_to else "api_network_error"
            return LiveQuote(**base_err, reason_code=rc, error_detail=_redact_secret(str(exc), api_key))
        except json.JSONDecodeError as exc:
            return LiveQuote(**base_err, reason_code="api_parse_error", error_detail=_redact_secret(f"Ungueltiges JSON: {exc}", api_key))
        except Exception as exc:
            return LiveQuote(**base_err, reason_code="api_network_error", error_detail=_redact_secret(str(exc), api_key))

        if status != 200:
            return LiveQuote(**base_err, reason_code=_map_http_status_to_reason(status), error_detail=f"Finnhub HTTP {status}")

        q = parse_finnhub_quote_payload(payload, sym, sym_key, now_iso, currency=currency_hint or "USD")
        return q.copy(source_endpoint=f"{self.config.base_url.rstrip('/')}/quote")


class SparceroClient:
    """Client fuer Sparcero last-prices (EU/EEA/UK/CH per ISIN + MIC)."""

    def __init__(
        self,
        config: Optional[SparceroConfig] = None,
        http_fn: Callable[..., Tuple[int, Any]] = _default_http_json_request,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config or SparceroConfig.from_env()
        self._http_fn = http_fn
        self._clock = clock

    def fetch_last_price(
        self,
        isin: str,
        mic: str,
        ticker: str = "",
        region_group: str = "EU",
        currency_hint: str = "",
    ) -> LiveQuote:
        isin_u = (isin or "").strip().upper()
        mic_u = (mic or "").strip().upper()
        sym_key = f"EU:{isin_u}:{mic_u}"
        now_iso = _utc_now_iso(self._clock())
        ep_display = self.config.full_last_prices_url or "sparcero:last-prices (SPARCERO_BASE_URL leer)"
        base_err = dict(
            provider="sparcero",
            symbol_key=sym_key,
            ticker=(ticker or "").strip().upper(),
            isin=isin_u,
            mic=mic_u,
            region_group=region_group or "EU",
            currency=currency_hint,
            fetched_at_utc=now_iso,
            delay_minutes=EU_DELAY_MINUTES,
            delay_notice_de=EU_DELAY_NOTICE_DE,
            attribution=SPARCERO_ATTRIBUTION,
            source_endpoint=ep_display,
            data_origin="ERROR",
        )
        if not validate_isin(isin_u) or not re.match(r"^[A-Z0-9]{4}$", mic_u):
            return LiveQuote(
                **base_err,
                reason_code="invalid_identifier",
                error_detail=f"Ungueltige ISIN/MIC fuer Sparcero (isin={isin_u or '(leer)'}, mic={mic_u or '(leer)'}).",
            )

        api_key = self.config.resolve_api_key()
        if not api_key:
            return LiveQuote(
                **base_err,
                reason_code="api_key_missing",
                error_detail=f"Umgebungsvariable {self.config.env_key_name} nicht gesetzt.",
            )

        if not self.config.is_endpoint_configured:
            return LiveQuote(
                **base_err,
                reason_code="api_endpoint_unconfigured",
                error_detail=(
                    f"Umgebungsvariable {ENV_SPARCERO_BASE_URL} nicht gesetzt "
                    "(Sicherheit: API-Key wird nicht an unbestaetigte URL gesendet)."
                ),
            )

        base_url = self.config.full_last_prices_url
        # Dokumentiert: GET .../cgi/last-prices/?pairs=MIC:ISIN&api_key=...
        # Key nur in dieser Request-URL an die konfigurierte Basis, nie in
        # source_endpoint/Fehlermeldungen (dort greift _redact_secret).
        query = urllib.parse.urlencode({"pairs": f"{mic_u}:{isin_u}", "api_key": api_key})
        url = f"{base_url}?{query}"
        try:
            status, payload = self._http_fn(url=url, headers={}, method="GET", timeout_sec=self.config.timeout_sec)
        except urllib.error.HTTPError as exc:
            rc = _map_http_status_to_reason(int(exc.code))
            return LiveQuote(**base_err, reason_code=rc, error_detail=_redact_secret(f"Sparcero HTTP {exc.code}", api_key))
        except (TimeoutError, urllib.error.URLError) as exc:
            is_to = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()
            rc = "api_timeout" if is_to else "api_network_error"
            return LiveQuote(**base_err, reason_code=rc, error_detail=_redact_secret(str(exc), api_key))
        except json.JSONDecodeError as exc:
            return LiveQuote(**base_err, reason_code="api_parse_error", error_detail=_redact_secret(f"Ungueltiges JSON: {exc}", api_key))
        except Exception as exc:
            return LiveQuote(**base_err, reason_code="api_network_error", error_detail=_redact_secret(str(exc), api_key))

        if status != 200:
            return LiveQuote(**base_err, reason_code=_map_http_status_to_reason(status), error_detail=f"Sparcero HTTP {status}")

        return parse_sparcero_last_price_payload(
            payload=payload,
            isin=isin_u,
            mic=mic_u,
            ticker=ticker,
            region_group=region_group,
            symbol_key=sym_key,
            fetched_at_utc=now_iso,
            currency_hint=currency_hint,
            pct_is_percent_points=self.config.change_pct_is_percent_points,
            source_endpoint=ep_display,
        )


def build_mock_live_quote(
    ticker: str = "",
    isin: str = "",
    mic: str = "",
    region_group: str = "US",
    currency_hint: str = "",
    clock: Callable[[], float] = time.time,
) -> LiveQuote:
    """Erzeugt deterministische SYNTHETISCH_MOCK-Quotes NUR fuer UI-/Unit-Tests (nie echte Kurse!)."""
    now_ts = clock()
    reg = (region_group or ("EU" if isin and mic else "US")).upper()
    seed_src = f"{reg}:{ticker}:{isin}:{mic}"
    digest = hashlib.sha256(seed_src.encode("utf-8")).digest()
    base_p = 40.0 + (digest[0] / 255.0) * 260.0
    delta_pct = ((digest[1] / 255.0) - 0.48) * 0.06
    price = round(base_p, 2)
    prev_close = round(price / (1.0 + delta_pct), 2)
    change = round(price - prev_close, 2)
    actual_pct = (price - prev_close) / prev_close if prev_close > 0 else 0.0
    is_eu = reg != "US"
    q_ts = _utc_now_iso(now_ts - (EU_DELAY_MINUTES * 60 if is_eu else 0))
    return LiveQuote(
        provider="sparcero" if is_eu else "finnhub",
        symbol_key=f"EU:{isin.upper()}:{mic.upper()}" if is_eu else f"US:{ticker.upper()}",
        ticker=(ticker or "").strip().upper(),
        isin=(isin or "").strip().upper(),
        mic=(mic or "").strip().upper(),
        region_group=reg,
        price=price,
        prev_close=prev_close,
        open_price=round((price + prev_close) / 2.0, 2),
        high_price=round(max(price, prev_close) * 1.012, 2),
        low_price=round(min(price, prev_close) * 0.988, 2),
        change=change,
        change_pct=actual_pct,
        currency=(currency_hint or ("EUR" if is_eu else "USD")).upper(),
        currency_raw=(currency_hint or ("EUR" if is_eu else "USD")).upper(),
        quote_timestamp_utc=q_ts,
        fetched_at_utc=_utc_now_iso(now_ts),
        delay_minutes=EU_DELAY_MINUTES if is_eu else 0,
        delay_notice_de=f"{EU_DELAY_NOTICE_DE} (MOCK)" if is_eu else f"{US_DELAY_NOTICE_DE} (MOCK)",
        attribution=f"{SPARCERO_ATTRIBUTION} (MOCK)" if is_eu else f"{FINNHUB_ATTRIBUTION} (MOCK)",
        source_endpoint="MOCK://SYNTHETISCH_TEST",
        reason_code="ok",
        error_detail="",
        from_cache=False,
        is_mock=True,
        data_origin="SYNTHETISCH_MOCK",
    )


class LiveQuoteService:
    """Routet US -> Finnhub und EU/UK/CH/EEA -> Sparcero, inkl. TTL-Cache & Stale-Fallback."""

    def __init__(
        self,
        finnhub_client: Optional[FinnhubClient] = None,
        sparcero_client: Optional[SparceroClient] = None,
        cache: Optional[QuoteCache] = None,
        ttl_us_sec: Optional[int] = None,
        ttl_eu_sec: Optional[int] = None,
        error_ttl_sec: Optional[int] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._clock = clock
        self.finnhub = finnhub_client or FinnhubClient(clock=clock)
        self.sparcero = sparcero_client or SparceroClient(clock=clock)
        self.cache = cache or QuoteCache(clock=clock)
        self.ttl_us_sec = _env_int(ENV_LIVE_TTL_US, 60) if ttl_us_sec is None else int(ttl_us_sec)
        self.ttl_eu_sec = _env_int(ENV_LIVE_TTL_EU, 300) if ttl_eu_sec is None else int(ttl_eu_sec)
        self.error_ttl_sec = _env_int(ENV_LIVE_TTL_ERROR, 30) if error_ttl_sec is None else int(error_ttl_sec)

    def provider_status(self) -> Dict[str, Any]:
        return {
            "finnhub_key_present": bool(self.finnhub.config.resolve_api_key()),
            "finnhub_base_url": self.finnhub.config.base_url,
            "sparcero_key_present": bool(self.sparcero.config.resolve_api_key()),
            "sparcero_endpoint_configured": self.sparcero.config.is_endpoint_configured,
            "sparcero_attribution": SPARCERO_ATTRIBUTION,
            "eu_delay_minutes": EU_DELAY_MINUTES,
            "ttl_us_sec": self.ttl_us_sec,
            "ttl_eu_sec": self.ttl_eu_sec,
            "error_ttl_sec": self.error_ttl_sec,
            "cache_stats": self.cache.stats(),
        }

    def route_provider(
        self,
        ticker: str = "",
        isin: str = "",
        mic: str = "",
        region_group: str = "",
        exchange: str = "",
    ) -> Tuple[str, str]:
        reg = (region_group or "").strip().upper()
        ex = (exchange or "").strip().upper()
        t = (ticker or "").strip().upper()
        isin_u = (isin or "").strip().upper()
        mic_u = (mic or "").strip().upper()

        if reg == "US" or ex in US_EXCHANGE_HINTS:
            return ("finnhub", f"US:{t}") if t else ("none", "US:")
        if reg in ("EU", "UK_NON_EU", "CH_NON_EU", "EEA_NON_EU"):
            return ("sparcero", f"EU:{isin_u}:{mic_u}")
        if isin_u and mic_u:
            return ("sparcero", f"EU:{isin_u}:{mic_u}")
        if t:
            return ("finnhub", f"US:{t}")
        return ("none", "")

    def get_quote(
        self,
        ticker: str = "",
        isin: str = "",
        mic: str = "",
        region_group: str = "",
        exchange: str = "",
        currency_hint: str = "",
        force_refresh: bool = False,
        mock_mode: bool = False,
    ) -> LiveQuote:
        provider, sym_key = self.route_provider(ticker, isin, mic, region_group, exchange)
        if mock_mode:
            mock_key = f"MOCK:{sym_key}"
            if not force_refresh:
                cached_m = self.cache.get(mock_key)
                if cached_m is not None:
                    return cached_m
            mq = build_mock_live_quote(ticker=ticker, isin=isin, mic=mic, region_group=region_group, currency_hint=currency_hint, clock=self._clock)
            self.cache.set(mock_key, mq, self.ttl_eu_sec if provider == "sparcero" else self.ttl_us_sec)
            return mq

        if provider == "none":
            return LiveQuote(
                provider="",
                symbol_key=sym_key,
                ticker=(ticker or "").strip().upper(),
                isin=(isin or "").strip().upper(),
                mic=(mic or "").strip().upper(),
                region_group=region_group,
                fetched_at_utc=_utc_now_iso(self._clock()),
                reason_code="unsupported_region_provider",
                error_detail="Kein Live-Anbieter fuer diese Kombination aus Region/Ticker/ISIN/MIC.",
                data_origin="ERROR",
            )

        if not force_refresh:
            cached = self.cache.get(sym_key)
            if cached is not None:
                return cached

        if provider == "finnhub":
            fresh = self.finnhub.fetch_quote(ticker, currency_hint=currency_hint or "USD")
            ttl = self.ttl_us_sec
        else:
            fresh = self.sparcero.fetch_last_price(
                isin=isin,
                mic=mic,
                ticker=ticker,
                region_group=region_group or "EU",
                currency_hint=currency_hint,
            )
            ttl = self.ttl_eu_sec

        if fresh.is_valid:
            self.cache.set(sym_key, fresh, ttl)
            return fresh

        if _is_transient_reason(fresh.reason_code):
            stale = self.cache.get_last_good(sym_key)
            if stale is not None:
                stale_err = stale.copy(
                    reason_code="stale_live_quote",
                    error_detail=f"Frischer Abruf fehlgeschlagen ({fresh.reason_code}): {fresh.error_detail}",
                )
                self.cache.set(sym_key, stale_err, self.error_ttl_sec)
                return stale_err

        self.cache.set(sym_key, fresh, self.error_ttl_sec)
        return fresh

    def fetch_quotes_batch(
        self,
        instruments: List[Dict[str, Any]],
        max_requests: int = 20,
        force_refresh: bool = False,
        mock_mode: bool = False,
    ) -> List[LiveQuote]:
        out: List[LiveQuote] = []
        for item in instruments[: max(0, int(max_requests))]:
            out.append(
                self.get_quote(
                    ticker=str(item.get("ticker") or ""),
                    isin=str(item.get("isin") or ""),
                    mic=str(item.get("mic") or ""),
                    region_group=str(item.get("region_group") or item.get("_region_group") or ""),
                    exchange=str(item.get("exchange") or ""),
                    currency_hint=str(item.get("currency") or item.get("_currency_norm") or ""),
                    force_refresh=force_refresh,
                    mock_mode=mock_mode,
                )
            )
        return out


def select_cockpit_candidates(
    uni: pd.DataFrame,
    scores_df: Optional[pd.DataFrame] = None,
    max_candidates: int = 8,
) -> List[Dict[str, Any]]:
    if scores_df is not None and not scores_df.empty and "total_score" in scores_df.columns:
        work = scores_df.copy()
        work["_score_num"] = pd.to_numeric(work["total_score"], errors="coerce")
        if "veto_active" in work.columns:
            work = work[~work["veto_active"].astype(str).str.lower().isin(["true", "1", "yes"])]
        work = work.dropna(subset=["_score_num"]).sort_values("_score_num", ascending=False).head(max_candidates)
        rows: List[Dict[str, Any]] = []
        for r in work.to_dict("records"):
            ticker = str(r.get("ticker") or "")
            isin = str(r.get("isin") or "")
            mic = str(r.get("mic") or "")
            region = str(r.get("region_group") or r.get("_region_group") or "")
            name = str(r.get("company_name") or ticker or isin)
            if not uni.empty and (not isin or not mic or not region):
                m = pd.DataFrame()
                if isin:
                    m = uni[uni["isin"].astype(str).str.upper() == isin.upper()]
                elif ticker:
                    m = uni[uni["ticker"].astype(str).str.upper() == ticker.upper()]
                if not m.empty:
                    u0 = m.iloc[0]
                    isin = isin or str(u0.get("isin") or "")
                    mic = mic or str(u0.get("mic") or "")
                    region = region or str(u0.get("_region_group") or "")
                    name = name or str(u0.get("company_name") or "")
            rows.append({
                "ticker": ticker,
                "company_name": name,
                "isin": isin,
                "mic": mic,
                "region_group": region,
                "currency": str(r.get("currency") or r.get("reporting_currency") or ""),
                "score_1_100": round(float(r["_score_num"]), 1),
                "source_label": "Scoring-Datei",
            })
        if rows:
            return rows

    out: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    if uni.empty:
        return out

    def _add_match(mask: pd.Series, note: str) -> None:
        if len(out) >= max_candidates:
            return
        sub = uni[mask]
        if sub.empty:
            return
        sub = sub.assign(
            _p=sub["is_primary_listing"].astype(str).str.lower().isin(["ja", "true", "1", "yes"]).astype(int),
            _t=sub["_has_ticker"].astype(int),
        ).sort_values(["_p", "_t"], ascending=False)
        r0 = sub.iloc[0]
        key = f"{r0.get('_region_group')}:{r0.get('ticker')}:{r0.get('isin')}:{r0.get('mic')}"
        if key in seen_keys:
            return
        seen_keys.add(key)
        out.append({
            "ticker": str(r0.get("ticker") or ""),
            "company_name": str(r0.get("company_name") or ""),
            "isin": str(r0.get("isin") or ""),
            "mic": str(r0.get("mic") or ""),
            "region_group": str(r0.get("_region_group") or ""),
            "currency": str(r0.get("_currency_norm") or r0.get("currency") or ""),
            "score_1_100": None,
            "source_label": note,
        })

    is_us = uni["_region_group"] == "US"
    is_stock = uni["security_type"] == "stammaktie"
    for us_t in ("AAPL", "NVDA", "MSFT", "GOOGL"):
        _add_match(is_us & is_stock & (uni["ticker"].astype(str).str.upper() == us_t), "US-Referenz (noch ohne Score)")

    _add_match(
        is_stock & (uni["mic"].astype(str).str.upper() == "XETR") & (uni["ticker"].astype(str).str.upper() == "SAP"),
        "EU-Referenz (noch ohne Score)",
    )
    _add_match(
        is_stock
        & (uni["mic"].astype(str).str.upper() == "XPAR")
        & (uni["company_name"].astype(str).str.upper().str.contains("TOTALENERGIES", na=False)),
        "EU-Referenz (noch ohne Score)",
    )
    _add_match(
        is_stock & (uni["mic"].astype(str).str.upper() == "XAMS") & (uni["company_name"].astype(str).str.upper().str.contains("ASML", na=False)),
        "EU-Referenz (noch ohne Score)",
    )
    _add_match(
        is_stock & (uni["mic"].astype(str).str.upper() == "XETR") & (uni["ticker"].astype(str).str.upper() == "SIE"),
        "EU-Referenz (noch ohne Score)",
    )
    return out[:max_candidates]


def format_live_quote_price(q: LiveQuote) -> str:
    if not q.is_valid:
        return "n.v."
    txt = f"{q.price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{txt} {q.currency}".strip()


def format_live_quote_change(q: LiveQuote) -> Tuple[str, str]:
    if not q.is_valid or (q.change is None and q.change_pct is None):
        return "n.v.", SEVERITY_COLORS["muted"][0]
    parts: List[str] = []
    if q.change is not None:
        sign = "+" if q.change > 0 else ""
        parts.append(f"{sign}{q.change:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    if q.change_pct is not None:
        sign_p = "+" if q.change_pct > 0 else ""
        parts.append(f"({sign_p}{q.change_pct * 100:.2f} %)".replace(".", ","))
    ref = q.change_pct if q.change_pct is not None else (q.change or 0.0)
    if ref > 0:
        color = SEVERITY_COLORS["ok"][0]
    elif ref < 0:
        color = SEVERITY_COLORS["error"][0]
    else:
        color = SEVERITY_COLORS["muted"][0]
    return " ".join(parts), color


def format_timestamp_de(iso_utc: Optional[str]) -> str:
    if not iso_utc:
        return "unbekannt"
    try:
        dt = datetime.fromisoformat(str(iso_utc).replace("Z", "+00:00")).astimezone(timezone.utc)
        return dt.strftime("%d.%m.%Y %H:%M:%S UTC")
    except ValueError:
        return str(iso_utc)


def build_cockpit_live_rows(
    candidates: List[Dict[str, Any]],
    quotes: List[LiveQuote],
    metric_cfg: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for cand, q in zip(candidates, quotes):
        rc_meta = get_reason_meta(q.reason_code, metric_cfg)
        ch_disp, _ = format_live_quote_change(q)
        status_tag = (
            "MOCK" if q.is_mock
            else ("ALT (Cache)" if q.is_stale_cache else (f"Cache ({int(q.cache_age_sec)}s)" if q.from_cache else ("Live" if q.is_valid else (rc_meta.get("ui_display") or q.reason_code))))
        )
        rows.append({
            "Ticker": cand.get("ticker") or "—",
            "Unternehmen": cand.get("company_name") or "—",
            "Markt": f"{cand.get('region_group') or '?'} / {cand.get('mic') or '—'}",
            "Score (1–100)": f"{cand['score_1_100']:.1f}".replace(".", ",") if cand.get("score_1_100") is not None else "n.v.",
            "Live-Kurs": format_live_quote_price(q),
            "Tagesänderung": ch_disp,
            "Verzögerung": q.delay_notice_de or "—",
            "Zeitstempel": format_timestamp_de(q.quote_timestamp_utc or q.fetched_at_utc),
            "Quelle": q.attribution or q.provider or "—",
            "Status": status_tag,
            "Grundcode": q.reason_code,
            "Hinweis": q.error_detail or ("Subcurrency ×0,01 skaliert" if q.is_subcurrency_scaled else ""),
        })
    return rows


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
    raw = (currency_raw or "").strip()
    if not raw:
        return "", 1.0, False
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
    stem = Path(filename).stem.lower()
    if stem.endswith("_enriched"):
        return stem[:-9], True
    return stem, False


def discover_universe_csvs(search_dirs: List[Path]) -> List[Path]:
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

    non_empty_isins = isin_clean[uni["_has_isin"]]
    isin_counts = non_empty_isins.value_counts()
    uni["_isin_total_count"] = isin_clean.map(isin_counts).fillna(0).astype(int)
    uni["_is_multi_listed_isin"] = uni["_isin_total_count"] > 1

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

    uni["security_type"] = uni["security_type"].astype(str).str.strip().str.lower().replace("", "unbekannt")
    return uni, file_meta, warnings


# ============================================================
# YAML-Konfiguration (bevorzugt metric_definitions_v1_2.yaml, Fallback v1 + v1.1)
# ============================================================
def load_metric_config(config_dirs: List[Path]) -> Tuple[Dict[str, Any], List[str]]:
    loaded_sources: List[str] = []
    reason_codes: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in DEFAULT_REASON_CODES.items()}
    ui_formatting: Dict[str, Dict[str, Any]] = {}
    sector_profiles: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in DEFAULT_SECTOR_PROFILES.items()}
    metric_defs: Dict[str, Dict[str, Any]] = {}
    formula_version = DEFAULT_FORMULA_VERSION

    if YAML_AVAILABLE:
        v12_path = find_first_existing([d / name for name in ("metric_definitions_v1_2_1.yaml", "metric_definitions_v1_2.yaml") for d in config_dirs])
        if v12_path:
            try:
                raw = yaml.safe_load(v12_path.read_text(encoding="utf-8")) or {}
                formula_version = str(raw.get("formula_version", formula_version))
                for code, meta in (raw.get("reason_codes") or {}).items():
                    if isinstance(meta, dict):
                        reason_codes[code] = dict(meta)
                if isinstance(raw.get("ui_formatting"), dict):
                    ui_formatting.update(raw["ui_formatting"])
                if isinstance(raw.get("sector_profiles"), dict):
                    for sp, meta in raw["sector_profiles"].items():
                        sector_profiles[sp] = dict(meta)
                for m in (raw.get("metric_definitions") or []):
                    if isinstance(m, dict) and m.get("id"):
                        metric_defs[m["id"]] = dict(m)
                loaded_sources.append(str(v12_path))
            except Exception as exc:
                loaded_sources.append(f"FEHLER beim Lesen von {v12_path.name}: {exc}")
        else:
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
                    for section_key in ("reason_codes", "additional_reason_codes", "failure_reason_codes"):
                        sec = raw_v11.get(section_key)
                        if isinstance(sec, dict):
                            for code, meta in sec.items():
                                if isinstance(meta, dict):
                                    reason_codes[code] = {**reason_codes.get(code, {}), **meta}
                    loaded_sources.append(str(v11_path))
                except Exception as exc:
                    loaded_sources.append(f"FEHLER beim Lesen von {v11_path.name}: {exc}")

    for code, meta in LIVE_MARKET_REASON_CODES.items():
        if code not in reason_codes:
            reason_codes[code] = dict(meta)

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
    return pd.read_csv(p), str(p)


def load_scores_if_available(search_dirs: List[Path]) -> Tuple[pd.DataFrame, Optional[str]]:
    p = find_first_existing([d / name for d in search_dirs for name in ("scores_latest.csv", "scoring_output.csv")])
    if not p:
        return pd.DataFrame(), None
    try:
        return pd.read_csv(p), str(p)
    except Exception:
        return pd.DataFrame(), None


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

    base = dict(
        rc_map.get(rc_key)
        or DEFAULT_REASON_CODES.get(rc_key)
        or {
            "label_de": rc_key,
            "ui_display": rc_key,
            "severity": "warn",
            "category": "unknown",
            "description": f"Unbekannter Grundcode: {rc_key}",
        }
    )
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
    rc = (reason_code or "ok").strip()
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

    is_empty = value is None or (isinstance(value, float) and math.isnan(value)) or str(value).strip() == ""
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
            return "ok"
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
    keys: List[str] = []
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
    checks: List[Dict[str, str]] = []
    if uni.empty:
        return [{"check": "Universum", "status": "warn", "detail": "Keine universum_*.csv geladen."}]

    non_us = uni[uni["_region_group"] != "US"]
    reg_hits = non_us[non_us["ticker"].str.upper().isin(["LEN", "EVN", "KTN"]) & non_us["_has_cik"]]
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

    no_ticker = int((~uni["_has_ticker"]).sum())
    if no_ticker > 0:
        top_src = uni[~uni["_has_ticker"]]["_source_file"].value_counts().head(5).to_dict()
        checks.append({
            "check": "Fehlende Ticker (z. B. ESMA FIRDS)",
            "status": "warn",
            "detail": f"{no_ticker} Eintraege ohne Ticker (Identifikation ueber ISIN). Top-Quellen: {top_src}",
        })

    in_file_dups = int(uni["_isin_in_file_dup"].sum())
    multi_unique = int(uni.loc[uni["_is_multi_listed_isin"], "isin"].str.strip().str.upper().nunique())
    if in_file_dups > 0:
        checks.append({
            "check": "ISIN-Duplikate innerhalb derselben Datei",
            "status": "warn",
            "detail": f"{in_file_dups} Zeilen gehoeren zu innerhalb derselben Datei doppelt gefuehrten ISINs.",
        })
    checks.append({
        "check": "Cross-File Mehrfachlistungen (ISIN)",
        "status": "info",
        "detail": f"{multi_unique} eindeutige ISINs erscheinen in mehr als 1 Zeile/Datei – Dedup + is_primary_listing beachten.",
    })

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

    conduit_n = int(uni["_is_conduit_isin"].sum())
    if conduit_n > 0:
        checks.append({
            "check": "Conduit-ISINs erkannt",
            "status": "info",
            "detail": f"{conduit_n} Eintraege mit ISIN-Praefix {sorted(CONDUIT_ISIN_PREFIXES)} – nie blind als Primaernotierung werten.",
        })

    us_sum, _ = summaries.get("universum_summary_enriched.json", (None, None))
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
    return json.dumps(obj).replace("</", "<\\/")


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
# Plotly Analyse-Charts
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
    colors = ["#38bdf8", "#f59e0b", "#10b981", "#64748b"][: len(labels)]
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
