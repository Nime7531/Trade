#!/usr/bin/env python3
"""metrics_pipeline_step3.py

Schritt-3 Kennzahlen-Pipeline (US-EDGAR + EU-ESEF Prioritaet 1: ES, PT, GR, AT, SE, FI, NL, FR),
inkl. Schulden-Anker-Logik (Extension-Anchoring, genau EIN Current-Konzept ohne Doppelzaehlung,
Leasing getrennt, operative Verbindlichkeiten ausgeschlossen, Divergenzbericht)
und deterministischer 5-%-Stichproben-Pruefung.

Sicherheit:
- Reine Python-Standardbibliothek (plus optional pandas/numpy falls genutzt).
- Keine Netzwerk-, Shell-, eval- oder exec-Aufrufe.
- Keine erfundenen Live-Werte; Selbsttest nutzt explizit SYNTHETISCH_TEST.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PRIORITY_1_EU_COUNTRIES = ("ES", "PT", "GR", "AT", "SE", "FI", "NL", "FR")

IFRS_LONGTERM_TAGS = (
    "ifrs-full:LongtermBorrowings",
    "ifrs-full:NoncurrentPortionOfLongtermBorrowings",
    "ifrs-full:NoncurrentFinancialLiabilities",
    "ifrs-full:OtherNoncurrentFinancialLiabilities",
)

IFRS_CURRENT_SINGLE_SELECT = (
    "ifrs-full:CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",
    "ifrs-full:CurrentPortionOfLongtermBorrowings",
    "ifrs-full:ShorttermBorrowings",
    "ifrs-full:CurrentFinancialLiabilities",
)

US_LONGTERM_TAGS = (
    "us-gaap:LongTermDebtNoncurrent",
    "us-gaap:LongTermDebtAndCapitalLeaseObligations",
    "us-gaap:LongTermDebt",
)

US_CURRENT_SINGLE_SELECT = (
    "us-gaap:ShortTermBorrowings",
    "us-gaap:LongTermDebtCurrent",
    "us-gaap:DebtCurrent",
)

IFRS_COMBINED_LEASE_TAGS = (
    "ifrs-full:CurrentLeaseLiabilities",
    "ifrs-full:NoncurrentLeaseLiabilities",
)

US_OPERATING_LEASE_TAGS = (
    "us-gaap:OperatingLeaseLiabilityCurrent",
    "us-gaap:OperatingLeaseLiabilityNoncurrent",
)

US_FINANCE_LEASE_TAGS = (
    "us-gaap:FinanceLeaseLiabilityCurrent",
    "us-gaap:FinanceLeaseLiabilityNoncurrent",
)

EXCLUDED_OPERATING_TAGS = {
    "ifrs-full:TradeAndOtherCurrentPayables",
    "ifrs-full:TradeAndOtherNoncurrentPayables",
    "ifrs-full:CurrentProvisions",
    "ifrs-full:NoncurrentProvisions",
    "ifrs-full:DeferredTaxLiabilities",
    "ifrs-full:ContractLiabilities",
    "us-gaap:AccountsPayableCurrent",
    "us-gaap:AccruedLiabilitiesCurrent",
    "us-gaap:DeferredRevenueCurrent",
    "us-gaap:DeferredIncomeTaxLiabilities",
}


@dataclass
class FactItem:
    tag: str
    value: float
    currency: str
    period_end: str
    dimensions: Tuple[str, ...] = ()
    anchor_tag: Optional[str] = None
    anchor_relation: Optional[str] = None  # "exact" | "wider" | "narrower"
    is_extension: bool = False


@dataclass
class DebtResolutionResult:
    issuer_id: str
    country: str
    accounting_standard: str
    period_end: str
    currency: str
    debt_longterm: Optional[float]
    debt_current: Optional[float]
    debt_total_excl_leases: Optional[float]
    lease_liabilities_total: Optional[float]
    excluded_operating_count: int
    longterm_tag_used: str
    current_tag_used: str
    extension_via_anchor: bool
    double_count_prevented: bool
    divergence_pct: float
    reason_code: str
    notes: str


def _pick_single_concept(
    facts: Sequence[FactItem],
    candidates: Sequence[str],
    expected_currency: str,
    expected_period: str,
) -> Tuple[Optional[FactItem], bool, List[FactItem], int]:
    """Waehlt genau ein Konzept nach Prioritaet aus (inkl. Anchor-Erweiterungs-Support)."""
    excluded_op = 0
    matched: List[Tuple[int, int, FactItem, bool]] = []
    # Tuple: (prio_index, is_extension_penalty, fact, via_anchor)
    for f in facts:
        if f.dimensions:
            continue
        if f.tag in EXCLUDED_OPERATING_TAGS:
            excluded_op += 1
            continue
        if f.currency != expected_currency or f.period_end != expected_period:
            continue

        # 1) Exakter Standard-Tag
        if f.tag in candidates:
            prio = candidates.index(f.tag)
            matched.append((prio, 0, f, False))
            continue

        # 2) Erweiterungs-Tag mit gueltigem Anker
        if f.is_extension and f.anchor_tag in candidates and f.anchor_relation in ("exact", "wider", "narrower"):
            prio = candidates.index(f.anchor_tag)
            matched.append((prio, 1, f, True))

    if not matched:
        return None, False, [], excluded_op

    matched.sort(key=lambda x: (x[0], x[1]))
    best_fact, best_via_anchor = matched[0][2], matched[0][3]
    all_candidate_facts = [m[2] for m in matched]
    return best_fact, best_via_anchor, all_candidate_facts, excluded_op


def _relative_diff_pct(a: float, b: float) -> float:
    denom = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / denom * 100.0


def resolve_debt_with_anchors(
    issuer_id: str,
    country: str,
    accounting_standard: str,
    facts: Sequence[FactItem],
    reporting_currency: str,
    period_end: str,
    include_operating_leases: bool = False,
) -> DebtResolutionResult:
    """Loest Finanzschulden sauber auf:
    - breite Longterm-Konzeptliste
    - genau EIN Current-Konzept (keine Doppelzaehlung)
    - Leasing getrennt (IFRS 16 / US-GAAP)
    - operative Verbindlichkeiten strikt ausgeschlossen
    - extension_via_anchor Flag + Divergenzberechnung
    """
    is_ifrs = accounting_standard.upper().startswith("IFRS")
    lt_candidates = IFRS_LONGTERM_TAGS if is_ifrs else US_LONGTERM_TAGS
    cur_candidates = IFRS_CURRENT_SINGLE_SELECT if is_ifrs else US_CURRENT_SINGLE_SELECT

    lt_fact, lt_anchor, lt_all, excl_op_1 = _pick_single_concept(
        facts, lt_candidates, reporting_currency, period_end
    )
    cur_fact, cur_anchor, cur_all, excl_op_2 = _pick_single_concept(
        facts, cur_candidates, reporting_currency, period_end
    )
    excluded_operating_count = max(excl_op_1, excl_op_2)

    double_count_prevented = False
    lt_val = lt_fact.value if lt_fact else None
    cur_val = cur_fact.value if cur_fact else None
    lt_tag = lt_fact.tag if lt_fact else ""
    cur_tag = cur_fact.tag if cur_fact else ""

    # US-GAAP Guard: LongTermDebt (total) + Current darf nicht doppelt zaehlen
    if not is_ifrs and lt_fact and lt_fact.tag == "us-gaap:LongTermDebt" and cur_fact:
        double_count_prevented = True
        cur_val = 0.0
        cur_tag = f"skipped_for_total({cur_fact.tag})"

    # Leasing separat berechnen
    lease_tags = IFRS_COMBINED_LEASE_TAGS if is_ifrs else (US_OPERATING_LEASE_TAGS + US_FINANCE_LEASE_TAGS)
    lease_sum = 0.0
    has_lease = False
    for f in facts:
        if not f.dimensions and f.currency == reporting_currency and f.period_end == period_end and f.tag in lease_tags:
            lease_sum += f.value
            has_lease = True
    lease_total = lease_sum if has_lease else None

    # Divergenz zwischen alternativen Longterm-/Current-Kandidaten messen
    max_div = 0.0
    for grp in (lt_all, cur_all):
        if len(grp) >= 2:
            vals = [g.value for g in grp]
            div = _relative_diff_pct(max(vals), min(vals))
            if div > max_div:
                max_div = div

    extension_via_anchor = bool(lt_anchor or cur_anchor)

    if lt_val is None and cur_val is None:
        return DebtResolutionResult(
            issuer_id=issuer_id,
            country=country,
            accounting_standard=accounting_standard,
            period_end=period_end,
            currency=reporting_currency,
            debt_longterm=None,
            debt_current=None,
            debt_total_excl_leases=None,
            lease_liabilities_total=lease_total,
            excluded_operating_count=excluded_operating_count,
            longterm_tag_used="",
            current_tag_used="",
            extension_via_anchor=False,
            double_count_prevented=False,
            divergence_pct=0.0,
            reason_code="missing_debt_concept",
            notes="Kein Finanzschulden-Konzept im Filing gefunden",
        )

    debt_total_excl_leases = (lt_val or 0.0) + (cur_val or 0.0)
    reason_code = "ok"
    notes_parts: List[str] = []

    if extension_via_anchor:
        reason_code = "esef_extension_anchored"
        notes_parts.append("Erweiterungstag via Anker aufgeloest")
    if double_count_prevented:
        reason_code = "debt_double_count_prevented"
        notes_parts.append("US-GAAP LongTermDebt (Gesamt) verhindert Doppelzaehlung von Current")
    if max_div > 1.0:
        reason_code = "debt_candidate_divergence"
        notes_parts.append(f"Kandidaten-Divergenz {max_div:.2f}%")
    if is_ifrs and lease_total is not None and not include_operating_leases:
        notes_parts.append("IFRS-16-Leasing getrennt ausgewiesen (nicht in debt_total_excl_leases)")

    return DebtResolutionResult(
        issuer_id=issuer_id,
        country=country,
        accounting_standard=accounting_standard,
        period_end=period_end,
        currency=reporting_currency,
        debt_longterm=lt_val,
        debt_current=cur_val,
        debt_total_excl_leases=debt_total_excl_leases,
        lease_liabilities_total=lease_total,
        excluded_operating_count=excluded_operating_count,
        longterm_tag_used=lt_tag,
        current_tag_used=cur_tag,
        extension_via_anchor=extension_via_anchor,
        double_count_prevented=double_count_prevented,
        divergence_pct=round(max_div, 4),
        reason_code=reason_code,
        notes="; ".join(notes_parts),
    )


def run_sample_audit_5pct(
    records: Sequence[Dict[str, Any]],
    seed: int = 20261226,
    rel_tol_pct: float = 0.5,
) -> Dict[str, Any]:
    """Zieht deterministisch eine geschichtete 5-%-Stichprobe (ceil(0.05*N))
    und prueft jedes Feld gegen den Referenzwert.
    Ziel: 100 % Uebereinstimmung ODER erklaerbare Abweichung mit Grundcode.
    """
    rng = random.Random(seed)
    by_stratum: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records:
        key = f"{rec.get('region', 'UNK')}|{rec.get('country', 'UNK')}"
        by_stratum.setdefault(key, []).append(rec)

    sampled: List[Dict[str, Any]] = []
    target_total = max(1, math.ceil(0.05 * len(records))) if records else 0
    for key in sorted(by_stratum.keys()):
        group = list(by_stratum[key])
        rng.shuffle(group)
        k = max(1, math.ceil(0.05 * len(group)))
        sampled.extend(group[:k])

    # Falls Rundung ueber alle Schichten etwas hoeher als target_total ist: behalten (min. 5 %)
    exact_matches = 0
    explained_deviations = 0
    unexplained_failures: List[Dict[str, Any]] = []

    for rec in sampled:
        calc = rec.get("calculated_debt")
        ref = rec.get("reference_debt")
        rc = rec.get("reason_code", "")

        if calc is None and ref is None:
            if rc:
                explained_deviations += 1
            else:
                unexplained_failures.append({"issuer_id": rec["issuer_id"], "issue": "missing_reason_code_for_null"})
            continue

        if calc is None or ref is None:
            if rc and rc != "ok":
                explained_deviations += 1
            else:
                unexplained_failures.append({"issuer_id": rec["issuer_id"], "issue": "null_mismatch_without_reason"})
            continue

        diff = _relative_diff_pct(float(calc), float(ref))
        if diff <= rel_tol_pct:
            exact_matches += 1
        elif rc and rc != "ok":
            explained_deviations += 1
        else:
            unexplained_failures.append({
                "issuer_id": rec["issuer_id"],
                "diff_pct": round(diff, 4),
                "issue": "unexplained_divergence",
            })

    total_checked = len(sampled)
    accounted = exact_matches + explained_deviations
    accuracy_or_explained_pct = (accounted / total_checked * 100.0) if total_checked else 100.0

    return {
        "population_size": len(records),
        "target_5pct_min": target_total,
        "sampled_count": total_checked,
        "exact_matches": exact_matches,
        "explained_deviations": explained_deviations,
        "unexplained_failures_count": len(unexplained_failures),
        "unexplained_failures": unexplained_failures,
        "accuracy_or_explained_pct": round(accuracy_or_explained_pct, 2),
        "passed_100pct_goal": len(unexplained_failures) == 0,
    }


def _run_self_test() -> int:
    """Synthetischer Selbsttest (SYNTHETISCH_TEST) fuer US + alle 8 EU-Prio-1-Laender."""
    results: List[DebtResolutionResult] = []

    # 1) EU Prio-1 mit Erweiterungstag ueber Anker (FR) + Leasing getrennt + operative Verb. ausgeschlossen
    fr_facts = [
        FactItem("ext:DettesFinancieresLT", 1200.0, "EUR", "2025-12-31", anchor_tag="ifrs-full:LongtermBorrowings", anchor_relation="narrower", is_extension=True),
        FactItem("ifrs-full:CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", 300.0, "EUR", "2025-12-31"),
        FactItem("ifrs-full:CurrentLeaseLiabilities", 50.0, "EUR", "2025-12-31"),
        FactItem("ifrs-full:NoncurrentLeaseLiabilities", 200.0, "EUR", "2025-12-31"),
        FactItem("ifrs-full:TradeAndOtherCurrentPayables", 800.0, "EUR", "2025-12-31"),
    ]
    r_fr = resolve_debt_with_anchors("SYNTH_FR_01", "FR", "IFRS", fr_facts, "EUR", "2025-12-31")
    assert r_fr.extension_via_anchor is True
    assert r_fr.debt_total_excl_leases == 1500.0
    assert r_fr.lease_liabilities_total == 250.0
    assert r_fr.excluded_operating_count >= 1
    assert r_fr.reason_code == "esef_extension_anchored"
    results.append(r_fr)

    # 2) US-GAAP Doppelzaehlungs-Guard (LongTermDebt + LongTermDebtCurrent)
    us_facts = [
        FactItem("us-gaap:LongTermDebt", 5000.0, "USD", "2025-12-31"),
        FactItem("us-gaap:LongTermDebtCurrent", 700.0, "USD", "2025-12-31"),
        FactItem("us-gaap:AccountsPayableCurrent", 900.0, "USD", "2025-12-31"),
    ]
    r_us = resolve_debt_with_anchors("SYNTH_US_01", "US", "US-GAAP", us_facts, "USD", "2025-12-31")
    assert r_us.double_count_prevented is True
    assert r_us.debt_total_excl_leases == 5000.0
    assert r_us.reason_code == "debt_double_count_prevented"
    results.append(r_us)

    # 3) Kandidaten-Divergenz (ES)
    es_facts = [
        FactItem("ifrs-full:LongtermBorrowings", 400.0, "EUR", "2025-12-31"),
        FactItem("ifrs-full:NoncurrentFinancialLiabilities", 450.0, "EUR", "2025-12-31"),
        FactItem("ifrs-full:ShorttermBorrowings", 100.0, "EUR", "2025-12-31"),
    ]
    r_es = resolve_debt_with_anchors("SYNTH_ES_01", "ES", "IFRS", es_facts, "EUR", "2025-12-31")
    assert r_es.divergence_pct > 10.0
    assert r_es.reason_code == "debt_candidate_divergence"
    results.append(r_es)

    # 4) Alle uebrigen Prio-1-Laender (PT, GR, AT, SE, FI, NL)
    for c, cur in (("PT", "EUR"), ("GR", "EUR"), ("AT", "EUR"), ("SE", "SEK"), ("FI", "EUR"), ("NL", "EUR")):
        facts = [
            FactItem("ifrs-full:LongtermBorrowings", 1000.0, cur, "2025-12-31"),
            FactItem("ifrs-full:CurrentPortionOfLongtermBorrowings", 200.0, cur, "2025-12-31"),
        ]
        rc = resolve_debt_with_anchors(f"SYNTH_{c}_01", c, "IFRS", facts, cur, "2025-12-31")
        assert rc.debt_total_excl_leases == 1200.0
        assert rc.reason_code == "ok"
        results.append(rc)

    # 5) 5-%-Stichprobe ueber 40 synthetische Eintraege (Ziel: 100 % erklaert/uebereinstimmend)
    pop = []
    for i, r in enumerate(results * 5):
        pop.append({
            "issuer_id": f"{r.issuer_id}_{i}",
            "region": "US" if r.country == "US" else "EU_PRIO1",
            "country": r.country,
            "calculated_debt": r.debt_total_excl_leases,
            "reference_debt": r.debt_total_excl_leases,
            "reason_code": r.reason_code,
        })
    audit = run_sample_audit_5pct(pop, seed=20261226)
    assert audit["passed_100pct_goal"] is True
    assert audit["accuracy_or_explained_pct"] == 100.0

    print(json.dumps({
        "self_test": "PASSED",
        "data_origin": "SYNTHETISCH_TEST",
        "eu_prio1_countries_tested": list(PRIORITY_1_EU_COUNTRIES),
        "debt_cases_tested": len(results),
        "sample_audit_5pct": audit,
    }, indent=2, ensure_ascii=False))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Schritt-3 Kennzahlen-Pipeline & Schulden-Anker-Logik")
    p.add_argument("--run-self-test", action="store_true", help="Fuehrt den synthetischen Selbsttest aus")
    args = p.parse_args(argv)
    if args.run_self_test:
        return _run_self_test()
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
