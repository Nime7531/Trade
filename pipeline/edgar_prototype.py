"""EDGAR-Prototyp Stufe 1: Fundamentaldaten + Kennzahlen fuer Ankerunternehmen.
Quelle: SEC EDGAR companyfacts (kostenlos, Point-in-Time ueber filed-Datum).
Kein Preis -> nur fundamentale Kennzahlen; Bewertungskennzahlen folgen mit Kursquelle.
"""
import csv, glob, json, math, os, time, urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "edgar_raw"; RAW.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "data" / "prototype"; OUT.mkdir(parents=True, exist_ok=True)
UA = "TradeAnalyseTool nico05spirit@gmail.com"

ANCHORS = ["AAPL","MSFT","NVDA","AMZN","GOOGL","GOOG","META","BRK.B","AVGO","TSLA",
"JPM","WMT","LLY","V","MA","UNH","XOM","COST","HD","PG","JNJ","NFLX","CRM","AMD",
"BABA","TSM","ASML","NVO","SAP","SHOP","ORCL","ADBE","CSCO","PEP","KO","MCD","ABT",
"TMO","ACN","LIN","DIS","VZ","CMCSA","PFE","INTC","QCOM","TXN","AMGN","HON","IBM"]

# Konzept -> priorisierte XBRL-Tags (us-gaap, dann ifrs-full, dann dei)
CONCEPTS = {
 "revenue": ["Revenues","RevenueFromContractWithCustomerExcludingAssessedTax","SalesRevenueNet","RevenueFromContractWithCustomerIncludingAssessedTax","Revenue","RevenueFromContractsWithCustomers"],
 "gross_profit": ["GrossProfit"],
 "cost_of_revenue": ["CostOfRevenue","CostOfGoodsAndServicesSold"],
 "ebit": ["OperatingIncomeLoss","ProfitLossFromOperatingActivities"],
 "interest_expense": ["InterestExpense","InterestExpenseDebt","FinanceCosts"],
 "tax": ["IncomeTaxExpenseBenefit","IncomeTaxExpenseContinuingOperations"],
 "net_income": ["NetIncomeLoss","ProfitLossAttributableToOwnersOfParent","ProfitLoss"],
 "eps_diluted": ["EarningsPerShareDiluted","DilutedEarningsLossPerShare"],
 "eps_basic": ["EarningsPerShareBasic","BasicEarningsLossPerShare"],
 "depreciation": ["DepreciationDepletionAndAmortization","DepreciationAndAmortization","Depreciation","AmortizationOfIntangibleAssets","DepreciationAmortizationAndAccretionNet","DepreciationAndAmortisationExpense"],
 "cfo": ["NetCashProvidedByUsedInOperatingActivities","NetCashProvidedByUsedInOperatingActivitiesContinuingOperations","CashFlowsFromUsedInOperatingActivities"],
 "capex": ["PaymentsToAcquirePropertyPlantAndEquipment","PaymentsToAcquireProductiveAssets","PurchaseOfPropertyPlantAndEquipment"],
 "dividends_paid": ["PaymentsOfDividendsCommonStock","PaymentsOfDividends","DividendsPaid"],
 "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
 "issuance": ["ProceedsFromIssuanceOfCommonStock"],
 "sbc": ["ShareBasedCompensation"],
 "cash": ["CashAndCashEquivalentsAtCarryingValue","CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents","CashAndCashEquivalents"],
 "receivables": ["AccountsReceivableNetCurrent","ReceivablesNetCurrent","TradeAndOtherCurrentReceivables"],
 "inventory": ["InventoryNet","Inventories"],
 "goodwill": ["Goodwill"],
 "assets": ["Assets"],
 "assets_current": ["AssetsCurrent","CurrentAssets"],
 "liabilities_current": ["LiabilitiesCurrent","CurrentLiabilities"],
 "liabilities": ["Liabilities"],
 "debt_current": ["DebtCurrent","LongTermDebtCurrent","ShortTermBorrowings"],
 "debt_longterm": ["LongTermDebtNoncurrent","LongTermDebt","NoncurrentBorrowings"],
 "equity": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest","StockholdersEquity","Equity"],
 "minority": ["MinorityInterest","NoncontrollingInterest"],
 "shares_outstanding": ["EntityCommonStockSharesOutstanding","CommonStockSharesOutstanding"],
 "shares_diluted_avg": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}
FLOW = {"revenue","gross_profit","cost_of_revenue","ebit","interest_expense","tax","net_income",
"eps_diluted","eps_basic","depreciation","cfo","capex","dividends_paid","buybacks","issuance","sbc"}
CASHFLOW_CUMULATIVE = {"cfo","capex","dividends_paid","buybacks","issuance"}

def load_universe():
    rows = {}
    for f in glob.glob(str(ROOT/"data"/"universe_enriched"/"universum_*.csv")):
        if "xetra" in f: continue
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r["ticker"] in ANCHORS and r["cik"]:
                rows[r["ticker"]] = r
    return rows

def fetch_facts(cik):
    path = RAW / f"CIK{cik}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                                 headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            import gzip; data = gzip.decompress(data)
    path.write_bytes(data)
    time.sleep(0.25)  # hoeflich: max ~4 Req/Sek
    return json.loads(data)

def concept_facts(facts_json, concept, currency=None):
    """Fakten des Tags mit dem juengsten Periodenende (Tag-Wechsel!),
    USD-Einheit bevorzugt, Berichtswaehrung sonst uebernommen."""
    taxonomies = facts_json.get("facts", {})
    cands = []
    for prio, tag in enumerate(CONCEPTS[concept]):
        for tax in ("us-gaap", "ifrs-full", "dei"):
            node = taxonomies.get(tax, {}).get(tag)
            if not node: continue
            for unit, entries in node.get("units", {}).items():
                if unit == "pure": continue
                if currency and not (unit == currency or unit == currency + "/shares" or unit == "shares"): continue
                out = [{**e, "tag": tag, "unit": unit} for e in entries
                       if "end" in e and "val" in e]
                if not out: continue
                latest = max(e["end"] for e in out)
                cands.append((latest, prio, unit, out))
    if not cands: return []
    max_latest = max(c[0] for c in cands)
    # Tags mit fast aktuellem Periodenende: Prioritaet schlaegt Aktualitaet
    # (Gesamtertrag Revenues statt engerem Vertragsertrag, NetIncomeLoss statt ProfitLoss).
    # Veraltete Tags (Tag-Wechsel, z. B. NVDA/PFE) fallen durch das 120-Tage-Fenster.
    eligible = [c for c in cands if (d(max_latest) - d(c[0])).days <= 120]
    eligible.sort(key=lambda c: (c[1], not c[2].startswith("USD"), c[0]))
    return eligible[0][3]

def d(s): return date.fromisoformat(s)

def ttm_value(entries, cumulative):
    """TTM aus Quartalswerten; kumulierte Cashflows werden differenziert."""
    # nur 10-Q/10-K/20-F/40-F, Dauer plausibel, neuestes filed je Periode
    by_period = {}
    for e in entries:
        if e.get("form") not in ("10-Q","10-K","20-F","40-F"): continue
        if "start" not in e: continue
        dur = (d(e["end"]) - d(e["start"])).days
        if not (60 <= dur <= 380): continue
        key = (e["start"], e["end"])
        if key not in by_period or e.get("filed","") > by_period[key].get("filed",""):
            by_period[key] = {**e, "dur": dur}
    periods = sorted(by_period.values(), key=lambda x: x["end"])
    if not periods: return None, "keine_perioden"
    latest_end = periods[-1]["end"]
    if cumulative:
        # Jahreswert (Dauer ~365) mit groesstem end = TTM-Anker; sonst YTD + Vorjahr - Vorjahres-YTD
        annual = [p for p in periods if p["dur"] >= 300]
        ytd = [p for p in periods if p["dur"] < 300]
        if ytd and (not annual or ytd[-1]["end"] > annual[-1]["end"]):
            latest = ytd[-1]["end"]
            cur = max((p for p in ytd if p["end"] == latest), key=lambda p: p["dur"])
            prev_annual = [p for p in annual if p["end"] < cur["end"]
                           and abs((d(cur["start"]) - d(p["end"])).days) <= 120]
            # Vorjahres-YTD: gleicher Monat/Tag ein Jahr frueher, aehnliche Dauer
            prior_ytd = [p for p in ytd if abs((d(cur["end"])-d(p["end"])).days-365) <= 20 and abs(p["dur"]-cur["dur"]) <= 20]
            if prev_annual and prior_ytd:
                return cur["val"] + prev_annual[-1]["val"] - prior_ytd[-1]["val"], "ttm_ytd"
            return None, "ttm_unvollstaendig"
        if annual: return annual[-1]["val"], "jahr"
        return None, "kein_jahr"
    # GuV-TTM wie Cashflow: GJ + YTD - Vorjahres-YTD (Q4 wird nicht als Quartal getaggt!)
    annual = [p for p in periods if p["dur"] >= 300]
    # YTD-Kandidaten: Dauer 60-300, Start am GJ-Beginn (nahe annual-Start oder Quartalsraster)
    ytd = [p for p in periods if 60 <= p["dur"] < 300]
    if ytd and (not annual or ytd[-1]["end"] > annual[-1]["end"]):
        latest = ytd[-1]["end"]
        cur = max((p for p in ytd if p["end"] == latest), key=lambda p: p["dur"])
        # cur muss YTD sein: Dauer >120 (Halbjahr/9M) oder Q1 mit GJ-Start
        prev_annual = [p for p in annual if p["end"] < cur["end"]
                       and abs((d(cur["start"]) - d(p["end"])).days) <= 120]
        prior_ytd = [p for p in ytd if abs((d(cur["end"])-d(p["end"])).days-365) <= 20 and abs(p["dur"]-cur["dur"]) <= 20]
        if prev_annual and prior_ytd and cur["dur"] > 120:
            return cur["val"] + prev_annual[-1]["val"] - prior_ytd[-1]["val"], "ttm_ytd"
        if prev_annual and prior_ytd and cur["dur"] <= 120:
            # Q1: nur wenn cur am GJ-Beginn startet (Start kurz nach prev_annual-Ende)
            if abs((d(cur["start"]) - d(prev_annual[-1]["end"])).days) <= 10:
                return cur["val"] + prev_annual[-1]["val"] - prior_ytd[-1]["val"], "ttm_ytd"
    if annual and (not ytd or annual[-1]["end"] >= ytd[-1]["end"]):
        return annual[-1]["val"], "jahr"
    # YTD neuer als Jahresanker, aber TTM nicht konstruierbar (Anker fehlt/alt):
    # ehrlich kein Wert statt veraltetem Jahreswert als TTM.
    return None, "ttm_unvollstaendig"

def latest_balance(entries):
    cand = [e for e in entries if e.get("form") in ("10-Q","10-K","20-F","40-F")]
    if not cand: return None, "keine_perioden"
    cand.sort(key=lambda e: (e["end"], e.get("filed","")))
    return cand[-1]["val"], cand[-1]["end"]

def safe_div(a, b, positive_denominator=False):
    if a is None or b in (None, 0): return None
    if positive_denominator and b <= 0: return None
    return a / b

def main():
    universe = load_universe()
    print(f"Anker im Universum mit CIK: {len(universe)}/{len(ANCHORS)}",
          "fehlend:", [t for t in ANCHORS if t not in universe])
    rows, coverage = [], {c: 0 for c in CONCEPTS}
    for ticker in ANCHORS:
        u = universe.get(ticker)
        if not u: continue
        facts = fetch_facts(u["cik"])
        vals, notes = {}, {}
        rev_entries = concept_facts(facts, "revenue")
        currency = rev_entries[0]["unit"].split("/")[0] if rev_entries else "USD"
        for concept in CONCEPTS:
            entries = concept_facts(facts, concept, currency)
            if concept in FLOW:
                vals[concept], notes[concept] = ttm_value(entries, concept in CASHFLOW_CUMULATIVE)
            else:
                vals[concept], notes[concept] = latest_balance(entries)
            if vals[concept] is not None: coverage[concept] += 1
        if vals["gross_profit"] is None and vals["revenue"] is not None and vals["cost_of_revenue"] is not None:
            gp = vals["revenue"] - vals["cost_of_revenue"]
            # Guard: Bruttogewinn darf nicht kleiner als EBIT sein (Perioden-/Tag-Mismatch)
            if vals["ebit"] is None or gp >= vals["ebit"]:
                vals["gross_profit"] = gp
        if vals["gross_profit"] is not None and vals["ebit"] is not None and vals["gross_profit"] < vals["ebit"]:
            vals["gross_profit"] = None  # unplausibel -> leer statt falsch
        ebitda = None
        if vals["ebit"] is not None and vals["depreciation"] is not None:
            ebitda = vals["ebit"] + vals["depreciation"]
        fcf = None
        if vals["cfo"] is not None and vals["capex"] is not None:
            fcf = vals["cfo"] - abs(vals["capex"])
        equity_common = vals["equity"]
        if equity_common is not None and vals["minority"]:
            equity_common = equity_common - vals["minority"]
        debt = None
        if vals["debt_current"] is not None or vals["debt_longterm"] is not None:
            debt = (vals["debt_current"] or 0) + (vals["debt_longterm"] or 0)
        row = {
            "ticker": ticker, "company": u["company_name"], "cik": u["cik"],
            "sector": u["sector"], "type": u["security_type"], "reporting_currency": currency,
            "revenue_ttm": vals["revenue"], "net_income_ttm": vals["net_income"],
            "eps_diluted_ttm": vals["eps_diluted"], "ebit_ttm": vals["ebit"],
            "ebitda_ttm": ebitda, "cfo_ttm": vals["cfo"], "capex_ttm": vals["capex"],
            "fcf_ttm": fcf, "cash": vals["cash"], "debt": debt,
            "equity": equity_common, "assets": vals["assets"],
            "shares_outstanding": (vals["shares_outstanding"] if vals["shares_outstanding"] else None),
            "shares_quality": ("invalid_zero" if vals["shares_outstanding"] == 0 else
                ("mismatch" if vals["shares_outstanding"] and vals["net_income"] and vals["eps_diluted"]
                 and abs(vals["shares_outstanding"] - vals["net_income"]/vals["eps_diluted"]) / abs(vals["net_income"]/vals["eps_diluted"]) > 0.20
                 else "ok")),
            "gross_margin": safe_div(vals["gross_profit"], vals["revenue"]),
            "ebit_margin": safe_div(vals["ebit"], vals["revenue"]),
            "net_margin": safe_div(vals["net_income"], vals["revenue"]),
            "fcf_margin": safe_div(fcf, vals["revenue"]),
            "roe": safe_div(vals["net_income"], equity_common, True),
            "roa": safe_div(vals["net_income"], vals["assets"]),
            "cash_conversion": safe_div(vals["cfo"], vals["net_income"], True),
            "accruals": safe_div((vals["net_income"]-vals["cfo"]) if None not in (vals["net_income"], vals["cfo"]) else None, vals["assets"]),
            "capex_intensity": safe_div(abs(vals["capex"]) if vals["capex"] is not None else None, vals["revenue"]),
            "net_debt_ebitda": safe_div((debt-vals["cash"]) if None not in (debt, vals["cash"]) else None, ebitda, True),
            "interest_coverage": safe_div(vals["ebit"], abs(vals["interest_expense"]) if vals["interest_expense"] else None),
            "current_ratio": safe_div(vals["assets_current"], vals["liabilities_current"]),
            "payout_ratio": safe_div(abs(vals["dividends_paid"]) if vals["dividends_paid"] is not None else None, vals["net_income"], True),
            "buyback_balance": (abs(vals["buybacks"] or 0) - (vals["issuance"] or 0) - (vals["sbc"] or 0)) if vals["buybacks"] is not None else None,
            "revenue_basis": notes["revenue"], "cfo_basis": notes["cfo"],
        }
        rows.append(row)
        print(ticker, "Umsatz TTM", vals["revenue"], notes["revenue"], "| EPS", vals["eps_diluted"], "| FCF", fcf)
    fields = list(rows[0].keys())
    with open(OUT/"anker_kennzahlen.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "anchors": len(rows),
              "coverage": {c: f"{coverage[c]}/{len(rows)}" for c in CONCEPTS}}
    (OUT/"anker_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
