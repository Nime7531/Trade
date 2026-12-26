"""trade_dashboard_app.py / trade_dashboard_app_v2_1.py – Streamlit Dashboard (MVP v2.1) fuer Trade.

Start:
    pip install -r requirements_dashboard.txt
    streamlit run trade_dashboard_app_v2_1.py
    # Im Repo nach Umbenennung zu dashboard_core.py / trade_dashboard_app.py:
    streamlit run trade_dashboard_app.py

Umgebungsvariablen fuer Live-Kurse (Keys NIEMALS im Code oder Repo!):
    FINNHUB_API_KEY       US REST /quote (Finnhub Gratis-Konto)
    SPARCERO_API_KEY      EU last-prices per ISIN+MIC (Sparcero)
    SPARCERO_BASE_URL     Verifizierte Basis-URL aus dem eigenen Sparcero-Test
                          (optional: SPARCERO_LAST_PRICES_PATH, SPARCERO_AUTH_HEADER,
                           SPARCERO_AUTH_SCHEME, SPARCERO_PARAM_ISIN,
                           SPARCERO_PARAM_MIC, SPARCERO_USE_POST)

Design-Prinzipien:
- Strikt getrennt von Logik (dashboard_core_v2_1.py bzw. dashboard_core.py).
- Keine gefaelschten Kurse: Live-Abrufe sind Opt-In; ohne Keys/Kurse erscheinen
  ehrliche Grundcodes (KEY?, CFG?, missing_price). Mock-Modus ist explizit OFF.
- Attribution "Data by Sparcero" bei EU-Live-Kursen & im Statusbereich sichtbar.
- Zeitstempel & Verzögerungshinweis "EU: 15 Min. verzögert" bei EU-Quotes.
- Lightweight Charts v5/v4 (Apache 2.0, TradingView-Attribution/Logo STRIKT AN).
- Persoenliche Nutzung, keine Anlageberatung, keine Auto-Trades.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

try:
    import dashboard_core_v2_1 as core
except ImportError:
    import dashboard_core as core  # type: ignore

APP_DIR = Path(__file__).resolve().parent

UNIVERSE_DIRS = core.get_candidate_dirs(
    APP_DIR,
    "TRADE_DATA_DIR",
    ["data/universe_enriched", "data/universe_eu", "data/universe", "data", "."],
)
ANCHOR_DIRS = core.get_candidate_dirs(
    APP_DIR,
    "TRADE_ANCHOR_DIR",
    ["data/prototype", "data", "."],
)
SCORES_DIRS = core.get_candidate_dirs(
    APP_DIR,
    "TRADE_SCORES_DIR",
    ["data/scores", "data/prototype", "data", "."],
)
CONFIG_DIRS = core.get_candidate_dirs(
    APP_DIR,
    "TRADE_CONFIG_DIR",
    ["config", "."],
)
PRICES_DIRS = core.get_candidate_dirs(
    APP_DIR,
    "TRADE_PRICES_DIR",
    ["data/prices", "prices"],
)
STATIC_LWC_PATHS = [
    APP_DIR / "static" / "lightweight-charts.standalone.production.js",
    APP_DIR.parent / "static" / "lightweight-charts.standalone.production.js",
]


@st.cache_data(show_spinner=False)
def cached_load_universe():
    return core.load_universe(UNIVERSE_DIRS)


@st.cache_data(show_spinner=False)
def cached_load_anchors():
    return core.load_anchors(ANCHOR_DIRS)


@st.cache_data(show_spinner=False)
def cached_load_scores():
    return core.load_scores_if_available(SCORES_DIRS)


@st.cache_data(show_spinner=False)
def cached_load_metric_config():
    return core.load_metric_config(CONFIG_DIRS)


@st.cache_data(show_spinner=False)
def cached_load_scoring_config():
    return core.load_scoring_config(CONFIG_DIRS)


@st.cache_data(show_spinner=False)
def cached_load_summaries():
    return core.load_summary_jsons(UNIVERSE_DIRS)


def get_live_quote_service() -> core.LiveQuoteService:
    if "live_quote_service" not in st.session_state:
        st.session_state["live_quote_service"] = core.LiveQuoteService()
    return st.session_state["live_quote_service"]


def read_local_lwc_js() -> Optional[str]:
    p = core.find_first_existing(STATIC_LWC_PATHS)
    if p and p.is_file():
        return p.read_text(encoding="utf-8")
    return None


def fmt_int_de(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def render_live_quote_card(q: core.LiveQuote, metric_cfg: Dict[str, Any]) -> None:
    rc_meta = core.get_reason_meta(q.reason_code, metric_cfg)
    price_txt = core.format_live_quote_price(q)
    ch_txt, ch_color = core.format_live_quote_change(q)
    ts_txt = core.format_timestamp_de(q.quote_timestamp_utc or q.fetched_at_utc)

    badges = []
    if q.is_mock:
        badges.append(core.render_badge_html("MOCK (SYNTHETISCH)", "error", "Keine echten Marktdaten."))
    elif q.is_stale_cache:
        badges.append(core.render_badge_html(f"CACHE ALT ({int(q.cache_age_sec)}s)", "warn", q.error_detail))
    elif q.from_cache:
        badges.append(core.render_badge_html(f"CACHE TTL ({int(q.cache_age_sec)}s)", "info"))
    elif q.is_valid:
        badges.append(core.render_badge_html("LIVE", "ok"))

    if q.delay_minutes > 0:
        badges.append(core.render_badge_html(q.delay_notice_de or core.EU_DELAY_NOTICE_DE, "warn"))
    elif q.delay_notice_de:
        badges.append(core.render_badge_html(q.delay_notice_de, "info"))

    if q.reason_code != "ok":
        badges.append(
            core.render_badge_html(
                f"{rc_meta.get('ui_display', q.reason_code)} ({q.reason_code})",
                rc_meta.get("severity", "warn"),
                f"{rc_meta.get('label_de', q.reason_code)}: {q.error_detail or rc_meta.get('description', '')}",
            )
        )
    if q.is_subcurrency_scaled:
        badges.append(core.render_badge_html(f"Skaliert: {q.currency_raw} → {q.currency} (×0,01)", "info"))

    safe_price = html.escape(price_txt)
    safe_ch = html.escape(ch_txt)
    safe_ts = html.escape(ts_txt)
    safe_attr = html.escape(q.attribution or "—")
    safe_err = html.escape(q.error_detail or "")
    err_html = f"<div style='font-size:12px;color:#fbbf24;margin-top:4px;'>{safe_err}</div>" if safe_err else ""

    st.markdown(
        f"""
        <div style="border:1px solid #334155;border-radius:10px;padding:12px 16px;background:#0f172a;margin:8px 0 12px 0;">
          <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:12px;">
            <div>
              <span style="font-size:22px;font-weight:700;color:#f8fafc;">{safe_price}</span>
              <span style="font-size:15px;font-weight:600;color:{ch_color};margin-left:10px;">{safe_ch}</span>
            </div>
            <div>{''.join(badges)}</div>
          </div>
          <div style="font-size:12px;color:#94a3b8;margin-top:6px;">
            Stand: <b>{safe_ts}</b> &nbsp;|&nbsp; Quelle: <b>{safe_attr}</b>
          </div>
          {err_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sparcero_attribution_footer() -> None:
    st.markdown(
        f"<div style='font-size:12px;color:#94a3b8;padding:6px 10px;border-left:3px solid #38bdf8;"
        f"background:rgba(56,189,248,0.06);margin-top:6px;'>"
        f"<b>{html.escape(core.SPARCERO_ATTRIBUTION)}</b> (EU-Live-Kurse via ISIN+MIC, <b>{html.escape(core.EU_DELAY_NOTICE_DE)}</b>) "
        f"&nbsp;•&nbsp; US-Quotes: <b>{html.escape(core.FINNHUB_ATTRIBUTION)}</b> (REST <code>/quote</code>)"
        f"</div>",
        unsafe_allow_html=True,
    )


def page_cockpit(
    uni: pd.DataFrame,
    anchors: pd.DataFrame,
    scores_df: pd.DataFrame,
    scores_path: Optional[str],
    file_meta: List[Dict[str, Any]],
    metric_cfg: Dict[str, Any],
    live_svc: core.LiveQuoteService,
) -> None:
    st.header("Cockpit – Markt-Scanner Überblick")
    st.caption("Persönliches Analyse-Tool • Code rechnet, AI kommentiert nur • Keine Anlageberatung • Keine Auto-Trades")

    total = len(uni)
    stocks = int((uni["security_type"] == "stammaktie").sum()) if not uni.empty else 0
    unique_isin = int(uni.loc[uni["_has_isin"], "isin"].str.strip().str.upper().nunique()) if not uni.empty else 0
    with_cik = int(uni["_has_cik"].sum()) if not uni.empty else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Rohzeilen gesamt", fmt_int_de(total))
    c2.metric("Stammaktien", fmt_int_de(stocks))
    c3.metric("Unique ISIN", fmt_int_de(unique_isin))
    c4.metric("Mit SEC-CIK", fmt_int_de(with_cik))
    c5.metric("EDGAR-Anker", fmt_int_de(len(anchors)))

    st.markdown("---")
    tab_live, tab_own = st.tabs([
        "Live-Markt-Widget (Platzhalter / Opt-In)",
        "Eigener Marktüberblick (EODHD / Breite)",
    ])
    with tab_live:
        show_tv = st.checkbox(
            "Externes TradingView Live-Embed-Widget laden (mit Branding, reine Anzeige – keine Datenbasis)",
            value=False,
        )
        if show_tv:
            st.caption("Hinweis: Lädt direkt von s3.tradingview.com (Branding bleibt an, niemals Datenbasis/Bulk).")
            components.html(core.render_tradingview_overview_widget_html(height_px=380), height=390)
        else:
            missing_badge = core.render_badge_html("PLATZHALTER", "info", "Externes Live-Widget ist standardmäßig deaktiviert (Offline-Safe).")
            st.markdown(
                f"{missing_badge} **Live-Markt-Widget Slot** (z. B. S&P 500, Nasdaq 100, DAX, MSCI World)<br>"
                "<span style='color:#94a3b8;font-size:13px;'>"
                "Aktiviere oben den Schalter, um das legale TradingView-Overview-Widget live einzubetten, "
                "oder binde später EODHD-Index-Tageskurse im Tab „Eigener Marktüberblick“ an."
                "</span>",
                unsafe_allow_html=True,
            )

    with tab_own:
        st.info(
            "Hinweis (missing_price für Historien): Nach Anbindung der EOD-Kursquelle (z. B. EODHD / Sparcero EOD) "
            "erscheinen hier Index-Tageskurse, Marktbreite (% über EMA200) und die Score-Verteilung (1–100)."
        )
        if not uni.empty:
            fig_t = core.build_plotly_security_type_chart(uni)
            if fig_t is not None:
                st.plotly_chart(fig_t, use_container_width=True)

    st.markdown("---")
    st.subheader("Top-Kandidaten mit Live-Kurs & Tagesänderung")

    st_info = live_svc.provider_status()
    l1, l2, l3, l4 = st.columns([1.4, 1.3, 1.1, 1.2])
    fetch_live = l1.checkbox(
        "Live-Kurse abrufen (Opt-In)",
        value=False,
        help=f"US: Finnhub /quote (TTL {st_info['ttl_us_sec']}s) • EU: Sparcero last-prices (TTL {st_info['ttl_eu_sec']}s, 15 Min. verzögert).",
    )
    mock_mode = l2.checkbox(
        "Mock-Testdaten (OFF, nicht echt)",
        value=False,
        help="Nur für UI-Tests ohne API-Keys – alle Kurse werden explizit als MOCK markiert.",
    )
    force_refresh = l3.button("Cache aktualisieren", use_container_width=True)
    if force_refresh:
        live_svc.cache.clear()
    l4.caption(
        f"Finnhub-Key: {'✅' if st_info['finnhub_key_present'] else '❌'} | "
        f"Sparcero-Key: {'✅' if st_info['sparcero_key_present'] else '❌'} | "
        f"Sparcero-URL: {'✅' if st_info['sparcero_endpoint_configured'] else '⚠️ leer'}"
    )

    candidates = core.select_cockpit_candidates(uni, scores_df=scores_df, max_candidates=8)
    if not scores_df.empty:
        st.caption(f"Kandidaten-Quelle: `{scores_path}` (deterministische Scores 1–100).")
    else:
        st.markdown(
            core.render_badge_html("Scores: n.v. (missing_price)", "warn", "Noch keine scores_latest.csv gefunden.")
            + " **Referenz-Kandidaten aus dem geladenen Universum** (US: Finnhub, EU: Sparcero) – "
            "echte 1–100 Rankings erscheinen automatisch, sobald `scores_latest.csv` vorliegt.",
            unsafe_allow_html=True,
        )

    if mock_mode:
        st.error("ACHTUNG: MOCK-MODUS AKTIV – SYNTHETISCHE TESTKURSE (KEINE ECHTEN MARKTDATEN)!")

    if not candidates:
        st.warning("Keine Kandidaten gefunden – bitte Universum-CSVs (`TRADE_DATA_DIR`) anschließen.")
    elif fetch_live or mock_mode:
        with st.spinner("Lade Live-Quotes (mit TTL-Cache)..."):
            quotes = live_svc.fetch_quotes_batch(
                candidates,
                max_requests=len(candidates),
                force_refresh=force_refresh,
                mock_mode=mock_mode,
            )
        rows = core.build_cockpit_live_rows(candidates, quotes, metric_cfg=metric_cfg)
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        render_sparcero_attribution_footer()
    else:
        preview_rows = [
            {
                "Ticker": c.get("ticker") or "—",
                "Unternehmen": c.get("company_name") or "—",
                "Markt": f"{c.get('region_group') or '?'} / {c.get('mic') or '—'}",
                "ISIN": c.get("isin") or "—",
                "Score (1–100)": f"{c['score_1_100']:.1f}".replace(".", ",") if c.get("score_1_100") is not None else "n.v.",
                "Live-Kurs": "Opt-In aus",
                "Tagesänderung": "—",
                "Anbieter": "Finnhub (/quote)" if c.get("region_group") == "US" else f"Sparcero ({core.EU_DELAY_NOTICE_DE})",
            }
            for c in candidates
        ]
        st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)
        render_sparcero_attribution_footer()

    if not anchors.empty:
        with st.expander("Vorschau: Geladene EDGAR-Anker (nur Fundamentaldaten)", expanded=False):
            prev_cols = [c for c in ["ticker", "reporting_currency", "ebit_margin", "net_margin", "fcf_margin", "roe", "cash_conversion", "net_debt_ebitda", "revenue_basis"] if c in anchors.columns]
            st.dataframe(anchors[prev_cols].head(15), use_container_width=True)

    if not file_meta:
        st.warning(
            "Keine `universum_*.csv`-Dateien gefunden. Bitte CSVs aus dem Ordner `trade` unter "
            "`data/universe_enriched/` bzw. `data/universe_eu/` ablegen oder `TRADE_DATA_DIR` setzen."
        )


def page_screener(uni: pd.DataFrame) -> None:
    st.header("Universum-Screener (US + Xetra + EU)")
    if uni.empty:
        st.warning("Keine universum_*.csv Dateien gefunden. Siehe README_DASHBOARD_v2_1.md für Ordnerstruktur.")
        return

    sec_types = sorted(uni["security_type"].unique().tolist())
    default_idx = sec_types.index("stammaktie") if "stammaktie" in sec_types else 0

    f1, f2, f3, f4 = st.columns(4)
    sel_type = f1.selectbox("Wertpapiertyp* (Pflichtfilter)", sec_types, index=default_idx)
    regions = ["Alle"] + sorted(uni["_region_group"].unique().tolist())
    sel_region = f2.selectbox("Region", regions)
    ex_pool = uni if sel_region == "Alle" else uni[uni["_region_group"] == sel_region]
    exchanges = ["Alle"] + sorted(ex_pool["exchange"].unique().tolist())
    sel_ex = f3.selectbox("Börse", exchanges)
    search = f4.text_input("Suche (Ticker / Name / ISIN / CIK / YF)")

    c1, c2, c3, c4, c5 = st.columns(5)
    only_primary = c1.checkbox("Nur Primärnotierung (ja)", value=False)
    dedup_isin = c2.checkbox("ISIN deduplizieren (1 Zeile/ISIN)", value=False)
    only_cik = c3.checkbox("Nur mit CIK", value=False)
    only_isin = c4.checkbox("Nur mit ISIN", value=False)
    only_no_ticker = c5.checkbox("Nur ohne Ticker (FIRDS)", value=False)

    df = uni[uni["security_type"] == sel_type].copy()
    if sel_region != "Alle":
        df = df[df["_region_group"] == sel_region]
    if sel_ex != "Alle":
        df = df[df["exchange"] == sel_ex]
    if only_primary:
        df = df[df["is_primary_listing"].astype(str).str.strip().str.lower().isin(["ja", "true", "1", "yes"])]
    if only_cik:
        df = df[df["_has_cik"]]
    if only_isin:
        df = df[df["_has_isin"]]
    if only_no_ticker:
        df = df[~df["_has_ticker"]]
    if search.strip():
        q = search.strip().lower()
        mask = pd.Series(False, index=df.index)
        for col in ["ticker", "company_name", "isin", "cik", "yf_symbol", "mic"]:
            if col in df.columns:
                mask = mask | df[col].astype(str).str.lower().str.contains(q, na=False, regex=False)
        df = df[mask]

    if dedup_isin and not df.empty:
        df = df.assign(
            _p_rank=df["is_primary_listing"].astype(str).str.lower().isin(["ja", "true", "1", "yes"]).astype(int),
            _t_rank=df["_has_ticker"].astype(int),
        ).sort_values(["_p_rank", "_t_rank"], ascending=False)
        with_isin = df[df["_has_isin"]].drop_duplicates(subset=["isin"], keep="first")
        without_isin = df[~df["_has_isin"]]
        df = pd.concat([with_isin, without_isin], ignore_index=True)

    st.caption(
        f"Treffer: **{fmt_int_de(len(df))}** | Pflichtregel: Ranking & Perzentile immer nur innerhalb Wertpapiertyp/Sektor! "
        f"(Zeige max. 500 Zeilen in der Vorschau; CSV-Export enthält alle Treffer.)"
    )

    show_cols = [
        c for c in [
            "ticker", "company_name", "exchange", "_region_group", "mic",
            "security_type", "sector", "hq_country", "currency", "_currency_norm",
            "isin", "cik", "is_primary_listing", "_is_multi_listed_isin",
            "_is_subcurrency", "_source_file",
        ] if c in df.columns
    ]
    rename_map = {
        "_region_group": "region",
        "_currency_norm": "currency_norm",
        "_is_multi_listed_isin": "multi_listed",
        "_is_subcurrency": "subcurrency_x0.01",
        "_source_file": "source_file",
    }
    st.dataframe(df[show_cols].rename(columns=rename_map).head(500), use_container_width=True)
    st.download_button(
        "Gefilterte Liste als CSV exportieren",
        df[show_cols].rename(columns=rename_map).to_csv(index=False).encode("utf-8"),
        file_name=f"trade_screener_{sel_type}.csv",
        mime="text/csv",
    )


def page_detail(
    uni: pd.DataFrame,
    anchors: pd.DataFrame,
    metric_cfg: Dict[str, Any],
    live_svc: core.LiveQuoteService,
) -> None:
    st.header("Unternehmens-Detailseite, Charts & Provenienz")

    anchor_tickers = sorted(anchors["ticker"].dropna().astype(str).unique().tolist()) if not anchors.empty and "ticker" in anchors else []
    uni_tickers = sorted({t.strip() for t in uni["ticker"].dropna().astype(str) if t.strip()})[:300] if not uni.empty else []
    tickers = anchor_tickers + [t for t in uni_tickers if t not in anchor_tickers]
    if not tickers:
        tickers = ["AAPL", "NVDA", "MSFT", "TSM", "ASML", "JPM", "XOM", "MCD", "INTC", "AMZN", "SHOP"]

    c_sel, c_tf, c_type, c_fb = st.columns([2, 1, 1, 1])
    sel_ticker = c_sel.selectbox("Ticker wählen", tickers)
    timeframe = c_tf.selectbox("Zeitraum", ["3M", "6M", "1J", "3J", "5J", "Max"], index=2)
    chart_type = c_type.selectbox("Charttyp", ["candlestick", "line"])
    use_plotly_fb = c_fb.checkbox("Plotly-Fallback", value=False)

    uni_match = uni[uni["ticker"].astype(str).str.upper() == sel_ticker.upper()] if not uni.empty else pd.DataFrame()
    isin_val = str(uni_match["isin"].iloc[0]) if not uni_match.empty else ""
    mic_val = str(uni_match["mic"].iloc[0]) if not uni_match.empty else ""
    region_val = str(uni_match["_region_group"].iloc[0]) if not uni_match.empty else "US"
    ex_val = str(uni_match["exchange"].iloc[0]) if not uni_match.empty else ""
    curr_hint = str(uni_match["_currency_norm"].iloc[0]) if not uni_match.empty else ""
    yf_val = str(uni_match["yf_symbol"].iloc[0]) if not uni_match.empty else ""

    anchor_row: Dict[str, Any] = {}
    if not anchors.empty and "ticker" in anchors:
        am = anchors[anchors["ticker"].astype(str).str.upper() == sel_ticker.upper()]
        if not am.empty:
            anchor_row = am.iloc[0].to_dict()

    header_badges = []
    if not uni_match.empty:
        u0 = uni_match.iloc[0]
        header_badges.append(core.render_badge_html(f"Börse: {u0['exchange']}", "info"))
        header_badges.append(core.render_badge_html(f"Typ: {u0['security_type']}", "info"))
        if u0["isin"]:
            header_badges.append(core.render_badge_html(f"ISIN: {u0['isin']}", "ok" if u0["_isin_valid"] else "error"))
        if u0["mic"]:
            header_badges.append(core.render_badge_html(f"MIC: {u0['mic']}", "info"))
        if u0["cik"]:
            header_badges.append(core.render_badge_html(f"CIK: {u0['cik']}", "ok"))
        if u0["_is_subcurrency"]:
            header_badges.append(core.render_badge_html(f"FX? {u0['currency']} → {u0['_currency_norm']} (×0,01!)", "error"))
    if anchor_row:
        curr = anchor_row.get("reporting_currency", "—")
        header_badges.append(core.render_badge_html(f"Berichtswährung: {curr}", "ok"))
        header_badges.append(core.render_badge_html(f"Basis: {anchor_row.get('revenue_basis', '?')}", "info"))
        sq = str(anchor_row.get("shares_quality", "")).strip()
        if sq and sq != "ok":
            header_badges.append(core.render_badge_html(f"Shares: {sq}", "error"))
    if header_badges:
        st.markdown(" ".join(header_badges), unsafe_allow_html=True)

    q1, q2, q3 = st.columns([2, 1.5, 1])
    load_live_detail = q1.checkbox("Live-Quote abrufen (Finnhub US / Sparcero EU)", value=False, key="detail_live_optin")
    mock_detail = q2.checkbox("Mock-Live-Quote (OFF, nicht echt)", value=False, key="detail_live_mock")
    refresh_detail = q3.button("Quote neu laden", key="detail_live_refresh", use_container_width=True)
    if load_live_detail or mock_detail or refresh_detail:
        quote = live_svc.get_quote(
            ticker=sel_ticker,
            isin=isin_val,
            mic=mic_val,
            region_group=region_val,
            exchange=ex_val,
            currency_hint=curr_hint or str(anchor_row.get("reporting_currency") or ""),
            force_refresh=refresh_detail,
            mock_mode=mock_detail,
        )
        render_live_quote_card(quote, metric_cfg)
        if quote.provider == "sparcero":
            render_sparcero_attribution_footer()

    price_df, is_real, price_rc, price_flags, price_path = core.load_prices_for_ticker(
        PRICES_DIRS, sel_ticker, isin=isin_val, yf_symbol=yf_val
    )

    layout_test = False
    if not is_real:
        col_info, col_opt = st.columns([3, 1])
        with col_info:
            rc_meta = core.get_reason_meta("missing_price", metric_cfg)
            st.warning(
                f"**Kurschart-Platzhalter ({rc_meta.get('ui_display', 'n.v.')} – `missing_price`):** "
                f"Für `{sel_ticker}` liegt keine echte Kursdatei unter `data/prices/` vor. "
                "Es werden **bewusst keine gefälschten Kurse** angezeigt."
            )
        with col_opt:
            layout_test = st.checkbox(
                "Layout-Test (synthetisch, OFF)",
                value=False,
                help="Nur zum Prüfen des Lightweight-Charts-Renderings – niemals echte Marktdaten!",
            )

    left, right = st.columns([3, 1])
    with left:
        o1, o2, o3, o4, o5 = st.columns(5)
        show_e20 = o1.checkbox("EMA20", True)
        show_e50 = o2.checkbox("EMA50", True)
        show_e200 = o3.checkbox("EMA200", False)
        show_vol = o4.checkbox("Volumen", True)
        show_rsi = o5.checkbox("RSI(14)", True)

        chart_df = pd.DataFrame()
        chart_label = ""
        if is_real:
            chart_df = core.filter_timeframe(core.add_indicators(price_df), timeframe)
            chart_label = f"{sel_ticker} – ECHTE KURSDATEN ({Path(price_path or '').name})"
            if "ambiguous_currency" in price_flags:
                st.error("FX?-Warnung: Faktor-100-Kurssprung erkannt (GBX/GBP-Prüfung erforderlich)!")
        elif layout_test:
            st.error("ACHTUNG: SYNTHETISCHER LAYOUT-TEST AKTIV – KEINE ECHTEN KURSDATEN!")
            chart_df = core.filter_timeframe(core.add_indicators(core.make_layout_test_ohlcv(sel_ticker)), timeframe)
            chart_label = f"{sel_ticker} – SYNTHETISCHER LAYOUT-TEST (KEINE ECHTEN KURSE)"

        if not chart_df.empty:
            if use_plotly_fb:
                fig_fb = core.build_plotly_candlestick_fallback(
                    chart_df, chart_label, chart_type, show_e20, show_e50, show_e200
                )
                if fig_fb is not None:
                    st.plotly_chart(fig_fb, use_container_width=True)
            else:
                payload = core.prepare_lwc_payload(chart_df)
                local_js = read_local_lwc_js()
                components.html(
                    core.render_lightweight_chart_html(
                        payload, chart_label, chart_type,
                        show_e20, show_e50, show_e200, show_vol, show_rsi,
                        height_px=520, local_js_inline=local_js,
                    ),
                    height=535,
                )
        else:
            st.markdown(
                """
                <div style="border:1px dashed #475569;border-radius:10px;padding:36px 24px;background:#0f172a;text-align:center;color:#94a3b8;">
                  <div style="font-size:16px;font-weight:600;color:#e2e8f0;margin-bottom:8px;">
                    Lightweight Charts v5 Slot (Apache 2.0) – wartet auf echte EOD-Kursdatei
                  </div>
                  <div style="font-size:13px;line-height:1.6;">
                    Erwarteter Pfad: <code>data/prices/&lt;TICKER&gt;.parquet</code> oder <code>.csv</code><br>
                    Spalten: <code>date, open, high, low, close, adj_close, volume, currency</code><br>
                    TradingView-Attribution &amp; Logo bleiben bei Aktivierung standardmäßig <b>AN</b>.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        if anchor_row:
            st.subheader("Analyse-Charts (Plotly – echte EDGAR-Ankerdaten)")
            pc1, pc2 = st.columns(2)
            with pc1:
                fm = core.build_plotly_margin_chart(anchor_row, sel_ticker)
                if fm is not None:
                    st.plotly_chart(fm, use_container_width=True)
                else:
                    st.info("Keine Margen-Daten für Plotly-Chart vorhanden.")
            with pc2:
                fb = core.build_plotly_balance_chart(anchor_row, sel_ticker)
                if fb is not None:
                    st.plotly_chart(fb, use_container_width=True)
                else:
                    st.info("Keine Bilanz-Daten für Plotly-Chart vorhanden.")

    with right:
        st.subheader("Kennzahlen & Grundcodes")
        if anchor_row:
            curr = str(anchor_row.get("reporting_currency") or "")
            metric_specs = [
                ("gross_margin", "Bruttomarge", "pct_1f"),
                ("ebit_margin", "EBIT-Marge", "pct_1f"),
                ("net_margin", "Nettomarge", "pct_1f"),
                ("fcf_margin", "FCF-Marge", "pct_1f"),
                ("roe", "ROE", "pct_1f"),
                ("cash_conversion", "Cash Conversion", "pct_0f"),
                ("accruals", "Accruals", "pct_1f"),
                ("net_debt_ebitda", "Net Debt / EBITDA", "2f_x"),
                ("interest_coverage", "Zinsdeckung", "1f_x_cap_100"),
                ("current_ratio", "Current Ratio", "2f_x"),
                ("payout_ratio", "Payout-Quote", "pct_1f"),
                ("shares_outstanding", "Aktienzahl (Deckblatt)", "currency_abbrev"),
                ("pe_ttm", "KGV (TTM)", "1f_x"),
                ("ev_ebitda", "EV / EBITDA", "1f_x"),
                ("fcf_yield", "FCF-Rendite", "pct_1f"),
            ]
            for mid, label, mfmt in metric_specs:
                rc = core.infer_anchor_metric_reason(anchor_row, mid, metric_cfg)
                raw_v = anchor_row.get(mid)
                res = core.format_metric_with_reason(raw_v, mfmt, rc, currency="" if mid == "shares_outstanding" else curr, metric_cfg=metric_cfg)
                badge = core.render_badge_html(res["reason_code"], res["severity"], f"{res['label_de']}: {res['description']}")
                st.markdown(
                    f"<div style='display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #1e293b;padding:5px 0;'>"
                    f"<span style='font-size:13px;color:#cbd5e1;'>{html.escape(label)}</span>"
                    f"<span style='font-weight:700;color:{res['color_hex']};'>{html.escape(res['display'])} {badge}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            with st.expander("Provenienz-Details (Quelle / Stand / Formelversion)", expanded=False):
                prov_rows = []
                for mid, _, _ in metric_specs[:8]:
                    rc = core.infer_anchor_metric_reason(anchor_row, mid, metric_cfg)
                    prov_rows.append(core.build_provenance_dict(anchor_row, mid, rc, formula_version=metric_cfg["formula_version"]))
                st.dataframe(pd.DataFrame(prov_rows), use_container_width=True)
        else:
            st.info("Für diesen Ticker liegen noch keine EDGAR-Anker-Kennzahlen vor.")

    st.markdown("---")
    st.subheader("Kategorie-Scorecard (1–100, Platzhalter – wartet auf EOD-Kurse)")
    s_cols = st.columns(4)
    s_cols[0].metric("Bewertung (35 %)", "n.v. / 100", "missing_price")
    s_cols[1].metric("Qualität (35 %)", "n.v. / 100", "Stufe 2: Scoring-Engine")
    s_cols[2].metric("Stabilität (20 %)", "n.v. / 100", "Stufe 2: Scoring-Engine")
    s_cols[3].metric("Momentum (10 %)", "n.v. / 100", "missing_price")


def page_data_quality(
    uni: pd.DataFrame,
    file_meta: List[Dict[str, Any]],
    summaries: Dict[str, Any],
    metric_sources: List[str],
    live_svc: core.LiveQuoteService,
) -> None:
    st.header("Datenstatus & Coverage je Börse")
    st.caption(f"Geladene Konfigurationsquellen: {', '.join(metric_sources) if metric_sources else 'eingebauter Fallback'}")

    st.subheader("Live-Quote-Anbieter (Finnhub US + Sparcero EU)")
    ls = live_svc.provider_status()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("FINNHUB_API_KEY", "gesetzt" if ls["finnhub_key_present"] else "fehlt (KEY?)")
    k2.metric("SPARCERO_API_KEY", "gesetzt" if ls["sparcero_key_present"] else "fehlt (KEY?)")
    k3.metric("SPARCERO_BASE_URL", "konfiguriert" if ls["sparcero_endpoint_configured"] else "fehlt (CFG?)")
    k4.metric("Cache (TTL US/EU)", f"{ls['ttl_us_sec']}s / {ls['ttl_eu_sec']}s")
    st.caption(
        f"Cache-Statistik: {ls['cache_stats']} • EU-Verzögerung: {ls['eu_delay_minutes']} Min. • "
        f"Hinweis: API-Keys werden niemals angezeigt oder geloggt."
    )
    if not ls["sparcero_endpoint_configured"]:
        st.warning(
            "SPARCERO_BASE_URL ist nicht gesetzt: Aus Sicherheitsgründen wird SPARCERO_API_KEY niemals "
            "an eine geratene Domain geschickt. Bitte die verifizierte Basis-URL aus dem eigenen "
            "Sparcero-Test per Umgebungsvariable setzen (Details in README_DASHBOARD_v2_1.md)."
        )
    render_sparcero_attribution_footer()

    st.markdown("---")
    checks = core.run_data_quality_checks(uni, summaries)
    st.subheader("Automatische Qualitäts- & Regressions-Checks")
    for ch in checks:
        msg = f"**{ch['check']}:** {ch['detail']}"
        if ch["status"] == "ok":
            st.success(msg)
        elif ch["status"] == "error":
            st.error(msg)
        elif ch["status"] == "warn":
            st.warning(msg)
        else:
            st.info(msg)

    cov_df = core.compute_exchange_coverage(uni)
    if not cov_df.empty:
        st.subheader("Coverage je Börse (alle geladenen US- & EU-CSVs)")
        st.dataframe(cov_df, use_container_width=True)
        fig_cov = core.build_plotly_exchange_coverage_chart(cov_df, top_n=20)
        if fig_cov is not None:
            st.plotly_chart(fig_cov, use_container_width=True)

    with st.expander(f"Geladene Universum-Dateien ({len(file_meta)})"):
        if file_meta:
            st.dataframe(pd.DataFrame(file_meta), use_container_width=True)
        else:
            st.write("Keine Dateien geladen.")


def page_methodik(metric_cfg: Dict[str, Any], scoring_cfg: Optional[dict], scoring_path: Optional[str]) -> None:
    st.header("Methodik, Grundcode-Katalog & Konfiguration")
    st.markdown(
        "- **Scores sind relativ und erklärbar oder sie sind nichts.**\n"
        "- **AI kommentiert, Code rechnet.**\n"
        "- **Kein Backtest ohne Point-in-Time und Survivorship-Behandlung ist Beweis, sondern Werbung.**"
    )
    st.subheader(f"Grundcode-Katalog ({len(metric_cfg['reason_codes'])} Codes, Formelversion {metric_cfg['formula_version']})")
    rc_rows = []
    for code, meta in metric_cfg["reason_codes"].items():
        rc_rows.append({
            "Grundcode": code,
            "UI-Anzeige": meta.get("ui_display", ""),
            "Label (DE)": meta.get("label_de", ""),
            "Severity": meta.get("severity", ""),
            "Kategorie": meta.get("category", ""),
            "Beschreibung": meta.get("description", ""),
        })
    st.dataframe(pd.DataFrame(rc_rows), use_container_width=True)

    st.subheader("Scoring-Konfiguration (scoring_config_v1.yaml)")
    if scoring_cfg:
        st.caption(f"Quelle: `{scoring_path}`")
        st.json(scoring_cfg)
    else:
        st.info("scoring_config_v1.yaml nicht gefunden (oder PyYAML fehlt). Bitte unter `config/` ablegen.")


def main() -> None:
    st.set_page_config(page_title="Trade – Markt-Scanner (MVP v2.1)", layout="wide")

    uni, file_meta, load_warnings = cached_load_universe()
    anchors, _ = cached_load_anchors()
    scores_df, scores_path = cached_load_scores()
    metric_cfg, metric_sources = cached_load_metric_config()
    scoring_cfg, scoring_path = cached_load_scoring_config()
    summaries = cached_load_summaries()
    live_svc = get_live_quote_service()
    ls = live_svc.provider_status()

    st.sidebar.title("Trade Scanner")
    st.sidebar.caption(f"MVP v{core.SCHEMA_VERSION} • Formel {metric_cfg['formula_version']}")
    page = st.sidebar.radio(
        "Navigation",
        [
            "Cockpit",
            "Screener",
            "Detail & Charts",
            "Datenstatus",
            "Signale / Scanner",
            "Peer-Vergleich",
            "Backtest-Labor",
            "Methodik & Grundcodes",
        ],
    )
    st.sidebar.markdown("---")
    st.sidebar.caption(f"Universum: {fmt_int_de(len(uni))} Zeilen / {len(file_meta)} Dateien")
    st.sidebar.caption(
        f"Live US (Finnhub): {'Key OK' if ls['finnhub_key_present'] else 'Key fehlt'} • "
        f"EU (Sparcero): {'OK' if (ls['sparcero_key_present'] and ls['sparcero_endpoint_configured']) else 'prüfen'}"
    )
    st.sidebar.caption(f"{core.SPARCERO_ATTRIBUTION} • {core.EU_DELAY_NOTICE_DE}")
    st.sidebar.caption("Keine Anlageberatung • Keine Auto-Trades")

    for w in load_warnings:
        st.sidebar.warning(w)

    if page == "Cockpit":
        page_cockpit(uni, anchors, scores_df, scores_path, file_meta, metric_cfg, live_svc)
    elif page == "Screener":
        page_screener(uni)
    elif page == "Detail & Charts":
        page_detail(uni, anchors, metric_cfg, live_svc)
    elif page == "Datenstatus":
        page_data_quality(uni, file_meta, summaries, metric_sources, live_svc)
    elif page == "Signale / Scanner":
        st.header("Signale / Einstiegs-Setups (Stufe 2 – Platzhalter)")
        st.info("Wartet auf EOD-Kursquelle (`missing_price`). Setzt später die 4 Einstiegs-Setups aus `scoring_config_v1.yaml` inkl. 'Warum?'-Expander um.")
    elif page == "Peer-Vergleich":
        st.header("Peer-Vergleich Basis 100 (Stufe 2 – Platzhalter)")
        st.info("Wartet auf EOD-Kursquelle (`missing_price`). Hilfsfunktion `normalize_base_100()` liegt bereits testbereit in `dashboard_core.py`.")
    elif page == "Backtest-Labor":
        st.header("Backtest-Labor (Stufe 2 – Platzhalter)")
        st.info("Wartet auf EOD-Kursquelle (`missing_price`). Hilfsfunktion `compute_drawdown_pct()` liegt bereits testbereit in `dashboard_core.py`.")
    elif page == "Methodik & Grundcodes":
        page_methodik(metric_cfg, scoring_cfg, scoring_path)


if __name__ == "__main__":
    main()
