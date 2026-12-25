#!/usr/bin/env python3
"""clean_eu_universe.py – Idempotentes EU-Daten-Bereinigungsskript + US-Summary-Rebuild.

Aufgabe Nr. 2 (Trade – Gemini & Muse, 26.12.2026)
Grundsaetze:
  - Keine stillen Loeschungen: Jede Eingabezeile bleibt 1:1 erhalten (Assertion).
  - Idempotent: Zweiter Lauf auf dem bereinigten Output erzeugt 0 Aenderungen.
  - Vollstaendiges Audit-Protokoll: Vorher/Nachher-Zaehlung je Datei, Zeilen-Aenderungslog
    (eu_cleanup_changes.csv), Restbefunde (eu_cleanup_issues.csv) sowie Report als JSON & MD.
  - Reines Python-Standardbibliotheks-Skript: Keine Netzwerk-Requests, keine Shell-/eval-/exec-Aufrufe.
  - Keine erfundenen Werte: Irreversibel zerstoerte Encoding-Zeichen ('?' oder U+FFFD) werden
    nicht erraten, sondern sauber gemeldet und optional verlustfrei per lokalem ESMA-FIRDS-ZIP
    (--firds-zip) wiederhergestellt.

Verwendung (Beispiele):
  1. Dry-Run (schreibt nur Reports, aendert keine CSVs):
     python clean_eu_universe.py --input-dir data/universe --dry-run

  2. Standard-Lauf (schreibt bereinigte Kopien nach data/universe/cleaned):
     python clean_eu_universe.py --input-dir data/universe --output-dir data/universe/cleaned

  3. Mit lokalem ESMA-FIRDS-ZIP fuer verlustfreie Island-/Nordic-UTF-8-Wiederherstellung:
     python clean_eu_universe.py --input-dir data/universe --output-dir data/universe/cleaned \
         --firds-zip FULINS_E_20261219_01of02.zip --firds-zip FULINS_C_20261219_01of01.zip

  4. In-Place (ueberschreibt Dateien erst nach Backup):
     python clean_eu_universe.py --input-dir data/universe --in-place --backup-dir data/universe_backup

  5. Selbsttest (synthetische Daten, inkl. Idempotenz-Check):
     python clean_eu_universe.py --run-self-test
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Konstanten & Konfiguration
# ---------------------------------------------------------------------------

SCHEMA_COLUMNS_DEFAULT = [
    "company_name", "ticker", "exchange", "mic", "exchange_country",
    "hq_city", "hq_country", "isin", "cik", "currency", "sector",
    "security_type", "is_primary_listing", "dual_listing_note", "yf_symbol",
    "listing_status", "delisted_date", "ticker_history_note", "source",
    "fetched_at", "verification_status", "cik_match_method", "sic",
    "state_of_incorporation", "fiscal_year_end", "hq_state",
]

WELLE2_EXTRA_COLUMNS = [
    "region_group",
    "currency_raw",
    "currency_norm",
    "price_scale_factor",
]

SUBCURRENCY_MAP: dict[str, tuple[str, float]] = {
    "GBX": ("GBP", 0.01), "GBp": ("GBP", 0.01), "PENCE": ("GBP", 0.01),
    "USX": ("USD", 0.01), "USc": ("USD", 0.01),
    "EUX": ("EUR", 0.01), "EUc": ("EUR", 0.01),
    "ZAC": ("ZAR", 0.01), "ZAc": ("ZAR", 0.01),
}

CONDUIT_ISIN_PREFIXES = {"IE", "LU", "JE", "GG", "IM", "KY", "BM", "VG", "CY", "NL"}

NON_PRIMARY_SEGMENTS_LOWER = (
    "bgem",
    "global equity market",
    "latibex",
    "global market",
    "free market",
    "multi-currency trading",
    "xqmh",
    "sponsored",
    "euro mtf",
    "smt intl",
)

# Operating-MIC-Vorgaben fuer Summary-JSON (kein Blind-Zugriff auf rows[0]["mic"]!)
# Hinweis: Nur MICs aus den lokalen Dateien bzw. europa_boersen_mapping.csv.
# Sub-MICs, die vor Produktivlauf live gegen ISO-10383 zu verifizieren sind, sind markiert.
EXPECTED_OPERATING_MIC: dict[str, str] = {
    "universum_athex_athen.csv": "XATH",
    "universum_bme_madrid.csv": "XMAD",
    "universum_boerse_frankfurt.csv": "XFRA",
    "universum_bse_budapest.csv": "XBUD",
    "universum_bse_sofia.csv": "ZBUL",          # Hauptmarkt in den echten Zeilen (neben ABUL, GBUL)
    "universum_bsse_bratislava.csv": "XBRA",
    "universum_bvb_bukarest.csv": "XBSE",
    "universum_cse_zypern.csv": "XCYS",         # Regulierter Hauptmarkt (neben XECM MTF)
    "universum_euronext_amsterdam.csv": "XAMS",
    "universum_euronext_brussels.csv": "XBRU",
    "universum_euronext_dublin.csv": "XMSM",
    "universum_euronext_lisbon.csv": "XLIS",
    "universum_euronext_milan.csv": "XMIL",     # Hauptmarkt statt ETFP (ETFplus-Segment)
    "universum_euronext_oslo.csv": "XOSL",
    "universum_euronext_paris.csv": "XPAR",
    "universum_gpw_warschau.csv": "XWAR",
    "universum_ljse_ljubljana.csv": "XLJU",
    "universum_lse_london_nicht_eu.csv": "XLON",
    "universum_luxse_luxemburg.csv": "XLUX",    # Regulierter Hauptmarkt (Euro MTF separat)
    "universum_mse_malta.csv": "XMAL",
    "universum_nasdaq_helsinki.csv": "XHEL",
    "universum_nasdaq_island.csv": "XICE",
    "universum_nasdaq_kopenhagen.csv": "XCSE",
    "universum_nasdaq_riga.csv": "XRIS",
    "universum_nasdaq_stockholm.csv": "XSTO",
    "universum_nasdaq_tallinn.csv": "XTAL",
    "universum_nasdaq_vilnius.csv": "XLIT",
    "universum_pse_prag.csv": "XPRA",
    "universum_wiener_boerse.csv": "XWBO",
    "universum_zse_zagreb.csv": "XZAG",
}

REGION_BY_EXCHANGE_COUNTRY: dict[str, str] = {
    "GB": "UK_NON_EU",
    "CH": "CH_NON_EU",
    "NO": "EEA_NON_EU",
    "IS": "EEA_NON_EU",
    "US": "US",
}

# Bekannte US-Dateien (Basis vs. Enriched fuer Summary-Drift-Berechnung)
US_AND_XETRA_BASE_NAMES = [
    "universum_cboe_bzx.csv",
    "universum_nasdaq.csv",
    "universum_nyse.csv",
    "universum_nyse_american.csv",
    "universum_nyse_arca.csv",
    "universum_txse.csv",
    "universum_xetra.csv",
]

US_PRIMARY_MICS = {"XNYS", "XNAS", "XNGS", "XNMS", "XNCM", "XASE", "ARCX", "BATS", "BATY", "IEXG", "EDGX", "EDGA"}

# Dateien, die keine Boersen-Universum-CSVs sind
NON_UNIVERSE_CSV_PREFIXES = (
    "universum_schema_template",
    "boersen_quellen_uebersicht",
    "europa_boersen_mapping",
    "haertetest_anker",
    "anker_kennzahlen",
    "sec_unmatched",
    "eu_cleanup_",
    "PRUEFUNG_",
)

# ---------------------------------------------------------------------------
# Regex-Muster (sorgfaeltig gegen False Positives auf echten Firmennamen getestet)
# ---------------------------------------------------------------------------

RE_ISIN_FORMAT = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
RE_ETF_WORD = re.compile(r"\b(ucits\s+etf|ucts?\s+etf|etf)\b", re.IGNORECASE)
RE_ETN_WORD = re.compile(r"\b(etn|exchange[- ]traded\s+note)\b", re.IGNORECASE)
RE_ETC_WORD = re.compile(r"\b(etc|exchange[- ]traded\s+commodity)\b", re.IGNORECASE)
RE_ETP_WORD = re.compile(r"\b(etp|etp\s+securities)\b", re.IGNORECASE)

# ETP / Crypto / Leveraged / Options / Tracker (vor ETF-Issuer-Catchall!)
RE_CRYPTO_OR_LEVERAGED_ETP = re.compile(
    r"("
    r"\b21shares\b"
    r"|\bbitwise\b"
    r"|\bcoinshares\b"
    r"|\b1?valour\b"
    r"|\bvirtune\b"
    r"|\bincomeshares\b"
    r"|\bleverage\s+shares\b"
    r"|\bgraniteshares\b"
    r"|\btracker\s+securities\s+on\b"
    r"|\bpantarai\s+adapt\s+etp\b"
    r"|\bcobas\s+multicaps\s+value\s+etp\b"
    r"|\bcoreshares\b.*\betp\b"
    r"|\bdda\s+(?:physical|bitcoin|ethereum|crypto|macro)\b"
    r"|\bsafello\b.*\betp\b"
    r"|\bls\s+(?:1x|2x|3x|-1x|-2x|-3x|ark)\b"
    r"|\bwisdom\s*tree\b.*\b(?:bitcoin|ethereum|cardano|crypto|solana|polkadot|stellar|xrp|coindesk|lido|altcoins|daily\s+leveraged|daily\s+short|long\s+[a-z]{3}\s+short\s+[a-z]{3}|short\s+[a-z]{3}\s+long\s+[a-z]{3})\b"
    r"|\bwt\s+\d+x\s+daily\s+(?:short|long)\b"
    r")",
    re.IGNORECASE,
)

# Physische Rohstoff-/Edelmetall-ETCs (vor generischem ETP!)
RE_COMMODITY_ETC = re.compile(
    r"("
    r"\bgold\s+bullion\s+securities\b"
    r"|\bedr\s+certified\s+origin\s+physical\s+gold\b"
    r"|\bphysical\s+(?:gold|silver|platinum|palladium|pm\s+basket|swiss\s+gold|copper)\b"
    r"|\bwt\s+(?:gold|silver|copper|wheat|natural\s+gas|wti|brent|agriculture|all\s+commodities|precious\s+metals)\b"
    r"|\bwt\s+\d+x\s+daily\s+(?:short|long)\s+(?:gold|silver|copper|wheat|natural\s+gas|wti|brent)\b"
    r"|\bwisdom\s*tree\s+(?:brent|wti|carbon|industrial\s+metals|agriculture|all\s+commodities|copper|gold|silver|platinum|palladium|natural\s+gas|wheat|energy\s+transition\s+metals|precious\s+metals)\b"
    r"|\b(?:2x|3x|5x)\s+(?:daily\s+)?(?:long|short)\s+(?:gold|silver|copper|natural\s+gas|wti|crude\s+oil)\b"
    r")",
    re.IGNORECASE,
)

# Truncated UCITS-ETFs aus Euronext etfs-* Verzeichnissen (ohne "ETF" im abgeschnittenen Namen)
RE_EURONEXT_TRUNCATED_ETF_ISSUER = re.compile(
    r"^(?:ishares|ish|amundi|bnp\s+paribas\s+easy|vanguard|hsbc|ubs|ossiam|state\s+street\s+spdr|spdr|xtrackers|invesco|franklin|first\s+trust|l&g|vaneck|us\s+large\s+cap\s+(?:max|mod(?:erate)?)\s+buffer)\b",
    re.IGNORECASE,
)

# Franzoesische BSA-Warrants & Euronext-Warrants
RE_BSA_OR_WARRANT = re.compile(
    r"("
    r"\bwarrants?\b"
    r"|\bwarr\b"
    r"|\bbsa[a-z0-9]*\b"           # BSA, BSA25, BSAAU25, BSA31, BSA4, BSAANE
    r"|\bbs\d{2,4}\b"              # BS27, BS28, BS29, BS31, BS2031
    r"|[a-z0-9]{4,}bs\d{2,4}\b"    # DRONEVOLTBS2031, DRONEVOLTBS31
    r"|\b\d{1,2}w$"                # CABKA EUR 12W / 13W
    r")",
    re.IGNORECASE,
)
RE_TRAILING_BS = re.compile(r"\s+bs$", re.IGNORECASE)  # "LOGIC INSTR BS", "PLANT ADVANCED BS"
RE_FR_WARRANT_TICKER_SAFE = re.compile(r"^[A-Z0-9]+(?:BS\d?|BSA|BSO|BS2|BS3|BS4|BS6)$")

# UK / LSE Investment Trusts (streng ohne Operating-Firmen wie ABERDEEN GROUP PLC / 3I GROUP PLC!)
RE_REIT_NAME_OR_SECTOR = re.compile(r"\b(reit|reits|socimi)\b", re.IGNORECASE)
RE_LSE_INVESTMENT_TRUST = re.compile(
    r"("
    r"\binvestment\s+trust\b"
    r"|\bincome\s+trust\b"
    r"|\bequity\s+income\s+trust\b"
    r"|\bsmaller\s+companies\s+trust\b"
    r"|\bgrowth\s+trust\b"
    r"|\bventure\s+capital\s+trust\b"
    r"|\bvct\s+plc\b"
    r"|\bcapital\s+trust\s+plc\b"
    r"|\bassets\s+trust\s+plc\b"
    r"|\bopportunities\s+trust\b"
    r"|\bopportunities\s+fund\b"
    r"|\bincome\s+fund\s+(?:limited|ltd|plc)\b"
    r"|\binvestment\s+fund\s+(?:limited|ltd|plc)\b"
    r"|\binvestment\s+company\s+(?:limited|ltd|plc)\b"
    r"|\binvestment\s+co\s+(?:limited|ltd|plc)\b"
    r"|\basia\s+focus\s+plc\b"
    r"|\bglobal\s+trust\s+plc\b"
    r"|\bhigh\s+income\s+plc\b"
    r"|\bdividend\s+trust\b"
    r")",
    re.IGNORECASE,
)
# Sichere Ausschluesse gegen False Positives bei Investment Trusts
RE_LSE_OPERATING_EXCLUSION = re.compile(
    r"\b(aberdeen\s+group|3i\s+group|real\s+estate\s+investment\s+trust)\b",
    re.IGNORECASE,
)

# LuxSE GDR / GDS / FDR & SICAV/SIF/RAIF/FIS/SICAR & Preferreds
RE_LUXSE_SUBTYPE_DR = re.compile(r"\bsubtype:(?:gdr|gds|fdr|adr|ads)\b", re.IGNORECASE)
RE_LUXSE_INSTR_DR = re.compile(r"\b(?:gdrs?|gdss?|fdrs?)\b", re.IGNORECASE)
RE_LUXSE_FUND = re.compile(r"\b(sicav[- ]?(?:raif|sif|fis)|sicar|equities\s+fund\s+n\.?v\.?)\b", re.IGNORECASE)
RE_LUXSE_PREFERRED = re.compile(r"\bpreferred\s+securities\b", re.IGNORECASE)

# Rumänien / Bukarest Closed-End & Fonds
RE_RO_CEF = re.compile(r"\b(fondul\s+proprietatea|sif\s+imobiliare|alternatywna\s+spolka\s+inwestycyjna)\b", re.IGNORECASE)
RE_RO_OPEN_FUND = re.compile(r"\b(fondul\s+de\s+investitii|fondul\s+oamenilor\s+de\s+afaceri|f\.i\.a\.i\.r\.|fondul\s+deschis)\b", re.IGNORECASE)

# CFI & Mojibake / Encoding
RE_CFI = re.compile(r"\bcfi[:=]\s*([A-Z0-9]{6})\b", re.IGNORECASE)
RE_MOJIBAKE_HINT = re.compile(r"(Ã[¤¶¼ÄÖÜß©¨³¡¥ºªæøåðþý]|Â[\xa0°®©]|â€[“”‘’–—])")
RE_QUESTION_IN_WORD = re.compile(r"(?:[A-Za-z]\?[A-Za-z]|^\?[A-Za-z]|[A-Za-z]\?(?:\s|$))")
RE_SEGMENT = re.compile(r"segment[:=]([^;]+)", re.IGNORECASE)
RE_STATUS_SUSP = re.compile(r"\bstatus[:=]SUSP\b", re.IGNORECASE)
RE_LIQUIDATION_OR_BANKRUPTCY = re.compile(r"\b(in\s+liquidation|in\s+bankruptcy|likv\.)\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Datenstrukturen
# ---------------------------------------------------------------------------

@dataclass
class ChangeRecord:
    file: str
    row_index: int
    isin: str
    ticker: str
    company_name: str
    field: str
    old_value: str
    new_value: str
    rule_id: str


@dataclass
class IssueRecord:
    file: str
    isin: str
    ticker: str
    company_name: str
    issue_type: str
    detail: str


@dataclass
class FileStats:
    file: str
    role: str  # "eu" | "us" | "xetra"
    rows_before: int = 0
    rows_after: int = 0
    types_before: dict[str, int] = field(default_factory=dict)
    types_after: dict[str, int] = field(default_factory=dict)
    mics_before: dict[str, int] = field(default_factory=dict)
    mics_after: dict[str, int] = field(default_factory=dict)
    changes_count: int = 0
    changes_by_rule: dict[str, int] = field(default_factory=dict)
    in_file_dup_isins: int = 0
    empty_ticker_count: int = 0
    invalid_isin_count: int = 0
    cs_isin_count: int = 0
    conduit_isin_count: int = 0
    encoding_qmark_rows: int = 0
    encoding_fffd_rows: int = 0
    encoding_mojibake_fixed: int = 0
    encoding_firds_fixed: int = 0
    non_us_cik_violations: int = 0
    subcurrency_rows: dict[str, int] = field(default_factory=dict)
    legacy_mxp_rows: int = 0
    liquidation_rows: int = 0
    with_isin: int = 0
    unique_isin: int = 0
    with_cik: int = 0
    with_sector: int = 0
    with_hq: int = 0
    unknown_before: int = 0
    unknown_after: int = 0
    operating_mic: str = ""
    isin_overlap_xetra: int = 0


# ---------------------------------------------------------------------------
# Hilfsfunktionen (rein, deterministisch, idempotent)
# ---------------------------------------------------------------------------

def validate_isin(isin: str) -> bool:
    """ISO-6166-ISIN-Pruefziffern-Check."""
    s = (isin or "").strip().upper()
    if not s or not RE_ISIN_FORMAT.fullmatch(s):
        return False
    digits = "".join(str(ord(c) - 55) if c.isalpha() else c for c in s)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        val = int(ch)
        if i % 2 == 1:
            val *= 2
            if val > 9:
                val -= 9
        total += val
    return total % 10 == 0


def append_note_once(note: str, key: str, value: str) -> str:
    """Setzt oder ersetzt key=value idempotent in einem '; '-getrennten Notizfeld."""
    parts = [p.strip() for p in (note or "").split(";") if p.strip()]
    prefix_eq = f"{key}="
    prefix_col = f"{key}:"
    updated = False
    new_parts: list[str] = []
    for p in parts:
        pl = p.lower()
        if pl.startswith(prefix_eq.lower()) or pl.startswith(prefix_col.lower()):
            new_parts.append(f"{key}={value}")
            updated = True
        else:
            new_parts.append(p)
    if not updated:
        new_parts.append(f"{key}={value}")
    return "; ".join(new_parts)


def extract_cfi(row: dict[str, str]) -> str:
    for col in ("dual_listing_note", "ticker_history_note"):
        m = RE_CFI.search(row.get(col, "") or "")
        if m:
            return m.group(1).upper()
    return ""


def extract_segment(row: dict[str, str]) -> str:
    for col in ("dual_listing_note", "ticker_history_note"):
        m = RE_SEGMENT.search(row.get(col, "") or "")
        if m:
            return m.group(1).strip()
    return ""


def try_fix_mojibake(text: str) -> tuple[str, bool]:
    """Repariert nur eindeutig reversible UTF-8-als-Latin-1-Mojibake-Sequenzen."""
    if not text or not RE_MOJIBAKE_HINT.search(text):
        return text, False
    try:
        candidate = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text, False
    if candidate != text and not RE_MOJIBAKE_HINT.search(candidate) and "\ufffd" not in candidate:
        return candidate, True
    return text, False


def has_question_mark_loss(name: str) -> bool:
    """Erkennt zerstorte Buchstaben als '?' (wie '?sar hf.', 'M?ller', 'Bl?a L?ni?')."""
    if not name or "?" not in name:
        return False
    return bool(RE_QUESTION_IN_WORD.search(name))


def has_replacement_char(name: str) -> bool:
    return bool(name and "\ufffd" in name)


def load_firds_isin_names(firds_zips: list[Path]) -> dict[str, str]:
    """Liest lokale ESMA-FIRDS-ZIPs (XML) verlustfrei in UTF-8 nach ISIN -> FullNm ein."""
    mapping: dict[str, str] = {}
    for zp in firds_zips:
        if not zp.exists():
            print(f"[WARN] FIRDS-ZIP nicht gefunden: {zp}", file=sys.stderr)
            continue
        with zipfile.ZipFile(zp, "r") as zf:
            for member in zf.namelist():
                if not member.lower().endswith(".xml"):
                    continue
                with zf.open(member, "r") as fh:
                    # Streaming-Parser: schont RAM bei grossen FULINS-XMLs
                    current_isin = ""
                    current_name = ""
                    in_gen = False
                    for event, elem in ET.iterparse(fh, events=("start", "end")):
                        tag = elem.tag.rsplit("}", 1)[-1]
                        if event == "start" and tag == "FinInstrmGnlAttrbts":
                            in_gen = True
                            current_isin = ""
                            current_name = ""
                        elif event == "end":
                            if in_gen:
                                if tag == "Id" and not current_isin:
                                    txt = (elem.text or "").strip().upper()
                                    if RE_ISIN_FORMAT.fullmatch(txt):
                                        current_isin = txt
                                elif tag == "FullNm" and not current_name:
                                    current_name = (elem.text or "").strip()
                                elif tag == "FinInstrmGnlAttrbts":
                                    if current_isin and current_name and current_isin not in mapping:
                                        mapping[current_isin] = current_name
                                    in_gen = False
                                    elem.clear()
                            elif tag in ("RefData", "TermntdRcrd", "NewRcrd", "ModfdRcrd"):
                                elem.clear()
    return mapping


def choose_operating_mic(filename: str, mic_counts: dict[str, int]) -> str:
    """Ermittelt deterministisch den Haupt-MIC fuer die Summary (nie blind rows[0])."""
    if filename in EXPECTED_OPERATING_MIC:
        expected = EXPECTED_OPERATING_MIC[filename]
        # Bei Sofia/Zypern/Mailand/Madrid/LuxSE setzen wir den kanonischen Haupt-MIC
        return expected
    non_empty = {k: v for k, v in mic_counts.items() if k}
    if not non_empty:
        return ""
    return max(non_empty.items(), key=lambda kv: (kv[1], kv[0]))[0]


def is_eu_universe_file(filename: str) -> bool:
    if not filename.startswith("universum_") or not filename.endswith(".csv"):
        return False
    if any(filename.startswith(p) for p in NON_UNIVERSE_CSV_PREFIXES):
        return False
    base = filename.replace("_enriched.csv", ".csv")
    if base in US_AND_XETRA_BASE_NAMES:
        return False
    return True


def is_non_primary_segment(row: dict[str, str]) -> bool:
    mic = (row.get("mic") or "").strip().upper()
    if mic in {"BGEM", "XQMH"}:
        return True
    seg_blob = f"{row.get('dual_listing_note', '')} {row.get('ticker_history_note', '')}".lower()
    return any(tok in seg_blob for tok in NON_PRIMARY_SEGMENTS_LOWER)


# ---------------------------------------------------------------------------
# Kern-Logik: Zeilenweise Bereinigung (strikte Idempotenz!)
# ---------------------------------------------------------------------------

def apply_field_change(
    row: dict[str, str],
    field_name: str,
    new_value: str,
    rule_id: str,
    filename: str,
    row_idx: int,
    changes: list[ChangeRecord],
    stats: FileStats,
) -> bool:
    old_value = row.get(field_name, "")
    if old_value == new_value:
        return False
    row[field_name] = new_value
    changes.append(ChangeRecord(
        file=filename,
        row_index=row_idx,
        isin=(row.get("isin") or "").strip(),
        ticker=(row.get("ticker") or "").strip(),
        company_name=(row.get("company_name") or "").strip(),
        field=field_name,
        old_value=old_value,
        new_value=new_value,
        rule_id=rule_id,
    ))
    stats.changes_count += 1
    stats.changes_by_rule[rule_id] = stats.changes_by_rule.get(rule_id, 0) + 1
    return True


def clean_eu_row(
    filename: str,
    row_idx: int,
    row: dict[str, str],
    *,
    dk_fund_type: str,
    madrid_growth_mic: str,
    madrid_latibex_mic: str,
    luxse_mtf_mic: str,
    fix_mxp: bool,
    add_welle2_cols: bool,
    firds_names: dict[str, str],
    changes: list[ChangeRecord],
    issues: list[IssueRecord],
    stats: FileStats,
) -> None:
    name = (row.get("company_name") or "").strip()
    name_low = name.lower()
    isin = (row.get("isin") or "").strip().upper()
    ticker = (row.get("ticker") or "").strip().upper()
    sector = (row.get("sector") or "").strip()
    sector_low = sector.lower()
    source_low = (row.get("source") or "").lower()
    dual_note = row.get("dual_listing_note") or ""
    dual_note_low = dual_note.lower()
    hist_note = row.get("ticker_history_note") or ""
    seg = extract_segment(row)
    seg_low = seg.lower()
    cfi = extract_cfi(row)
    cur_mic = (row.get("mic") or "").strip().upper()
    cur_type = (row.get("security_type") or "").strip().lower()
    ex_cc = (row.get("exchange_country") or "").strip().upper()
    ccy = (row.get("currency") or "").strip()

    # ------------------------------------------------------------------
    # 1. Encoding-Bereinigung (reversible Mojibake + lokales FIRDS-UTF8)
    # ------------------------------------------------------------------
    fixed_name, did_mojibake = try_fix_mojibake(name)
    if did_mojibake:
        apply_field_change(row, "company_name", fixed_name, "encoding_mojibake_utf8", filename, row_idx, changes, stats)
        stats.encoding_mojibake_fixed += 1
        name = fixed_name
        name_low = name.lower()

    if (has_question_mark_loss(name) or has_replacement_char(name)) and isin in firds_names:
        utf8_name = firds_names[isin]
        if utf8_name and not has_question_mark_loss(utf8_name) and not has_replacement_char(utf8_name):
            apply_field_change(row, "company_name", utf8_name, "encoding_firds_utf8_restore", filename, row_idx, changes, stats)
            stats.encoding_firds_fixed += 1
            name = utf8_name
            name_low = name.lower()

    if has_question_mark_loss(name):
        stats.encoding_qmark_rows += 1
        issues.append(IssueRecord(filename, isin, ticker, name, "encoding_lossy_qmark",
                                  "Zerstoertes Zeichen '?' im Namen – bitte mit --firds-zip in UTF-8 neu extrahieren"))
    if has_replacement_char(name):
        stats.encoding_fffd_rows += 1
        issues.append(IssueRecord(filename, isin, ticker, name, "encoding_replacement_char",
                                  "Unicode-Ersatzzeichen U+FFFD im Namen – Quelle auf UTF-8/CP1252 pruefen"))

    # ------------------------------------------------------------------
    # 2. MIC-Korrekturen (Madrid, LuxSE; Mailand/Sofia/Zypern row-level erhalten + Summary korrigiert)
    # ------------------------------------------------------------------
    if filename == "universum_bme_madrid.csv" and not cur_mic:
        if "latibex" in seg_low:
            apply_field_change(row, "mic", madrid_latibex_mic, "mic_fill_madrid_latibex", filename, row_idx, changes, stats)
            cur_mic = madrid_latibex_mic
        elif "bmegrowth" in seg_low or "bmescaleup" in seg_low:
            apply_field_change(row, "mic", madrid_growth_mic, "mic_fill_madrid_mtf", filename, row_idx, changes, stats)
            cur_mic = madrid_growth_mic
        else:
            apply_field_change(row, "mic", "XMAD", "mic_fill_madrid_default", filename, row_idx, changes, stats)
            cur_mic = "XMAD"

    if filename == "universum_luxse_luxemburg.csv" and not cur_mic:
        if "euro mtf" in seg_low or "mfl" in seg_low:
            apply_field_change(row, "mic", luxse_mtf_mic, "mic_fill_luxse_euro_mtf", filename, row_idx, changes, stats)
            cur_mic = luxse_mtf_mic
            updated_note = append_note_once(row.get("dual_listing_note", ""), "mic_check", "vor_umsetzung_zu_verifizieren")
            if updated_note != row.get("dual_listing_note", ""):
                apply_field_change(row, "dual_listing_note", updated_note, "note_luxse_mtf_mic_verify", filename, row_idx, changes, stats)
        elif "bourse de luxembourg" in seg_low or "mfx" in seg_low:
            apply_field_change(row, "mic", "XLUX", "mic_fill_luxse_regulated", filename, row_idx, changes, stats)
            cur_mic = "XLUX"

    # ------------------------------------------------------------------
    # 3. Status-Hygiene (LuxSE status:SUSP -> suspended; Liquidation-Hinweis)
    # ------------------------------------------------------------------
    if filename == "universum_luxse_luxemburg.csv" and RE_STATUS_SUSP.search(dual_note):
        if (row.get("listing_status") or "").strip().lower() == "active":
            apply_field_change(row, "listing_status", "suspended", "status_luxse_suspended", filename, row_idx, changes, stats)

    if RE_LIQUIDATION_OR_BANKRUPTCY.search(name):
        stats.liquidation_rows += 1
        issues.append(IssueRecord(filename, isin, ticker, name, "liquidation_or_bankruptcy_name",
                                  "Hinweis auf Liquidation/Insolvenz im Unternehmensnamen"))

    # ------------------------------------------------------------------
    # 4. Typ-Klassifizierung (deterministische Prioritaetskette, idempotent)
    # ------------------------------------------------------------------
    new_type = cur_type
    type_rule = ""

    # 4a) LuxSE: GDR/GDS/FDR -> adr; SICAV-RAIF/SIF/FIS/SICAR -> investment_fund; Strategy Pref -> vorzugsaktie
    if filename == "universum_luxse_luxemburg.csv":
        if cur_type in ("stammaktie", "unbekannt"):
            if RE_LUXSE_SUBTYPE_DR.search(dual_note) or RE_LUXSE_INSTR_DR.search(dual_note):
                new_type, type_rule = "adr", "type_luxse_gdr_gds_fdr"
            elif RE_LUXSE_PREFERRED.search(dual_note):
                new_type, type_rule = "vorzugsaktie", "type_luxse_preferred"
            elif RE_LUXSE_FUND.search(name) or RE_LUXSE_FUND.search(dual_note):
                new_type, type_rule = dk_fund_type, "type_luxse_sicav_sicar_fund"

    # 4b) Kopenhagen: FULINS_C / CFI CE* ohne "ETF" im Namen -> investment_fund
    elif filename == "universum_nasdaq_kopenhagen.csv":
        is_firds_c = "fulins_c_" in source_low or cfi.startswith(("CE", "CI"))
        if cur_type in ("etf", "unbekannt") and is_firds_c:
            if RE_ETF_WORD.search(name):
                new_type, type_rule = "etf", "type_dk_true_ucits_etf"
            else:
                new_type, type_rule = dk_fund_type, "type_dk_mutual_fund"

    # 4c) Sofia: CIOI* (ETP-Segment) -> etf (wenn ETF im Namen) sonst investment_fund; REITs
    elif filename == "universum_bse_sofia.csv":
        if cur_type == "unbekannt" and cfi.startswith("CIOI"):
            if RE_ETF_WORD.search(name):
                new_type, type_rule = "etf", "type_bg_cioi_etf"
            else:
                new_type, type_rule = dk_fund_type, "type_bg_cioi_fund"
        elif cur_type in ("stammaktie", "unbekannt") and RE_REIT_NAME_OR_SECTOR.search(name):
            new_type, type_rule = "reit", "type_bg_reit"

    # 4d) Zypern: Sector "Closed End Investments" -> cef_bdc
    elif filename == "universum_cse_zypern.csv":
        if cur_type in ("stammaktie", "unbekannt") and "closed end investments" in sector_low:
            new_type, type_rule = "cef_bdc", "type_cy_closed_end_investment"

    # 4e) Bukarest: Units (unbekannt) -> investment_fund; FP / SIFs / ROSIF* -> cef_bdc
    elif filename == "universum_bvb_bukarest.csv":
        if cur_type == "unbekannt" and ("category=units" in hist_note.lower() or RE_RO_OPEN_FUND.search(name)):
            new_type, type_rule = dk_fund_type, "type_ro_fund_units"
        elif cur_type in ("stammaktie", "unbekannt") and (RE_RO_CEF.search(name) or isin.startswith("ROSIF")):
            new_type, type_rule = "cef_bdc", "type_ro_cef_sif"

    # 4f) Madrid: Sector SOCIMI (REITS) auf stammaktie -> reit (mit Sonderhinweis bei portug. SIC)
    elif filename == "universum_bme_madrid.csv":
        if cur_type in ("stammaktie", "unbekannt") and "socimi" in sector_low:
            if "socimi" in name_low or ticker == "SCGLR":
                new_type, type_rule = "reit", "type_es_socimi_reit"
            elif "sic imobili" in name_low:
                new_type, type_rule = dk_fund_type, "type_es_pt_closed_re_fund"

    # 4g) LSE: REIT zuerst, dann Investment Trusts -> cef_bdc (Operating-Firmen ausgeschlossen!)
    elif filename == "universum_lse_london_nicht_eu.csv":
        if cur_type in ("stammaktie", "unbekannt"):
            if RE_REIT_NAME_OR_SECTOR.search(name):
                new_type, type_rule = "reit", "type_lse_reit"
            elif not RE_LSE_OPERATING_EXCLUSION.search(name) and RE_LSE_INVESTMENT_TRUST.search(name):
                new_type, type_rule = "cef_bdc", "type_lse_investment_trust"
            elif sector_low == "financials" and re.search(r"\b(trust|income\s+fund|investment)\b", name_low) and not RE_LSE_OPERATING_EXCLUSION.search(name):
                issues.append(IssueRecord(filename, isin, ticker, name, "lse_trust_manual_review",
                                          "Finanzwert mit Trust/Fund/Investment im Namen – bitte manuell pruefen (kein Blind-Override)"))

    # 4h) Euronext (Amsterdam, Paris, Bruessel, Lissabon, Dublin, Mailand, Oslo):
    #     BSA-/Warrants + ETP/ETC/ETN + abgeschnittene ETFs
    elif filename.startswith("universum_euronext_"):
        is_etf_dir = "/etfs-" in source_low
        # Zuerst BSA-/Warrants (greift sowohl bei 'unbekannt' als auch falsch gelabelter 'stammaktie'!)
        if cur_type in ("unbekannt", "stammaktie") and not is_etf_dir:
            if (
                RE_BSA_OR_WARRANT.search(name)
                or (RE_TRAILING_BS.search(name) and len(name.split()) >= 2)
                or (filename == "universum_euronext_paris.csv" and RE_FR_WARRANT_TICKER_SAFE.fullmatch(ticker) and "bs" in name_low)
                or (filename == "universum_euronext_amsterdam.csv" and re.fullmatch(r"DSCW\d+", ticker))
            ):
                new_type, type_rule = "warrant_right", "type_euronext_bsa_warrant"

        # Dann ETP/ETC/ETN/abgeschnittene ETFs (nur 'unbekannt', damit echte ETFs/ETCs erhalten bleiben!)
        if not type_rule and cur_type == "unbekannt":
            if RE_ETF_WORD.search(name):
                new_type, type_rule = "etf", "type_euronext_ucits_etf"
            elif RE_ETN_WORD.search(name):
                new_type, type_rule = "etn", "type_euronext_etn"
            elif RE_ETC_WORD.search(name):
                new_type, type_rule = "etc", "type_euronext_etc"
            elif RE_COMMODITY_ETC.search(name):
                new_type, type_rule = "etc", "type_euronext_commodity_etc"
            elif RE_CRYPTO_OR_LEVERAGED_ETP.search(name) or RE_ETP_WORD.search(name):
                new_type, type_rule = "etn", "type_euronext_etp_as_etn"
            elif is_etf_dir and RE_EURONEXT_TRUNCATED_ETF_ISSUER.search(name):
                new_type, type_rule = "etf", "type_euronext_truncated_etf"

    if type_rule and new_type != cur_type:
        apply_field_change(row, "security_type", new_type, type_rule, filename, row_idx, changes, stats)

    # ------------------------------------------------------------------
    # 5. Primaerlistungs-Hygiene fuer eindeutige Zweitnotierungs-Segmente
    # ------------------------------------------------------------------
    if is_non_primary_segment(row):
        cur_prim = (row.get("is_primary_listing") or "").strip().lower()
        if cur_prim == "":
            apply_field_change(row, "is_primary_listing", "nein", "primary_listing_non_primary_seg", filename, row_idx, changes, stats)
        elif cur_prim == "ja":
            issues.append(IssueRecord(filename, isin, ticker, name, "primary_listing_conflict",
                                      f"is_primary_listing=ja kollidiert mit Zweitnotierungs-Segment ({seg or cur_mic})"))

    # ------------------------------------------------------------------
    # 6. Waehrungs- & Subcurrency-Pruefung (GBX/USX/EUX/ZAC + Legacy MXP)
    # ------------------------------------------------------------------
    ccy_upper = ccy.upper()
    if ccy in SUBCURRENCY_MAP or ccy_upper in SUBCURRENCY_MAP:
        stats.subcurrency_rows[ccy_upper] = stats.subcurrency_rows.get(ccy_upper, 0) + 1
    if ccy_upper == "MXP":
        stats.legacy_mxp_rows += 1
        if fix_mxp:
            apply_field_change(row, "currency", "MXN", "currency_mxp_to_mxn", filename, row_idx, changes, stats)
            ccy = "MXN"
        else:
            issues.append(IssueRecord(filename, isin, ticker, name, "legacy_currency_mxp",
                                      "Veralteter ISO-Code MXP (seit 1993 MXN) – vor FX-Umrechnung pruefen (Option: --fix-mxp)"))

    if add_welle2_cols:
        region = REGION_BY_EXCHANGE_COUNTRY.get(ex_cc, "EU")
        norm_ccy, factor = SUBCURRENCY_MAP.get(ccy, SUBCURRENCY_MAP.get(ccy_upper, (ccy_upper, 1.0)))
        if row.get("region_group") != region:
            apply_field_change(row, "region_group", region, "welle2_col_region_group", filename, row_idx, changes, stats)
        if row.get("currency_raw") != ccy:
            apply_field_change(row, "currency_raw", ccy, "welle2_col_currency_raw", filename, row_idx, changes, stats)
        if row.get("currency_norm") != norm_ccy:
            apply_field_change(row, "currency_norm", norm_ccy, "welle2_col_currency_norm", filename, row_idx, changes, stats)
        factor_str = f"{factor:.2f}" if factor == 0.01 else f"{factor:.1f}"
        if row.get("price_scale_factor") != factor_str:
            apply_field_change(row, "price_scale_factor", factor_str, "welle2_col_price_scale", filename, row_idx, changes, stats)

    # ------------------------------------------------------------------
    # 7. Qualitaets- & Regressions-Checks (kein Loeschen, nur Report!)
    # ------------------------------------------------------------------
    if not ticker:
        stats.empty_ticker_count += 1
    if isin:
        if not validate_isin(isin):
            stats.invalid_isin_count += 1
            issues.append(IssueRecord(filename, isin, ticker, name, "invalid_isin_checksum",
                                      "ISIN entspricht nicht ISO-6166-Pruefziffer"))
        if isin.startswith("CS"):
            stats.cs_isin_count += 1
            issues.append(IssueRecord(filename, isin, ticker, name, "historic_cs_isin",
                                      "Historische Tschechoslowakei-ISIN (CS) – niemals blind in hq_country kopieren"))
        if isin[:2] in CONDUIT_ISIN_PREFIXES:
            stats.conduit_isin_count += 1

    # Non-US-SEC-Regressionstest (LEN/EVN/KTN-Regel)
    cik = (row.get("cik") or "").strip()
    if cik and ex_cc != "US":
        stats.non_us_cik_violations += 1
        issues.append(IssueRecord(filename, isin, ticker, name, "non_us_cik_violation",
                                  f"Nicht-US-Zeile traegt CIK={cik} (cik_match_method={row.get('cik_match_method', '')})"))


# ---------------------------------------------------------------------------
# US-Summary-CIK-Drift-Berechnung & Rebuild
# ---------------------------------------------------------------------------

def resolve_preferred_csv(input_dir: Path, base_name: str) -> Path | None:
    """Bevorzugt *_enriched.csv vor Basisdatei (verhindert Doppelzaehlung & Drift)."""
    enriched = base_name.replace(".csv", "_enriched.csv")
    if (input_dir / enriched).exists():
        return input_dir / enriched
    if (input_dir / base_name).exists():
        return input_dir / base_name
    return None


def rebuild_us_summary(input_dir: Path) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    old_path = input_dir / "universum_summary_enriched.json"
    old_data: dict[str, Any] = {}
    if old_path.exists():
        try:
            old_data = json.loads(old_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_data = {}
    old_ex = old_data.get("exchanges", {}) if isinstance(old_data, dict) else {}

    found_any = False
    new_ex: dict[str, Any] = {}
    drift_rows: list[dict[str, Any]] = []

    for base_name in US_AND_XETRA_BASE_NAMES:
        csv_path = resolve_preferred_csv(input_dir, base_name)
        if csv_path is None:
            continue
        found_any = True
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        with_cik = sum(1 for r in rows if (r.get("cik") or "").strip())
        with_sector = sum(1 for r in rows if (r.get("sector") or "").strip())
        with_hq = sum(1 for r in rows if (r.get("hq_city") or r.get("hq_country") or "").strip())
        with_isin = sum(1 for r in rows if (r.get("isin") or "").strip())
        unknown_cnt = sum(1 for r in rows if (r.get("security_type") or "").strip().lower() == "unbekannt")
        by_type = dict(sorted(Counter((r.get("security_type") or "").strip().lower() for r in rows).items()))

        old_entry = old_ex.get(base_name, {})
        old_cik = int(old_entry.get("with_cik", 0)) if isinstance(old_entry, dict) else 0
        old_rows = int(old_entry.get("rows", 0)) if isinstance(old_entry, dict) else 0

        new_ex[base_name] = {
            "source_file": csv_path.name,
            "rows": len(rows),
            "with_cik": with_cik,
            "with_sector": with_sector,
            "with_hq": with_hq,
            "with_isin": with_isin,
            "unknown_type": unknown_cnt,
            "by_security_type": by_type,
        }
        drift_rows.append({
            "exchange_key": base_name,
            "source_file": csv_path.name,
            "old_rows": old_rows,
            "new_rows": len(rows),
            "old_with_cik": old_cik,
            "new_with_cik": with_cik,
            "cik_delta": with_cik - old_cik,
            "with_sector": with_sector,
            "with_hq": with_hq,
            "with_isin": with_isin,
            "unknown_type": unknown_cnt,
        })

    if not found_any:
        return None, []

    us_keys = [k for k in new_ex if k != "universum_xetra.csv"]
    new_summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "SEC EDGAR (rebuilt from latest local enriched CSVs)",
        "previous_summary_timestamp": old_data.get("fetched_at") or old_data.get("generated_at", ""),
        "totals_us": {
            "rows": sum(new_ex[k]["rows"] for k in us_keys),
            "with_cik": sum(new_ex[k]["with_cik"] for k in us_keys),
            "with_sector": sum(new_ex[k]["with_sector"] for k in us_keys),
            "with_hq": sum(new_ex[k]["with_hq"] for k in us_keys),
            "with_isin": sum(new_ex[k]["with_isin"] for k in us_keys),
            "unknown_type": sum(new_ex[k]["unknown_type"] for k in us_keys),
        },
        "exchanges": new_ex,
    }
    return new_summary, drift_rows


# ---------------------------------------------------------------------------
# EU-Summary-Rebuild
# ---------------------------------------------------------------------------

def build_eu_summary(
    all_stats: list[FileStats],
    all_isins_by_file: dict[str, set[str]],
    old_eu_summary: dict[str, Any],
) -> dict[str, Any]:
    old_map = {e.get("file", ""): e for e in old_eu_summary.get("exchanges", []) if isinstance(e, dict)}
    isin_file_counts: Counter[str] = Counter()
    for iset in all_isins_by_file.values():
        for i in iset:
            isin_file_counts[i] += 1

    exchanges_out = []
    for st in sorted(all_stats, key=lambda s: s.file):
        ta = st.types_after
        known_core = {"stammaktie", "etf", "etn", "etc"}
        other_types = {k: v for k, v in sorted(ta.items()) if k not in known_core and v > 0}
        old_mic = old_map.get(st.file, {}).get("mic", None)
        entry: dict[str, Any] = {
            "file": st.file,
            "mic": st.operating_mic,
            "previous_summary_mic": old_mic,
            "segment_mics": dict(sorted(st.mics_after.items())),
            "entries": st.rows_after,
            "stammaktie": ta.get("stammaktie", 0),
            "etf": ta.get("etf", 0),
            "etn": ta.get("etn", 0),
            "etc": ta.get("etc", 0),
            "other_types": other_types,
            "with_isin": st.with_isin,
            "unique_isin": st.unique_isin,
            "in_file_dup_isins": st.in_file_dup_isins,
            "isin_overlap_xetra": st.isin_overlap_xetra,
            "empty_tickers": st.empty_ticker_count,
            "encoding_qmark_rows": st.encoding_qmark_rows,
            "encoding_fffd_rows": st.encoding_fffd_rows,
        }
        exchanges_out.append(entry)

    total_by_type: Counter[str] = Counter()
    for st in all_stats:
        for k, v in st.types_after.items():
            total_by_type[k] += v

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "exchanges": exchanges_out,
        "total_entries": sum(st.rows_after for st in all_stats),
        "total_by_type": dict(sorted(total_by_type.items())),
        "total_stammaktie": total_by_type.get("stammaktie", 0),
        "total_etf": total_by_type.get("etf", 0),
        "total_etn": total_by_type.get("etn", 0),
        "total_etc": total_by_type.get("etc", 0),
        "unique_isin_all": len(isin_file_counts),
        "isin_in_multiple_files": sum(1 for c in isin_file_counts.values() if c > 1),
    }


# ---------------------------------------------------------------------------
# Report-Writer (JSON, Markdown, Changes-CSV, Issues-CSV)
# ---------------------------------------------------------------------------

def render_markdown_report(
    run_meta: dict[str, Any],
    all_stats: list[FileStats],
    changes: list[ChangeRecord],
    issues: list[IssueRecord],
    us_drift: list[dict[str, Any]],
    old_eu_summary: dict[str, Any],
    new_eu_summary: dict[str, Any],
) -> str:
    lines: list[str] = []
    lines.append("# EU-Daten-Bereinigungsreport (`clean_eu_universe.py`)")
    lines.append("")
    lines.append(f"- **Zeitpunkt (UTC):** `{run_meta['generated_at']}`")
    lines.append(f"- **Modus:** `{run_meta['mode']}`")
    lines.append(f"- **Eingabe-Ordner:** `{run_meta['input_dir']}`")
    lines.append(f"- **Ausgabe-Ordner:** `{run_meta['output_dir']}`")
    lines.append(f"- **Fonds-Typ (DK/BG/RO/LU):** `{run_meta['dk_fund_type']}`")
    lines.append(f"- **Dateien verarbeitet:** {len(all_stats)}")
    lines.append(f"- **Zeilen vorher / nachher:** {sum(s.rows_before for s in all_stats):,} / {sum(s.rows_after for s in all_stats):,} (Delta = {sum(s.rows_after - s.rows_before for s in all_stats)}, keine stillen Loeschungen)")
    lines.append(f"- **Feld-Aenderungen gesamt:** {len(changes):,}")
    lines.append(f"- **Offene Hinweise / Prueffälle (`eu_cleanup_issues.csv`):** {len(issues):,}")
    lines.append("")

    # 1. Globale Typ-Uebersicht Vorher / Nachher
    before_tot: Counter[str] = Counter()
    after_tot: Counter[str] = Counter()
    for st in all_stats:
        before_tot.update(st.types_before)
        after_tot.update(st.types_after)
    all_types = sorted(set(before_tot) | set(after_tot))
    lines.append("## 1. Wertpapiertypen gesamt (Vorher / Nachher)")
    lines.append("")
    lines.append("| Wertpapiertyp | Vorher | Nachher | Delta |")
    lines.append("|---|---:|---:|---:|")
    for t in all_types:
        b, a = before_tot.get(t, 0), after_tot.get(t, 0)
        lines.append(f"| `{t}` | {b:,} | {a:,} | {a - b:+,} |")
    lines.append("")

    # 2. MIC-Korrekturen (Summary vorher vs. nachher + Segment-Verteilung)
    old_map = {e.get("file", ""): e for e in old_eu_summary.get("exchanges", []) if isinstance(e, dict)}
    lines.append("## 2. MIC-Status je Datei (Summary vorher vs. nachher)")
    lines.append("")
    lines.append("| Datei | MIC vorher (Summary) | MIC nachher (Haupt) | Segment-MICs in CSV |")
    lines.append("|---|---|---|---|")
    for st in sorted(all_stats, key=lambda s: s.file):
        pmic = old_map.get(st.file, {}).get("mic", "(n/a)")
        if pmic != st.operating_mic or "" in st.mics_after or len(st.mics_after) > 1:
            segs = ", ".join(f"{k or '(leer)'}: {v}" for k, v in sorted(st.mics_after.items()))
            lines.append(f"| `{st.file}` | `{pmic or '(leer)'}` | `{st.operating_mic or '(leer)'}` | {segs} |")
    lines.append("")

    # 3. Vorher/Nachher je Datei
    lines.append("## 3. Vorher / Nachher je EU-Datei")
    lines.append("")
    lines.append("| Datei | Zeilen (V/N) | Unbek. (V/N) | Aenderungen | Dup-ISIN | Leer-Ticker | `?`/U+FFFD | Mojib./FIRDS gefixt |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for st in sorted(all_stats, key=lambda s: s.file):
        enc_bad = st.encoding_qmark_rows + st.encoding_fffd_rows
        enc_fix = st.encoding_mojibake_fixed + st.encoding_firds_fixed
        lines.append(
            f"| `{st.file}` | {st.rows_before}/{st.rows_after} | {st.unknown_before}/{st.unknown_after} "
            f"| {st.changes_count} | {st.in_file_dup_isins} | {st.empty_ticker_count} | {enc_bad} | {enc_fix} |"
        )
    lines.append("")

    # 4. Aenderungen je Regel
    rule_counts: Counter[str] = Counter(c.rule_id for c in changes)
    lines.append("## 4. Aenderungen nach Regel-ID")
    lines.append("")
    if rule_counts:
        lines.append("| Regel-ID | Anzahl |")
        lines.append("|---|---:|")
        for rid, cnt in rule_counts.most_common():
            lines.append(f"| `{rid}` | {cnt:,} |")
    else:
        lines.append("_Keine Aenderungen (bereits sauber / idempotent)._")
    lines.append("")

    # 5. Offene Issues nach Typ
    issue_counts: Counter[str] = Counter(i.issue_type for i in issues)
    lines.append("## 5. Offene Pruef- & Qualitaetshinweise (nicht geloescht / nicht geraten)")
    lines.append("")
    if issue_counts:
        lines.append("| Issue-Typ | Anzahl |")
        lines.append("|---|---:|")
        for it, cnt in issue_counts.most_common():
            lines.append(f"| `{it}` | {cnt:,} |")
    else:
        lines.append("_Keine offenen Hinweise._")
    lines.append("")

    # 6. US-Summary CIK-Drift
    if us_drift:
        lines.append("## 6. US- & Xetra-Summary CIK-Drift (`universum_summary_enriched.json`)")
        lines.append("")
        lines.append("| Schluessel | Verwendete Datei | Zeilen (alt/neu) | CIK alt | CIK neu | Delta CIK | Sektor | HQ | Unbek. |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        tot_old_cik = tot_new_cik = 0
        for d in us_drift:
            if d["exchange_key"] != "universum_xetra.csv":
                tot_old_cik += d["old_with_cik"]
                tot_new_cik += d["new_with_cik"]
            lines.append(
                f"| `{d['exchange_key']}` | `{d['source_file']}` | {d['old_rows']}/{d['new_rows']} "
                f"| {d['old_with_cik']} | {d['new_with_cik']} | {d['cik_delta']:+d} "
                f"| {d['with_sector']} | {d['with_hq']} | {d['unknown_type']} |"
            )
        lines.append(f"| **Summe USA (ohne Xetra)** | – | – | **{tot_old_cik}** | **{tot_new_cik}** | **{tot_new_cik - tot_old_cik:+d}** | – | – | – |")
        lines.append("")

    # 7. Hinweise zu Verifizierungsbedarf
    lines.append("## 7. Transparenz- & Verifizierungshinweise")
    lines.append("")
    lines.append("- `universum_luxse_luxemburg.csv`: Fuer `segment:Euro MTF/MFL` wurde als Default `--luxse-mtf-mic` genutzt (`EMTF`, **vor Produktivlauf gegen ISO-10383 verifizieren**).")
    lines.append("- `universum_bme_madrid.csv`: Leere MICs in `MTF/BMEGrowth`, `MTF/BMEScaleUp` und `Latibex` wurden auf Operating-MIC `XMAD` ergaenzt (Segment-Info bleibt in `dual_listing_note`; Sub-MICs optional per `--madrid-growth-mic` / `--madrid-latibex-mic`).")
    lines.append("- Irreversible `?`-Zeichen in Island/Kopenhagen u. a.: werden **nicht geraten**. Verlustfreie Wiederherstellung ueber `--firds-zip <lokale_ESMA_FULINS.zip>`.")
    lines.append(f"- Neuer Typ `{run_meta['dk_fund_type']}` fuer offene Investmentfonds (Kopenhagen/Sofia/Bukarest/LuxSE): bitte nach Abnahme in `metric_definitions_v1_2.yaml` / `scoring_config_v1.yaml` unter `excluded_from_company_scoring` aufnehmen (in `scoring_engine.py` wird er bereits automatisch als nicht-anwendbar ausgeschlossen).")
    lines.append("- In-File-ISIN-Dubletten (u. a. LSE, Mailand, Amsterdam, Paris, Zypern) bleiben vollstaendig erhalten.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Hauptlauf
# ---------------------------------------------------------------------------

def run_cleanup(
    input_dir: Path,
    output_dir: Path,
    *,
    dry_run: bool = False,
    in_place: bool = False,
    backup_dir: Path | None = None,
    dk_fund_type: str = "investment_fund",
    madrid_growth_mic: str = "XMAD",
    madrid_latibex_mic: str = "XMAD",
    luxse_mtf_mic: str = "EMTF",
    fix_mxp: bool = False,
    add_welle2_cols: bool = False,
    firds_zips: list[Path] | None = None,
) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    output_dir = (input_dir if in_place else output_dir).resolve()

    if in_place and not dry_run and backup_dir is not None:
        backup_dir = backup_dir.resolve()
        backup_dir.mkdir(parents=True, exist_ok=True)
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

    firds_names = load_firds_isin_names(firds_zips or [])

    # Xetra-ISINs laden (fuer Overlap-Spalte in EU-Summary)
    xetra_isins: set[str] = set()
    xetra_path = resolve_preferred_csv(input_dir, "universum_xetra.csv")
    if xetra_path is not None:
        with xetra_path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                i = (r.get("isin") or "").strip().upper()
                if i:
                    xetra_isins.add(i)

    # Bestehende EU-Summary fuer MIC-Vorher-Vergleich laden
    old_eu_summary: dict[str, Any] = {}
    old_eu_sum_path = input_dir / "universum_eu_summary.json"
    if old_eu_sum_path.exists():
        try:
            old_eu_summary = json.loads(old_eu_sum_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_eu_summary = {}

    eu_files = sorted(
        p for p in input_dir.iterdir()
        if p.is_file() and is_eu_universe_file(p.name)
    )

    all_stats: list[FileStats] = []
    all_changes: list[ChangeRecord] = []
    all_issues: list[IssueRecord] = []
    all_isins_by_file: dict[str, set[str]] = {}

    for csv_path in eu_files:
        filename = csv_path.name
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or SCHEMA_COLUMNS_DEFAULT)
            rows = list(reader)

        if add_welle2_cols:
            for col in WELLE2_EXTRA_COLUMNS:
                if col not in fieldnames:
                    fieldnames.append(col)

        st = FileStats(file=filename, role="eu", rows_before=len(rows))
        st.types_before = dict(sorted(Counter((r.get("security_type") or "").strip().lower() for r in rows).items()))
        st.mics_before = dict(sorted(Counter((r.get("mic") or "").strip().upper() for r in rows).items()))
        st.unknown_before = st.types_before.get("unbekannt", 0)

        for idx, row in enumerate(rows, start=1):
            clean_eu_row(
                filename, idx, row,
                dk_fund_type=dk_fund_type,
                madrid_growth_mic=madrid_growth_mic,
                madrid_latibex_mic=madrid_latibex_mic,
                luxse_mtf_mic=luxse_mtf_mic,
                fix_mxp=fix_mxp,
                add_welle2_cols=add_welle2_cols,
                firds_names=firds_names,
                changes=all_changes,
                issues=all_issues,
                stats=st,
            )

        # Sicherheits-Assertion: KEINE stillen Loeschungen!
        st.rows_after = len(rows)
        assert st.rows_after == st.rows_before, f"Zeilenverlust in {filename}: {st.rows_before} -> {st.rows_after}"

        st.types_after = dict(sorted(Counter((r.get("security_type") or "").strip().lower() for r in rows).items()))
        st.mics_after = dict(sorted(Counter((r.get("mic") or "").strip().upper() for r in rows).items()))
        st.unknown_after = st.types_after.get("unbekannt", 0)
        st.operating_mic = choose_operating_mic(filename, st.mics_after)

        isin_counts = Counter((r.get("isin") or "").strip().upper() for r in rows if (r.get("isin") or "").strip())
        st.with_isin = sum(isin_counts.values())
        st.unique_isin = len(isin_counts)
        st.in_file_dup_isins = st.with_isin - st.unique_isin
        all_isins_by_file[filename] = set(isin_counts.keys())
        st.isin_overlap_xetra = len(all_isins_by_file[filename] & xetra_isins)
        st.with_cik = sum(1 for r in rows if (r.get("cik") or "").strip())
        st.with_sector = sum(1 for r in rows if (r.get("sector") or "").strip())
        st.with_hq = sum(1 for r in rows if (r.get("hq_city") or r.get("hq_country") or "").strip())

        for dup_isin, cnt in sorted(isin_counts.items()):
            if cnt > 1:
                all_issues.append(IssueRecord(filename, dup_isin, "", "", "in_file_isin_duplicate",
                                              f"ISIN kommt {cnt}x in Datei vor (nicht geloescht – Deduplizierung ueber canonical_listing)"))

        all_stats.append(st)

        if not dry_run:
            if in_place and backup_dir is not None:
                bkp = backup_dir / filename
                if not bkp.exists():
                    shutil.copy2(csv_path, bkp)
            out_csv = output_dir / filename
            with out_csv.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: row.get(k, "") for k in fieldnames})

    # US- & Xetra-Summary rebuild + Drift-Analyse
    new_us_summary, us_drift = rebuild_us_summary(input_dir)
    new_eu_summary = build_eu_summary(all_stats, all_isins_by_file, old_eu_summary)

    run_meta = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "dry-run" if dry_run else ("in-place" if in_place else "copy-to-output-dir"),
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "dk_fund_type": dk_fund_type,
        "firds_names_loaded": len(firds_names),
        "files_processed": len(all_stats),
        "total_rows_before": sum(s.rows_before for s in all_stats),
        "total_rows_after": sum(s.rows_after for s in all_stats),
        "total_changes": len(all_changes),
        "total_issues": len(all_issues),
    }

    report_json: dict[str, Any] = {
        "meta": run_meta,
        "files": [st.__dict__ for st in all_stats],
        "changes_by_rule": dict(sorted(Counter(c.rule_id for c in all_changes).items())),
        "issues_by_type": dict(sorted(Counter(i.issue_type for i in all_issues).items())),
        "us_summary_drift": us_drift,
        "eu_summary_before_totals": {
            "total_entries": old_eu_summary.get("total_entries"),
            "total_stammaktie": old_eu_summary.get("total_stammaktie"),
            "total_etf": old_eu_summary.get("total_etf"),
        } if old_eu_summary else {},
        "eu_summary_after_totals": {
            "total_entries": new_eu_summary["total_entries"],
            "total_by_type": new_eu_summary["total_by_type"],
            "unique_isin_all": new_eu_summary["unique_isin_all"],
            "isin_in_multiple_files": new_eu_summary["isin_in_multiple_files"],
        },
    }

    report_md = render_markdown_report(
        run_meta, all_stats, all_changes, all_issues, us_drift, old_eu_summary, new_eu_summary
    )

    # Reports schreiben (auch bei dry_run in output_dir!)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "eu_cleanup_report.json").write_text(
        json.dumps(report_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "eu_cleanup_report.md").write_text(report_md, encoding="utf-8")

    with (output_dir / "eu_cleanup_changes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "row_index", "isin", "ticker", "company_name", "field", "old_value", "new_value", "rule_id"])
        for c in all_changes:
            w.writerow([c.file, c.row_index, c.isin, c.ticker, c.company_name, c.field, c.old_value, c.new_value, c.rule_id])

    with (output_dir / "eu_cleanup_issues.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "isin", "ticker", "company_name", "issue_type", "detail"])
        for iss in all_issues:
            w.writerow([iss.file, iss.isin, iss.ticker, iss.company_name, iss.issue_type, iss.detail])

    if not dry_run:
        (output_dir / "universum_eu_summary.json").write_text(
            json.dumps(new_eu_summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if new_us_summary is not None:
            (output_dir / "universum_summary_enriched.json").write_text(
                json.dumps(new_us_summary, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    return report_json


# ---------------------------------------------------------------------------
# Selbsttest (ausschliesslich SYNTHETISCH_TEST, inkl. Idempotenz-Beweis!)
# ---------------------------------------------------------------------------

def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SCHEMA_COLUMNS_DEFAULT, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = {k: "" for k in SCHEMA_COLUMNS_DEFAULT}
            out.update(r)
            w.writerow(out)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def run_self_test() -> int:
    print("=== clean_eu_universe.py – Synthetischer Selbsttest (DATA_ORIGIN=SYNTHETISCH_TEST) ===")
    with tempfile.TemporaryDirectory() as tmp:
        raw_dir = Path(tmp) / "raw"
        out1_dir = Path(tmp) / "cleaned_run1"
        out2_dir = Path(tmp) / "cleaned_run2"
        raw_dir.mkdir()

        # 1. Madrid: leere MICs + SOCIMI als stammaktie + MXP-Hinweis
        _write_csv(raw_dir / "universum_bme_madrid.csv", [
            {"company_name": "SYNTHETISCH_TEST 1NKEMIA", "ticker": "IKM", "mic": "", "exchange_country": "ES", "isin": "ES0156303002", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "segment:MTF/BMEGrowth"},
            {"company_name": "SYNTHETISCH_TEST BANCO LATIBEX", "ticker": "XNOR", "mic": "", "exchange_country": "ES", "isin": "MXP370711014", "currency": "MXP", "security_type": "stammaktie", "is_primary_listing": "", "dual_listing_note": "segment:Latibex"},
            {"company_name": "SYNTHETISCH_TEST LAR RETAIL", "ticker": "SCGLR", "mic": "", "exchange_country": "ES", "isin": "ES0105961009", "currency": "EUR", "sector": "Real Estate Services / SOCIMI (REITS)", "security_type": "stammaktie", "dual_listing_note": "segment:MTF/BMEScaleUp"},
            {"company_name": "SYNTHETISCH_TEST INDITEX", "ticker": "ITX", "mic": "XMAD", "exchange_country": "ES", "isin": "ES0148396007", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "segment:SIBE"},
        ])

        # 2. Mailand: ETFP vs MTAA vs BGEM
        _write_csv(raw_dir / "universum_euronext_milan.csv", [
            {"company_name": "SYNTHETISCH_TEST AMUNDI ETF", "ticker": "ETF1", "mic": "ETFP", "exchange_country": "IT", "isin": "IE00B4L5Y983", "currency": "EUR", "security_type": "etf", "source": "https://live.euronext.com/data/etfs-milan/download"},
            {"company_name": "SYNTHETISCH_TEST ENI", "ticker": "ENI", "mic": "MTAA", "exchange_country": "IT", "isin": "IT0003132476", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-milan/download"},
            {"company_name": "SYNTHETISCH_TEST 3M BGEM", "ticker": "1MMM", "mic": "BGEM", "exchange_country": "IT", "isin": "US88579Y1010", "currency": "EUR", "security_type": "stammaktie", "is_primary_listing": "", "dual_listing_note": "segment:Euronext Global Equity Market"},
        ])

        # 3. Sofia: ABUL/ZBUL/GBUL + CIOIES unbekannt + REIT als stammaktie
        _write_csv(raw_dir / "universum_bse_sofia.csv", [
            {"company_name": "SYNTHETISCH_TEST Activa Balanced ETF", "ticker": "ACTB", "mic": "ZBUL", "exchange_country": "BG", "isin": "BG9000019075", "currency": "EUR", "security_type": "unbekannt", "ticker_history_note": "segment=Exchange Traded Products Segment; cfi=CIOIES"},
            {"company_name": "SYNTHETISCH_TEST Concord Fund-7", "ticker": "CCR7", "mic": "ZBUL", "exchange_country": "BG", "isin": "BG9000008169", "currency": "EUR", "security_type": "unbekannt", "ticker_history_note": "segment=Exchange Traded Products Segment; cfi=CIOIRS"},
            {"company_name": "SYNTHETISCH_TEST Emirates Properties REIT", "ticker": "EMPR", "mic": "ABUL", "exchange_country": "BG", "isin": "BG1100144077", "currency": "EUR", "security_type": "stammaktie", "ticker_history_note": "segment=Equities Segment; cfi=ESVUFR"},
            {"company_name": "SYNTHETISCH_TEST Beam Co /in liquidation/", "ticker": "BDT", "mic": "GBUL", "exchange_country": "BG", "isin": "BG1100003190", "currency": "EUR", "security_type": "stammaktie", "ticker_history_note": "segment=beam Equities; cfi=ESVUFR"},
        ])

        # 4. Zypern: XCYS + XECM + Closed End + Dup ISIN + U+FFFD
        _write_csv(raw_dir / "universum_cse_zypern.csv", [
            {"company_name": "SYNTHETISCH_TEST Demetra Holdings Plc", "ticker": "DEM", "mic": "XCYS", "exchange_country": "CY", "isin": "CY0005350216", "currency": "EUR", "sector": "Closed End Investments", "security_type": "stammaktie"},
            {"company_name": "SYNTHETISCH_TEST NET INFO PLC", "ticker": "NETIN", "mic": "XCYS", "exchange_country": "CY", "isin": "CY0106391119", "currency": "EUR", "sector": "Software", "security_type": "stammaktie"},
            {"company_name": "SYNTHETISCH_TEST NET INFO Plc", "ticker": "", "mic": "XECM", "exchange_country": "CY", "isin": "CY0106391119", "currency": "EUR", "security_type": "stammaktie"},
            {"company_name": "King\ufffds Head Development Plc", "ticker": "", "mic": "XECM", "exchange_country": "CY", "isin": "CY0108630514", "currency": "EUR", "security_type": "stammaktie"},
        ])

        # 5. LuxSE: leeres MIC + GDS/GDR/FDR + SICAV-RAIF + Preferred + SUSP
        _write_csv(raw_dir / "universum_luxse_luxemburg.csv", [
            {"company_name": "ALCHIP TECHNOLOGIES LIMITED", "ticker": "", "mic": "", "exchange_country": "LU", "isin": "US0137412021", "currency": "USD", "security_type": "stammaktie", "dual_listing_note": "segment:Euro MTF/MFL;instrument:AlchipTechnol Reg S GDS;subtype:GDS;status:ADMI"},
            {"company_name": "AMBUJA CEMENTS LIMITED", "ticker": "", "mic": "", "exchange_country": "LU", "isin": "US02336R2004", "currency": "USD", "security_type": "stammaktie", "listing_status": "active", "dual_listing_note": "segment:Euro MTF/MFL;instrument:AmbujaCements GDR;subtype:GDR;status:SUSP"},
            {"company_name": "SES S.A.", "ticker": "", "mic": "XLUX", "exchange_country": "LU", "isin": "LU0088087324", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "segment:Bourse de Luxembourg/MFX;instrument:SES FDR;subtype:FDR;status:ADMI"},
            {"company_name": "PARTNERS GROUP DIRECT EQUITY IV, SICAV-RAIF", "ticker": "", "mic": "", "exchange_country": "LU", "isin": "LU1999871434", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "segment:Euro MTF/MFL;subtype:ACT;status:ADMI"},
            {"company_name": "STRATEGY INC", "ticker": "", "mic": "", "exchange_country": "LU", "isin": "US5949728464", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "segment:Euro MTF/MFL;instrument:Strategy Series A Perpetual Stream Preferred Securities;subtype:ACT;status:ADMI"},
        ])

        # 6. Amsterdam: ETP / Physical Gold ETC / Truncated ETF / Warrant / Normal Stock
        _write_csv(raw_dir / "universum_euronext_amsterdam.csv", [
            {"company_name": "21Shares Bitcoin ETP", "ticker": "ABTC", "mic": "XAMC", "exchange_country": "NL", "isin": "CH0454664001", "currency": "USD", "security_type": "unbekannt", "source": "https://live.euronext.com/data/etfs-amsterdam/download"},
            {"company_name": "Wisdom Tree Physical Gold", "ticker": "PHAU", "mic": "XAMS", "exchange_country": "NL", "isin": "JE00B1VS3770", "currency": "EUR", "security_type": "unbekannt", "source": "https://live.euronext.com/data/etfs-amsterdam/download"},
            {"company_name": "WisdomTree Gold and Precious Metals UCITS ETF - USD Acc", "ticker": "WTPM", "mic": "XAMS", "exchange_country": "NL", "isin": "IE0000RZCP41", "currency": "EUR", "security_type": "unbekannt", "source": "https://live.euronext.com/data/etfs-amsterdam/download"},
            {"company_name": "iSh $ Overnight Rate Swap USD Acc", "ticker": "DCSH", "mic": "XAMC", "exchange_country": "NL", "isin": "IE00069Q7MY9", "currency": "USD", "security_type": "unbekannt", "source": "https://live.euronext.com/data/etfs-amsterdam/download"},
            {"company_name": "iShares Bitcoin ETP", "ticker": "BTCN", "mic": "XAMC", "exchange_country": "NL", "isin": "XS2940466316", "currency": "USD", "security_type": "unbekannt", "source": "https://live.euronext.com/data/etfs-amsterdam/download"},
            {"company_name": "AZERION WARRANTS", "ticker": "AZRNW", "mic": "XAMS", "exchange_country": "NL", "isin": "NL00150007A0", "currency": "EUR", "security_type": "unbekannt", "source": "https://live.euronext.com/data/stocks-amsterdam/download"},
            {"company_name": "ASML HOLDING", "ticker": "ASML", "mic": "XAMS", "exchange_country": "NL", "isin": "NL0010273215", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-amsterdam/download"},
            {"company_name": "LENZING TEST NON US CIK", "ticker": "LEN", "mic": "XAMS", "exchange_country": "NL", "isin": "AT0000644505", "cik": "0000920760", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-amsterdam/download"},
        ])

        # 7. Paris: BSA-Warrants (unbekannt & stammaktie) + Operating Stock
        _write_csv(raw_dir / "universum_euronext_paris.csv", [
            {"company_name": "AB SCIENCE BSA 25", "ticker": "ABSBS", "mic": "ALXP", "exchange_country": "FR", "isin": "FR00140118Z8", "currency": "EUR", "security_type": "unbekannt", "source": "https://live.euronext.com/data/stocks-paris/download"},
            {"company_name": "AB SCIENCE BSAAU25", "ticker": "ABBSA", "mic": "ALXP", "exchange_country": "FR", "isin": "FR0014011S49", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-paris/download"},
            {"company_name": "DRONEVOLTBS2031", "ticker": "DV31", "mic": "ALXP", "exchange_country": "FR", "isin": "FR001401ARU9", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-paris/download"},
            {"company_name": "LOGIC INSTR BS", "ticker": "LOGBS", "mic": "ALXP", "exchange_country": "FR", "isin": "FR001401C4F1", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-paris/download"},
            {"company_name": "PLANT ADVANCED BS", "ticker": "PATBS", "mic": "ALXP", "exchange_country": "FR", "isin": "FR0011844067", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-paris/download"},
            {"company_name": "LVMH", "ticker": "MC", "mic": "XPAR", "exchange_country": "FR", "isin": "FR0000121014", "currency": "EUR", "security_type": "stammaktie", "source": "https://live.euronext.com/data/stocks-paris/download"},
        ])

        # 8. LSE: Investment Trusts vs Operating Asset Manager vs GBX
        _write_csv(raw_dir / "universum_lse_london_nicht_eu.csv", [
            {"company_name": "ABERDEEN ASIA FOCUS PLC", "ticker": "AAS", "mic": "XLON", "exchange_country": "GB", "isin": "GB00BMF19B58", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "ABERDEEN ASIAN INCOME FUND LIMITED", "ticker": "AAIF", "mic": "XLON", "exchange_country": "GB", "isin": "GB00B0P6J834", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "ABERDEEN EQUITY INCOME TRUST PLC", "ticker": "AEI", "mic": "XLON", "exchange_country": "GB", "isin": "GB0006039597", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "ABERDEEN NEW INDIA INVESTMENT TRUST PLC", "ticker": "ANII", "mic": "XLON", "exchange_country": "GB", "isin": "GB0006048770", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "ABERDEEN GROUP PLC", "ticker": "ABDN", "mic": "XLON", "exchange_country": "GB", "isin": "GB00BF8Q6K64", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "3I GROUP PLC", "ticker": "III", "mic": "XLON", "exchange_country": "GB", "isin": "GB00B1YW4409", "currency": "GBX", "sector": "Financials", "security_type": "stammaktie"},
            {"company_name": "SEGRO PLC REIT", "ticker": "SGRO", "mic": "XLON", "exchange_country": "GB", "isin": "GB00B5ZN1N88", "currency": "GBX", "sector": "Real Estate", "security_type": "stammaktie"},
        ])

        # 9. Kopenhagen: Investmentfonds vs echter UCITS ETF + '?' Encoding
        _write_csv(raw_dir / "universum_nasdaq_kopenhagen.csv", [
            {"company_name": "BankInvest Danske Aktier A", "ticker": "", "mic": "XCSE", "exchange_country": "DK", "isin": "DK0016060346", "currency": "DKK", "security_type": "etf", "dual_listing_note": "cfi:CEOIES", "source": "https://firds.esma.europa.eu/firds/FULINS_C_20261219_01of01.zip"},
            {"company_name": "Maj Invest UCITS ETF Asian Tech", "ticker": "", "mic": "XCSE", "exchange_country": "DK", "isin": "DK0064867386", "currency": "DKK", "security_type": "etf", "dual_listing_note": "cfi:CEOGES", "source": "https://firds.esma.europa.eu/firds/FULINS_C_20261219_01of01.zip"},
            {"company_name": "?rsted A/S", "ticker": "", "mic": "XCSE", "exchange_country": "DK", "isin": "DK0060094928", "currency": "DKK", "security_type": "stammaktie", "dual_listing_note": "cfi:ESVUFN", "source": "https://firds.esma.europa.eu/firds/FULINS_E_20261219_01of02.zip"},
        ])

        # 10. Island: '?' Encoding + synthetisches lokales FIRDS-XML-ZIP zur Wiederherstellung
        _write_csv(raw_dir / "universum_nasdaq_island.csv", [
            {"company_name": "?sar hf.", "ticker": "", "mic": "XICE", "exchange_country": "IS", "isin": "IS0000026193", "currency": "ISK", "security_type": "stammaktie", "dual_listing_note": "cfi:ESVUFR", "source": "https://firds.esma.europa.eu/firds/FULINS_E_20261219_01of02.zip"},
            {"company_name": "Bl?a L?ni? hf.", "ticker": "", "mic": "XICE", "exchange_country": "IS", "isin": "IS0000036101", "currency": "ISK", "security_type": "stammaktie", "dual_listing_note": "cfi:ESVUFR", "source": "https://firds.esma.europa.eu/firds/FULINS_E_20261219_01of02.zip"},
            {"company_name": "Klappir Gr?nar Lausnir hf.", "ticker": "", "mic": "FNIS", "exchange_country": "IS", "isin": "IS0000029171", "currency": "EUR", "security_type": "stammaktie", "dual_listing_note": "cfi:ESNUFR", "source": "https://firds.esma.europa.eu/firds/FULINS_E_20261219_01of02.zip"},
        ])

        # 11. Prag: historische CS-ISIN
        _write_csv(raw_dir / "universum_pse_prag.csv", [
            {"company_name": "ENERGOAQUA, a.s.", "ticker": "ENRGA", "mic": "XPRA", "exchange_country": "CZ", "isin": "CS0008419750", "currency": "CZK", "security_type": "stammaktie"},
        ])

        # 12. Bukarest: Units + SIF
        _write_csv(raw_dir / "universum_bvb_bukarest.csv", [
            {"company_name": "FONDUL PROPRIETATEA", "ticker": "FP", "mic": "XBSE", "exchange_country": "RO", "isin": "ROFPTAACNOR5", "currency": "RON", "security_type": "stammaktie"},
            {"company_name": "FONDUL DE INVESTITII ALTERNATIVE STK EMERGENT", "ticker": "STK", "mic": "XBSE", "exchange_country": "RO", "isin": "ROFIIN000015", "currency": "RON", "security_type": "unbekannt", "ticker_history_note": "segment=Regulated Market; category=Units"},
        ])

        # 13. Alte EU-Summary mit fehlerhaften MICs + US-Summary mit CIK-Drift
        (raw_dir / "universum_eu_summary.json").write_text(json.dumps({
            "exchanges": [
                {"file": "universum_bme_madrid.csv", "mic": ""},
                {"file": "universum_euronext_milan.csv", "mic": "ETFP"},
                {"file": "universum_bse_sofia.csv", "mic": "ABUL"},
                {"file": "universum_cse_zypern.csv", "mic": "XECM"},
            ],
            "total_entries": 44, "total_stammaktie": 29, "total_etf": 3,
        }), encoding="utf-8")

        _write_csv(raw_dir / "universum_nyse_american_enriched.csv", [
            {"company_name": "SYNTH US AM 1", "ticker": "USA1", "mic": "XASE", "exchange_country": "US", "cik": "0001111111", "sector": "Tech", "hq_country": "US", "security_type": "stammaktie"},
            {"company_name": "SYNTH US AM 2", "ticker": "USA2", "mic": "XASE", "exchange_country": "US", "cik": "0002222222", "sector": "Health", "hq_country": "US", "security_type": "stammaktie"},
        ])
        (raw_dir / "universum_summary_enriched.json").write_text(json.dumps({
            "fetched_at": "2026-12-25T20:33:37Z",
            "exchanges": {
                "universum_nyse_american.csv": {"rows": 2, "with_cik": 0, "with_sector": 0, "with_hq": 0, "with_isin": 0},
            }
        }), encoding="utf-8")

        # Synthetisches FIRDS-XML-ZIP (UTF-8) fuer Island-Test
        firds_zip = Path(tmp) / "FULINS_E_SYNTH.zip"
        xml_payload = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<BizData><Pyld><Document><FinInstrmRptgRefDataDltaRpt>'
            '<RefData><FinInstrmGnlAttrbts>'
            '<Id>IS0000026193</Id><FullNm>Össur hf. (TEST)</FullNm>'
            '</FinInstrmGnlAttrbts></RefData>'
            '<RefData><FinInstrmGnlAttrbts>'
            '<Id>DK0060094928</Id><FullNm>Ørsted A/S</FullNm>'
            '</FinInstrmGnlAttrbts></RefData>'
            '</FinInstrmRptgRefDataDltaRpt></Document></Pyld></BizData>'
        ).encode("utf-8")
        with zipfile.ZipFile(firds_zip, "w") as zf:
            zf.writestr("FULINS_E_SYNTH.xml", xml_payload)

        # ---- RUN 1 ----
        rep1 = run_cleanup(raw_dir, out1_dir, firds_zips=[firds_zip])
        assert rep1["meta"]["total_rows_before"] == rep1["meta"]["total_rows_after"]

        # Pruefungen Run 1
        mad = _read_csv(out1_dir / "universum_bme_madrid.csv")
        assert all(r["mic"] == "XMAD" for r in mad), f"Madrid MIC Fehler: {mad}"
        assert mad[1]["is_primary_listing"] == "nein"
        assert mad[2]["security_type"] == "reit"

        mil = _read_csv(out1_dir / "universum_euronext_milan.csv")
        assert mil[2]["is_primary_listing"] == "nein"

        sof = _read_csv(out1_dir / "universum_bse_sofia.csv")
        assert sof[0]["security_type"] == "etf"
        assert sof[1]["security_type"] == "investment_fund"
        assert sof[2]["security_type"] == "reit"

        cyp = _read_csv(out1_dir / "universum_cse_zypern.csv")
        assert len(cyp) == 4  # Duplikat NICHT geloescht!
        assert cyp[0]["security_type"] == "cef_bdc"

        lux = _read_csv(out1_dir / "universum_luxse_luxemburg.csv")
        assert lux[0]["mic"] == "EMTF" and lux[0]["security_type"] == "adr"
        assert lux[1]["listing_status"] == "suspended" and lux[1]["security_type"] == "adr"
        assert lux[2]["mic"] == "XLUX" and lux[2]["security_type"] == "adr"
        assert lux[3]["security_type"] == "investment_fund"
        assert lux[4]["security_type"] == "vorzugsaktie"

        ams = _read_csv(out1_dir / "universum_euronext_amsterdam.csv")
        assert ams[0]["security_type"] == "etn"       # 21Shares Bitcoin ETP
        assert ams[1]["security_type"] == "etc"       # Wisdom Tree Physical Gold
        assert ams[2]["security_type"] == "etf"       # WisdomTree Gold ... UCITS ETF!
        assert ams[3]["security_type"] == "etf"       # iSh $ Overnight Rate Swap
        assert ams[4]["security_type"] == "etn"       # iShares Bitcoin ETP (vor iShares-ETF!)
        assert ams[5]["security_type"] == "warrant_right"
        assert ams[6]["security_type"] == "stammaktie"
        assert rep1["issues_by_type"]["non_us_cik_violation"] == 1  # LEN-Regressions-Alarm!

        par = _read_csv(out1_dir / "universum_euronext_paris.csv")
        assert all(par[i]["security_type"] == "warrant_right" for i in range(5))
        assert par[5]["security_type"] == "stammaktie"

        lse = _read_csv(out1_dir / "universum_lse_london_nicht_eu.csv")
        assert all(lse[i]["security_type"] == "cef_bdc" for i in range(4))
        assert lse[4]["security_type"] == "stammaktie"  # ABERDEEN GROUP PLC bleibt Aktie!
        assert lse[5]["security_type"] == "stammaktie"  # 3I GROUP PLC bleibt Aktie!
        assert lse[6]["security_type"] == "reit"

        dk = _read_csv(out1_dir / "universum_nasdaq_kopenhagen.csv")
        assert dk[0]["security_type"] == "investment_fund"
        assert dk[1]["security_type"] == "etf"
        assert dk[2]["company_name"] == "Ørsted A/S"

        isl = _read_csv(out1_dir / "universum_nasdaq_island.csv")
        assert isl[0]["company_name"] == "Össur hf. (TEST)"  # Verlustfrei aus FIRDS-ZIP!
        assert isl[1]["company_name"] == "Bl?a L?ni? hf."    # NICHT geraten!

        ro = _read_csv(out1_dir / "universum_bvb_bukarest.csv")
        assert ro[0]["security_type"] == "cef_bdc"
        assert ro[1]["security_type"] == "investment_fund"

        # Summary-MICs & US-CIK-Drift pruefen
        eu_sum = json.loads((out1_dir / "universum_eu_summary.json").read_text(encoding="utf-8"))
        mics_sum = {e["file"]: e["mic"] for e in eu_sum["exchanges"]}
        assert mics_sum["universum_bme_madrid.csv"] == "XMAD"
        assert mics_sum["universum_euronext_milan.csv"] == "XMIL"
        assert mics_sum["universum_bse_sofia.csv"] == "ZBUL"
        assert mics_sum["universum_cse_zypern.csv"] == "XCYS"
        assert mics_sum["universum_luxse_luxemburg.csv"] == "XLUX"

        us_sum = json.loads((out1_dir / "universum_summary_enriched.json").read_text(encoding="utf-8"))
        assert us_sum["totals_us"]["with_cik"] == 2
        assert rep1["us_summary_drift"][0]["cik_delta"] == 2

        # ---- RUN 2 (IDEMPOTENZ-CHECK!) ----
        shutil.copy2(raw_dir / "universum_nyse_american_enriched.csv", out1_dir / "universum_nyse_american_enriched.csv")
        rep2 = run_cleanup(out1_dir, out2_dir, firds_zips=[firds_zip])
        assert rep2["meta"]["total_changes"] == 0, f"NICHT idempotent! Run 2 hatte {rep2['meta']['total_changes']} Aenderungen: {rep2['changes_by_rule']}"
        for p in sorted(out1_dir.glob("universum_*.csv")):
            if "nyse_american" in p.name:
                continue
            assert p.read_bytes() == (out2_dir / p.name).read_bytes(), f"Byte-Drift in {p.name} bei Run 2!"

        print("  [OK] MIC-Korrekturen (Madrid/Mailand/Sofia/Zypern/LuxSE)")
        print("  [OK] Typ-Klassifizierung (Amsterdam-ETP/ETC/ETF, Paris-BSA, LSE-Trusts, LuxSE-GDR/SICAV/Pref, DK-Fonds, BG/CY/RO/ES)")
        print("  [OK] Island/DK UTF-8 FIRDS-Restore ohne Raten")
        print("  [OK] Duplikate erhalten (0 stille Loeschungen), CS-ISIN & LEN-CIK-Alarme aktiv")
        print("  [OK] US-Summary CIK-Drift korrekt neu berechnet (0 -> 2)")
        print("  [OK] Idempotenz-Test Run 1 -> Run 2: 0 Aenderungen, byte-identische CSVs!")
        print(f"  Run 1 Statistik: {rep1['meta']['files_processed']} Dateien, {rep1['meta']['total_changes']} Aenderungen, {rep1['meta']['total_issues']} Issues")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Idempotentes EU-Daten-Bereinigungsskript + US-Summary-Rebuild")
    p.add_argument("--input-dir", type=Path, default=Path("."), help="Ordner mit universum_*.csv Dateien")
    p.add_argument("--output-dir", type=Path, default=None, help="Ausgabeordner (Standard: <input-dir>/cleaned)")
    p.add_argument("--in-place", action="store_true", help="CSVs & Summaries direkt im input-dir aktualisieren")
    p.add_argument("--backup-dir", type=Path, default=None, help="Backup-Ordner bei --in-place")
    p.add_argument("--dry-run", action="store_true", help="Keine CSVs/Summaries schreiben, nur Reports erzeugen")
    p.add_argument("--dk-fund-type", default="investment_fund", help="Zieltyp fuer offene Fonds (Standard: investment_fund)")
    p.add_argument("--madrid-growth-mic", default="XMAD", help="MIC fuer leere BMEGrowth/BMEScaleUp-Zeilen")
    p.add_argument("--madrid-latibex-mic", default="XMAD", help="MIC fuer leere Latibex-Zeilen")
    p.add_argument("--luxse-mtf-mic", default="EMTF", help="MIC fuer leere LuxSE Euro-MTF-Zeilen (vor Einsatz pruefen!)")
    p.add_argument("--fix-mxp", action="store_true", help="Legacy-Waehrungscode MXP in MXN umschreiben")
    p.add_argument("--add-welle2-cols", action="store_true", help="Optional 4 Welle-2-Normalisierungsspalten anhaengen")
    p.add_argument("--firds-zip", type=Path, action="append", default=[], help="Lokales ESMA-FIRDS-ZIP fuer UTF-8-Namens-Restore (mehrfach angebbar)")
    p.add_argument("--run-self-test", action="store_true", help="Fuehrt den synthetischen Selbsttest inkl. Idempotenz-Check aus")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.run_self_test:
        return run_self_test()
    out_dir = args.output_dir or (args.input_dir / "cleaned")
    rep = run_cleanup(
        args.input_dir,
        out_dir,
        dry_run=args.dry_run,
        in_place=args.in_place,
        backup_dir=args.backup_dir,
        dk_fund_type=args.dk_fund_type,
        madrid_growth_mic=args.madrid_growth_mic,
        madrid_latibex_mic=args.madrid_latibex_mic,
        luxse_mtf_mic=args.luxse_mtf_mic,
        fix_mxp=args.fix_mxp,
        add_welle2_cols=args.add_welle2_cols,
        firds_zips=args.firds_zip,
    )
    m = rep["meta"]
    print(
        f"Fertig ({m['mode']}): {m['files_processed']} Dateien, "
        f"{m['total_rows_before']}->{m['total_rows_after']} Zeilen, "
        f"{m['total_changes']} Aenderungen, {m['total_issues']} offene Issues. "
        f"Report: {Path(m['output_dir']) / 'eu_cleanup_report.md'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
