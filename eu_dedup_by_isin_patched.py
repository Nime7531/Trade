"""EU-Dedup: eine Zeile je ISIN mit Stammaktien-Listung. Keine Flags gesetzt/erfunden."""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import json
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# Holding-/Domizil-ISIN-Praefixe: kein Rueckschluss von ISIN-Land auf Heimatboerse!
# (Hinweis: MT kann bei Bedarf fuer EU-Replikation ergaenzt werden.)
CONDUIT_ISIN_PREFIXES = frozenset({"IE", "LU", "JE", "GG", "IM", "KY", "BM", "VG", "CY", "NL"})


def choose_representative(isin: str, common: Sequence[Dict[str, str]]) -> Tuple[Dict[str, str], str]:
    """Waehlt den Arbeits-Repraesentanten je ISIN ohne unbestaetigte Primaerflags zu setzen."""
    isin_prefix = isin[:2].upper()
    is_conduit = isin_prefix in CONDUIT_ISIN_PREFIXES
    primary = [r for r in common if (r.get("is_primary_listing") or "") == "ja"]
    home = [] if is_conduit else [r for r in common if (r.get("exchange_country") or "").upper() == isin_prefix]

    if len(primary) == 1:
        return primary[0], "primary_flag_ja_unique"
    if len(primary) > 1:
        return sorted(primary, key=lambda r: r.get("mic", ""))[0], "primary_flag_ja_multiple_needs_check"
    if len(common) == 1:
        return common[0], "single_common_listing_primary_unknown"
    if is_conduit:
        return (
            sorted(common, key=lambda r: (r.get("mic", ""), r.get("ticker", "")))[0],
            "primary_unknown_conduit_isin",
        )
    if len(home) == 1 and (home[0].get("is_primary_listing") or "") != "nein":
        return home[0], "primary_candidate_isin_home_country"
    return (
        sorted(common, key=lambda r: (r.get("mic", ""), r.get("ticker", "")))[0],
        "primary_unknown_multiple_listings",
    )


def run_dedup(base: Path, in_glob: str, out_path: Path, summary_path: Optional[Path] = None) -> Dict:
    """Liest alle passenden EU-Universum-CSVs und schreibt eine deduplizierte ISIN-Tabelle + Summary."""
    rows: List[Dict[str, str]] = []
    pattern = str(base / in_glob)
    for f in sorted(glob.glob(pattern)):
        with open(f, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                r["_file"] = os.path.basename(f)
                rows.append(r)

    by: Dict[str, List[Dict[str, str]]] = collections.defaultdict(list)
    for r in rows:
        if r.get("isin"):
            by[r["isin"]].append(r)

    out: List[Dict] = []
    stats: collections.Counter = collections.Counter()
    for isin, group in sorted(by.items()):
        common = [r for r in group if r.get("security_type") == "stammaktie"]
        if not common:
            continue
        rep, reason = choose_representative(isin, common)
        stats[reason] += 1
        out.append({
            "isin": isin,
            "company_name": rep.get("company_name", ""),
            "name_variants": len({r.get("company_name", "") for r in common}),
            "representative_ticker": rep.get("ticker", ""),
            "representative_mic": rep.get("mic", ""),
            "representative_exchange": rep.get("exchange", ""),
            "representative_country": rep.get("exchange_country", ""),
            "isin_country_prefix": isin[:2],
            "common_listings": len(common),
            "all_listings": len(group),
            "all_mics": ";".join(sorted({r.get("mic", "") for r in group if r.get("mic")})),
            "security_types": ";".join(sorted({r.get("security_type", "") for r in group if r.get("security_type")})),
            "representative_primary_flag": (rep.get("is_primary_listing") or "leer"),
            "primary_flags": ";".join(sorted({(r.get("is_primary_listing") or "leer") for r in common})),
            "dedup_reason_code": reason,
            "source_file": rep["_file"],
        })

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if summary_path is None:
        summary_path = out_path.with_name(f"{out_path.stem}_summary.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "isin", "company_name", "name_variants", "representative_ticker",
        "representative_mic", "representative_exchange", "representative_country",
        "isin_country_prefix", "common_listings", "all_listings", "all_mics",
        "security_types", "representative_primary_flag", "primary_flags",
        "dedup_reason_code", "source_file",
    ]
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()) if out else fieldnames)
        w.writeheader()
        if out:
            w.writerows(out)

    summary = {
        "rows_total": len(rows),
        "unique_isin_all": len(by),
        "dedup_common_isin": len(out),
        "common_rows": sum(1 for r in rows if r.get("security_type") == "stammaktie"),
        "conduit_isin_prefixes": sorted(CONDUIT_ISIN_PREFIXES),
        "reason_codes": dict(stats.most_common()),
        "multi_common": sum(1 for o in out if o["common_listings"] > 1),
        "name_variant_isin": sum(1 for o in out if o["name_variants"] > 1),
    }
    with open(summary_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


def _run_self_test() -> int:
    """Synthetischer Selbsttest (SYNTHETISCH_TEST) fuer Conduit-ISIN-Sperre und CLI-Ausgabe."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        in_dir = base / "data" / "universe_eu2"
        in_dir.mkdir(parents=True)
        src_csv = in_dir / "universum_synth.csv"
        rows = [
            # Conduit-ISIN (NL) mit Zweitlisting in NL und XFRA -> darf NICHT home_country sein!
            {"isin": "NL0000000001", "company_name": "SYNTH Conduit NV", "security_type": "stammaktie",
             "ticker": "CON", "mic": "XAMS", "exchange": "Euronext Amsterdam", "exchange_country": "NL", "is_primary_listing": ""},
            {"isin": "NL0000000001", "company_name": "SYNTH Conduit NV", "security_type": "stammaktie",
             "ticker": "CONG", "mic": "XFRA", "exchange": "Frankfurt", "exchange_country": "DE", "is_primary_listing": "nein"},
            # Nicht-Conduit (AT) -> Heimatkandidat XWBO
            {"isin": "AT0000000002", "company_name": "SYNTH Austria AG", "security_type": "stammaktie",
             "ticker": "AUT", "mic": "XWBO", "exchange": "Wien", "exchange_country": "AT", "is_primary_listing": ""},
            {"isin": "AT0000000002", "company_name": "SYNTH Austria AG", "security_type": "stammaktie",
             "ticker": "AUTG", "mic": "XFRA", "exchange": "Frankfurt", "exchange_country": "DE", "is_primary_listing": "nein"},
            # Conduit (IE) mit amtlichem ja-Flag -> Flag schlaegt Conduit
            {"isin": "IE0000000003", "company_name": "SYNTH Ireland plc", "security_type": "stammaktie",
             "ticker": "IRL", "mic": "XMSM", "exchange": "Euronext Dublin", "exchange_country": "IE", "is_primary_listing": "ja"},
            {"isin": "IE0000000003", "company_name": "SYNTH Ireland plc", "security_type": "stammaktie",
             "ticker": "IRLG", "mic": "XFRA", "exchange": "Frankfurt", "exchange_country": "DE", "is_primary_listing": "nein"},
            # ETF wird ausgeschlossen
            {"isin": "IE0000000004", "company_name": "SYNTH UCITS ETF", "security_type": "etf",
             "ticker": "SETF", "mic": "XETR", "exchange": "Xetra", "exchange_country": "DE", "is_primary_listing": "ja"},
        ]
        with open(src_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

        out_csv = base / "out" / "eu_common_dedup_by_isin.csv"
        summary = run_dedup(base, "data/universe_eu2/universum_*.csv", out_csv)
        summary_file = out_csv.with_name("eu_common_dedup_by_isin_summary.json")
        assert out_csv.exists() and summary_file.exists()
        assert summary["dedup_common_isin"] == 3
        with open(out_csv, encoding="utf-8") as fh:
            by_isin = {r["isin"]: r for r in csv.DictReader(fh)}
        assert by_isin["NL0000000001"]["dedup_reason_code"] == "primary_unknown_conduit_isin"
        assert by_isin["AT0000000002"]["dedup_reason_code"] == "primary_candidate_isin_home_country"
        assert by_isin["AT0000000002"]["representative_mic"] == "XWBO"
        assert by_isin["IE0000000003"]["dedup_reason_code"] == "primary_flag_ja_unique"
        assert "IE0000000004" not in by_isin
        print("eu_dedup_by_isin self-test PASSED (SYNTHETISCH_TEST)")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="EU-Dedup je ISIN fuer Stammaktien (inkl. Conduit-ISIN-Sperre)")
    parser.add_argument("--base", type=Path, help="Basisverzeichnis des Projekts (z. B. ~/workspace/trade-project)")
    parser.add_argument("--in-glob", default="data/universe_eu2/universum_*.csv", help="Relativer Glob unter --base")
    parser.add_argument("--out", type=Path, help="Pfad zur Ausgabe-CSV")
    parser.add_argument("--summary-out", type=Path, default=None, help="Optionaler Pfad zur Summary-JSON")
    parser.add_argument("--run-self-test", action="store_true", help="Fuehrt den synthetischen Selbsttest aus")
    args = parser.parse_args(argv)

    if args.run_self_test:
        return _run_self_test()
    if args.base is None or args.out is None:
        parser.error("Entweder --run-self-test oder --base und --out angeben.")
    run_dedup(args.base.expanduser(), args.in_glob, args.out.expanduser(), args.summary_out.expanduser() if args.summary_out else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
