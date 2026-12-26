"""test_live_quotes_v2_1.py – Mock-Testsuite fuer Finnhub + Sparcero Live-Quotes (MVP v2.1).

Alle Kurse und API-Keys in dieser Datei sind eindeutig als SYNTHETISCH_MOCK
markiert. Es werden KEINE echten API-Keys benoetigt und KEINE externen
Netzwerkverbindungen aufgebaut (lokaler Loopback-Mock-HTTP-Server / Mock-Funktion).

Ausfuehren:
    python test_live_quotes_v2_1.py
    # oder mit pytest:
    pytest -v test_live_quotes_v2_1.py
"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pandas as pd

try:
    import dashboard_core_v2_1 as core
except ImportError:
    import dashboard_core as core  # type: ignore

MOCK_KEY_FINNHUB = "SYNTHETISCH_MOCK_FINNHUB_KEY_0000"
MOCK_KEY_SPARCERO = "SYNTHETISCH_MOCK_SPARCERO_KEY_0000"


def _make_test_isin(prefix11: str) -> str:
    digits_str = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in prefix11.upper()) + "0"
    total = 0
    for idx, ch in enumerate(reversed(digits_str)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    check = (10 - (total % 10)) % 10
    return f"{prefix11.upper()}{check}"


MOCK_ISIN_XETR = _make_test_isin("DE000TEST01")
MOCK_ISIN_XPAR = _make_test_isin("FR000TEST01")
MOCK_ISIN_XLON = _make_test_isin("GB000TEST01")


class FakeClock:
    def __init__(self, start: float = 1_798_243_200.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _MockAPIHandler(BaseHTTPRequestHandler):
    last_headers = {}
    last_path = ""
    mode = "ok"

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        type(self).last_headers = dict(self.headers)
        type(self).last_path = self.path
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if self.mode == "429":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"rate limit"}')
            return
        if self.mode == "401":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"invalid token"}')
            return

        if parsed.path.endswith("/quote"):
            sym = (qs.get("symbol") or [""])[0]
            payload = {
                "c": 245.50 if sym == "AAPL" else 138.25,
                "d": 3.50,
                "dp": 1.4463,
                "h": 246.80,
                "l": 241.90,
                "o": 242.50,
                "pc": 242.00,
                "t": 1798243100,
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        if parsed.path.endswith("/last-prices/") or parsed.path.endswith("/last-prices"):
            pair = (qs.get("pairs") or [""])[0]
            mic, _, isin = pair.partition(":")
            payload = {isin: {mic: {"EUR": {"p": 238.40 if mic == "XETR" else 61.80, "t": 1798242300}}}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()
        self.wfile.write(b'{"error":"not found"}')


class TestLiveQuotesMock(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()

    def test_01_finnhub_parse_and_zero_quote(self):
        ok_q = core.parse_finnhub_quote_payload(
            {"c": 250.0, "d": 5.0, "dp": 2.04, "h": 252.0, "l": 244.0, "o": 246.0, "pc": 245.0, "t": 1798243100},
            symbol="AAPL",
            symbol_key="US:AAPL",
            fetched_at_utc="2026-12-26T00:00:00Z",
        )
        self.assertTrue(ok_q.is_valid)
        self.assertEqual(ok_q.reason_code, "ok")
        self.assertAlmostEqual(ok_q.change, 5.0, places=4)
        self.assertAlmostEqual(ok_q.change_pct, 5.0 / 245.0, places=6)
        self.assertEqual(ok_q.attribution, "Data by Finnhub")
        self.assertEqual(ok_q.delay_minutes, 0)

        zero_q = core.parse_finnhub_quote_payload(
            {"c": 0, "d": None, "dp": None, "h": 0, "l": 0, "o": 0, "pc": 0, "t": 0},
            symbol="UNKNOWNXYZ",
            symbol_key="US:UNKNOWNXYZ",
            fetched_at_utc="2026-12-26T00:00:00Z",
        )
        self.assertFalse(zero_q.is_valid)
        self.assertEqual(zero_q.reason_code, "quote_not_found")

    def test_02_sparcero_parse_eu_delay_attribution_and_gbx(self):
        q_eu = core.parse_sparcero_last_price_payload(
            payload={
                "data": [
                    {"isin": MOCK_ISIN_XPAR, "mic": "XPAR", "last_price": 62.0, "prev_close": 60.0, "currency": "EUR", "timestamp": "2026-12-25T23:45:00Z"},
                    {"isin": MOCK_ISIN_XETR, "mic": "XETR", "last_price": 240.0, "prev_close": 235.0, "currency": "EUR", "timestamp": "2026-12-25T23:45:00Z"},
                ]
            },
            isin=MOCK_ISIN_XETR,
            mic="XETR",
            ticker="SAP",
            region_group="EU",
            symbol_key=f"EU:{MOCK_ISIN_XETR}:XETR",
            fetched_at_utc="2026-12-26T00:00:00Z",
        )
        self.assertTrue(q_eu.is_valid)
        self.assertAlmostEqual(q_eu.price, 240.0)
        self.assertAlmostEqual(q_eu.change_pct, 5.0 / 235.0, places=6)
        self.assertEqual(q_eu.attribution, "Data by Sparcero")
        self.assertEqual(q_eu.delay_minutes, 15)
        self.assertIn("15 Min.", q_eu.delay_notice_de)

        q_gbx = core.parse_sparcero_last_price_payload(
            payload=[{"isin": MOCK_ISIN_XLON, "mic": "XLON", "price": 1525.0, "previous_close": 1500.0, "currency": "GBX", "timestamp": 1798242300}],
            isin=MOCK_ISIN_XLON,
            mic="XLON",
            ticker="TESTL",
            region_group="UK_NON_EU",
            symbol_key=f"EU:{MOCK_ISIN_XLON}:XLON",
            fetched_at_utc="2026-12-26T00:00:00Z",
        )
        self.assertTrue(q_gbx.is_valid)
        self.assertEqual(q_gbx.currency, "GBP")
        self.assertTrue(q_gbx.is_subcurrency_scaled)
        self.assertAlmostEqual(q_gbx.price, 15.25, places=4)
        self.assertAlmostEqual(q_gbx.prev_close, 15.00, places=4)

    def test_03_missing_keys_and_unconfigured_endpoint_do_not_crash(self):
        called = {"count": 0}
        def forbid_http(**kwargs):
            called["count"] += 1
            raise AssertionError("HTTP darf nicht aufgerufen werden!")

        fh = core.FinnhubClient(core.FinnhubConfig(api_key_override=""), http_fn=forbid_http, clock=self.clock)
        sp_no_key = core.SparceroClient(core.SparceroConfig(base_url="https://mock.invalid", api_key_override=""), http_fn=forbid_http, clock=self.clock)
        sp_no_url = core.SparceroClient(core.SparceroConfig(base_url="", api_key_override=MOCK_KEY_SPARCERO), http_fn=forbid_http, clock=self.clock)

        self.assertEqual(fh.fetch_quote("AAPL").reason_code, "api_key_missing")
        self.assertEqual(sp_no_key.fetch_last_price(MOCK_ISIN_XETR, "XETR").reason_code, "api_key_missing")
        self.assertEqual(sp_no_url.fetch_last_price(MOCK_ISIN_XETR, "XETR").reason_code, "api_endpoint_unconfigured")
        self.assertEqual(sp_no_url.fetch_last_price("BADISIN", "XETR").reason_code, "invalid_identifier")
        self.assertEqual(called["count"], 0)

    def test_04_https_security_and_key_redaction(self):
        self.assertTrue(core._is_allowed_url_scheme("https://finnhub.io/api/v1/quote"))
        self.assertTrue(core._is_allowed_url_scheme("http://127.0.0.1:8080/quote"))
        self.assertFalse(core._is_allowed_url_scheme("http://example.com/quote"))

        leaked = f"Fehler bei https://api.test/?token={MOCK_KEY_FINNHUB} und {MOCK_KEY_SPARCERO}"
        clean = core._redact_secret(core._redact_secret(leaked, MOCK_KEY_FINNHUB), MOCK_KEY_SPARCERO)
        self.assertNotIn(MOCK_KEY_FINNHUB, clean)
        self.assertNotIn(MOCK_KEY_SPARCERO, clean)
        self.assertIn("***REDACTED***", clean)

    def test_05_ttl_cache_and_stale_on_error_fallback(self):
        state = {"calls": 0, "fail": False}

        def mock_http(url, headers=None, method="GET", body_bytes=None, timeout_sec=8.0):
            state["calls"] += 1
            if state["fail"]:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return 200, {"c": 100.0 + state["calls"], "pc": 100.0, "t": 1798243100}

        fh = core.FinnhubClient(core.FinnhubConfig(api_key_override=MOCK_KEY_FINNHUB), http_fn=mock_http, clock=self.clock)
        svc = core.LiveQuoteService(finnhub_client=fh, ttl_us_sec=60, ttl_eu_sec=300, error_ttl_sec=30, clock=self.clock)

        q1 = svc.get_quote(ticker="NVDA", region_group="US")
        self.assertTrue(q1.is_valid)
        self.assertFalse(q1.from_cache)
        self.assertEqual(state["calls"], 1)

        self.clock.advance(20)
        q2 = svc.get_quote(ticker="NVDA", region_group="US")
        self.assertTrue(q2.from_cache)
        self.assertFalse(q2.is_stale_cache)
        self.assertEqual(q2.price, q1.price)
        self.assertEqual(state["calls"], 1)

        self.clock.advance(60)
        state["fail"] = True
        q3 = svc.get_quote(ticker="NVDA", region_group="US")
        self.assertTrue(q3.is_valid)
        self.assertTrue(q3.is_stale_cache)
        self.assertEqual(q3.reason_code, "stale_live_quote")
        self.assertEqual(q3.data_origin, "CACHE_STALE_FALLBACK")
        self.assertEqual(q3.price, q1.price)
        self.assertEqual(state["calls"], 2)

        q4 = svc.get_quote(ticker="NVDA", region_group="US")
        self.assertTrue(q4.is_stale_cache)
        self.assertEqual(state["calls"], 2)

        # Nach Ablauf des Fehler-Negativ-Caches und Erholung -> wieder LIVE!
        self.clock.advance(35)
        state["fail"] = False
        q5 = svc.get_quote(ticker="NVDA", region_group="US")
        self.assertTrue(q5.is_valid)
        self.assertFalse(q5.is_stale_cache)
        self.assertEqual(q5.data_origin, "LIVE_API")
        self.assertEqual(state["calls"], 3)

    def test_06_error_codes_timeout_network_parse(self):
        def raise_timeout(**kwargs):
            raise TimeoutError("timed out")
        def bad_json(**kwargs):
            return 200, {"unexpected": "schema"}
        def http_401(**kwargs):
            raise urllib.error.HTTPError(kwargs["url"], 401, "Unauthorized", {}, None)

        sp_to = core.SparceroClient(core.SparceroConfig(base_url="https://mock.invalid", api_key_override=MOCK_KEY_SPARCERO), http_fn=raise_timeout, clock=self.clock)
        sp_js = core.SparceroClient(core.SparceroConfig(base_url="https://mock.invalid", api_key_override=MOCK_KEY_SPARCERO), http_fn=bad_json, clock=self.clock)
        sp_401 = core.SparceroClient(core.SparceroConfig(base_url="https://mock.invalid", api_key_override=MOCK_KEY_SPARCERO), http_fn=http_401, clock=self.clock)

        self.assertEqual(sp_to.fetch_last_price(MOCK_ISIN_XETR, "XETR").reason_code, "api_timeout")
        self.assertEqual(sp_js.fetch_last_price(MOCK_ISIN_XETR, "XETR").reason_code, "api_parse_error")
        self.assertEqual(sp_401.fetch_last_price(MOCK_ISIN_XETR, "XETR").reason_code, "api_auth_error")

    def test_07_real_loopback_http_server_headers_and_routing(self):
        server = HTTPServer(("127.0.0.1", 0), _MockAPIHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            _MockAPIHandler.mode = "ok"
            base = f"http://127.0.0.1:{port}"
            fh = core.FinnhubClient(core.FinnhubConfig(base_url=base, api_key_override=MOCK_KEY_FINNHUB), clock=self.clock)
            sp = core.SparceroClient(core.SparceroConfig(base_url=base, api_key_override=MOCK_KEY_SPARCERO), clock=self.clock)
            svc = core.LiveQuoteService(finnhub_client=fh, sparcero_client=sp, clock=self.clock)

            q_us = svc.get_quote(ticker="AAPL", region_group="US")
            self.assertTrue(q_us.is_valid)
            self.assertAlmostEqual(q_us.price, 245.50)
            self.assertEqual(_MockAPIHandler.last_headers.get("X-Finnhub-Token"), MOCK_KEY_FINNHUB)
            self.assertNotIn(MOCK_KEY_FINNHUB, _MockAPIHandler.last_path)

            q_eu = svc.get_quote(ticker="SAP", isin=MOCK_ISIN_XETR, mic="XETR", region_group="EU")
            self.assertTrue(q_eu.is_valid)
            self.assertAlmostEqual(q_eu.price, 238.40)
            self.assertNotIn("Authorization", _MockAPIHandler.last_headers)
            self.assertIn(f"pairs=XETR%3A{MOCK_ISIN_XETR}", _MockAPIHandler.last_path)
            self.assertIn(f"api_key={MOCK_KEY_SPARCERO}", _MockAPIHandler.last_path)
            self.assertNotIn(MOCK_KEY_SPARCERO, json.dumps(q_eu.__dict__, default=str))
            self.assertEqual(q_eu.attribution, "Data by Sparcero")
            self.assertEqual(q_eu.delay_minutes, 15)

            st_dump = json.dumps(svc.provider_status())
            self.assertNotIn(MOCK_KEY_FINNHUB, st_dump)
            self.assertNotIn(MOCK_KEY_SPARCERO, st_dump)
        finally:
            server.shutdown()
            server.server_close()

    def test_08_cockpit_rows_and_mock_mode_clearly_flagged(self):
        uni = pd.DataFrame([
            {"ticker": "AAPL", "company_name": "Apple Inc.", "isin": "", "mic": "XNAS", "exchange": "NASDAQ", "_region_group": "US", "_currency_norm": "USD", "currency": "USD", "security_type": "stammaktie", "is_primary_listing": "ja", "_has_ticker": True},
            {"ticker": "SAP", "company_name": "SAP SE", "isin": MOCK_ISIN_XETR, "mic": "XETR", "exchange": "Xetra", "_region_group": "EU", "_currency_norm": "EUR", "currency": "EUR", "security_type": "stammaktie", "is_primary_listing": "ja", "_has_ticker": True},
        ])
        cands = core.select_cockpit_candidates(uni)
        self.assertEqual(len(cands), 2)
        svc = core.LiveQuoteService(clock=self.clock)
        quotes = svc.fetch_quotes_batch(cands, mock_mode=True)
        rows = core.build_cockpit_live_rows(cands, quotes)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(q.is_mock and q.data_origin == "SYNTHETISCH_MOCK" for q in quotes))
        self.assertTrue(any("Data by Sparcero" in r["Quelle"] and "15 Min." in r["Verzögerung"] for r in rows))
        self.assertTrue(all(r["Status"] == "MOCK" for r in rows))

    def test_09_regression_existing_core_functions(self):
        self.assertTrue(core.validate_isin("IE00B4L5Y983"))
        self.assertFalse(core.validate_isin("IE00B4L5Y984"))
        self.assertEqual(core.detect_subcurrency("GBX"), ("GBP", 0.01, True))
        self.assertEqual(core.detect_subcurrency("GBp"), ("GBP", 0.01, True))
        self.assertIn("api_key_missing", core.DEFAULT_REASON_CODES)
        self.assertIn("api_endpoint_unconfigured", core.DEFAULT_REASON_CODES)
        lwc = core.render_lightweight_chart_html({"candles": [], "volume": [], "ema20": [], "ema50": [], "ema200": [], "rsi": []}, "TEST <script>")
        self.assertIn("attributionLogo: true", lwc)
        self.assertNotIn("<script>alert", lwc)
        # Grundcode-Formatter + Live-Quote-Formatierung
        self.assertEqual(core.format_metric_with_reason(0.254, "pct_1f", "ok")["display"], "25,4 %")
        self.assertEqual(core.format_metric_with_reason(None, "pct_1f", "api_key_missing")["display"], "KEY?")
        self.assertEqual(core.format_metric_with_reason(None, "pct_1f", "api_endpoint_unconfigured")["display"], "CFG?")


    def test_10_sparcero_official_nested_format_and_defaults(self):
        cfg = core.SparceroConfig.from_env()
        self.assertEqual(cfg.base_url, "https://mifid.sparcero.com/api/1.0")
        self.assertEqual(cfg.last_prices_path, "cgi/last-prices/")
        q = core.parse_sparcero_last_price_payload(
            payload={MOCK_ISIN_XETR: {"XETR": {"EUR": {"p": 181.82, "t": 1798242300}}}},
            isin=MOCK_ISIN_XETR, mic="XETR", ticker="SAP", region_group="EU",
            symbol_key=f"EU:{MOCK_ISIN_XETR}:XETR", fetched_at_utc="2026-12-26T00:00:00Z")
        self.assertTrue(q.is_valid)
        self.assertAlmostEqual(q.price, 181.82)
        self.assertEqual(q.currency, "EUR")
        self.assertEqual(q.attribution, "Data by Sparcero")
        miss = core.parse_sparcero_last_price_payload(
            payload={MOCK_ISIN_XETR: {"XPAR": {"EUR": {"p": 1.0, "t": 1798242300}}}},
            isin=MOCK_ISIN_XETR, mic="XETR", ticker="SAP", region_group="EU",
            symbol_key=f"EU:{MOCK_ISIN_XETR}:XETR", fetched_at_utc="2026-12-26T00:00:00Z")
        self.assertEqual(miss.reason_code, "quote_not_found")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestLiveQuotesMock)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
