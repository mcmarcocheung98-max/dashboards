"""AI Stocks: the setup after the dip (/ai-stocks): after the pullback in AI stocks, how deep is the dip, is it washing out or still
breaking down, and what has happened after dips like this before? Not investment advice: no buy or sell calls, only where the numbers stand.

setup         one card per stock (drawdown from its 52-week high, against its 50- and 200-day averages, RSI 14), the equal-weight AI
              basket and the owner's picks (a second group with its own index) against QQQ and SPY, and a plain-English "where we are" line
drawdown      the basket's and each stock's drawdown from its running peak since 2020, the current dip, and every basket drawdown over 10%
trend         share of the basket above its 50- and 200-day averages, the basket's RSI 14, and its 50/200-day crosses
dips          every past basket drawdown of 15% or more: returns 1, 3 and 6 months after the 15% point and after the bottom
fear          VIX (FRED VIXCLS, Cboe's history file when FRED does not answer), the basket against QQQ and SMH against SPY over 3 and 12 months
fundamentals  revenue growth on a year for the basket's US filers (SEC EDGAR companyfacts) and hyperscaler capex (compute_chips' series)
insiders      Form 4 open-market purchases (P) and sales (S) of the last 90 days for every US filer; cluster buys (background fill_insiders)
companies     not a tab: each stock's fundamentals for the stock panel (companyfacts, 10-Q and 10-K, trailing four quarters)
institutions  10 funds' latest two 13F-HR filings (EDGAR, background job fill_13f, kept 7 days): New/Added/Trimmed/Sold in our stocks
midterms      event study: the 12 months after each US midterm since 1958, the broad market (OECD, monthly) and each cycle's tech
              proxy (Nasdaq Composite, Nasdaq-100, the AI basket from 2022), FRED daily closes
layout        not a tab: what this server gets back from each source, to check reachability from Railway

Prices: daily closes from Nasdaq's quote API (Yahoo answers Railway with 429). The basket is an equal-weight index rebalanced daily
(the average of its members' daily returns, chained), 100 on the first trading day of 2020; a member joins the day after its first close
(Arm listed in September 2023). The owner's picks (PICKS) are a second equal-weight index on the same method, each stock from its
first full month of trading (full_months). Leans: +1 = the setup reads healthier (shallower drawdown, broader trend, calmer VIX, AI ahead),
-1 = more stress. A lean describes the numbers, not a trade.
"""
from __future__ import annotations

import json
import threading
import time
from io import StringIO

import numpy as np
import pandas as pd

from . import Topic
from . import _base as B
from . import compute_chips as CC
from ._base import DAY, HOUR, _pts, _r, fetch, fetch_json, handled, payload

SLUG = "ai-stocks"
TOPIC = Topic(SLUG, "AI Stocks: the setup after the dip",
              "After the pullback in AI stocks: how deep is the dip, is it washing out or still breaking down, and what happened after "
              "dips like this before? Thirteen AI leaders in an equal-weight basket, and the owner's ten picks as a second group, against QQQ, "
              "SPY and SMH, with VIX and revenue growth.",
              "ai_stocks", (("setup", "Setup"), ("drawdown", "Drawdown"), ("trend", "Trend & breadth"), ("dips", "After past dips"),
                            ("fear", "Fear & relative"), ("fundamentals", "Fundamentals"), ("institutions", "Institutions"), ("insiders", "Insiders"), ("midterms", "Midterms")),
              ("setup", "drawdown", "trend", "dips", "fear", "fundamentals"), icon="chart")

BASKET = ("NVDA", "AVGO", "AMD", "TSM", "ASML", "MU", "ARM", "MSFT", "GOOGL", "AMZN", "META", "ORCL", "PLTR")
ETFS = ("QQQ", "SPY", "SMH")
# the owner's picks (5-6 Nov 2026: "sandisk, nebius, bloom, marvell, oracle, iren, applive, AMD, rocket lab, nvidia"; "applive" read as
# AppLovin), a second group with its own equal-weight index; ORCL, AMD and NVDA are in both groups
PICKS = ("SNDK", "NBIS", "BE", "MRVL", "ORCL", "IREN", "APP", "AMD", "RKLB", "NVDA")
STOCKS = BASKET + tuple(s for s in PICKS if s not in BASKET)
NAMES = {"NVDA": "Nvidia", "AVGO": "Broadcom", "AMD": "AMD", "TSM": "TSMC", "ASML": "ASML", "MU": "Micron", "ARM": "Arm", "MSFT": "Microsoft",
         "GOOGL": "Alphabet", "AMZN": "Amazon", "META": "Meta", "ORCL": "Oracle", "PLTR": "Palantir", "SNDK": "SanDisk", "NBIS": "Nebius",
         "BE": "Bloom Energy", "MRVL": "Marvell", "IREN": "IREN", "APP": "AppLovin", "RKLB": "Rocket Lab"}
GROUPS = {"core": "AI basket", "picks": "Owner's picks"}
# first day of trading as the company it is now: closes before it are dropped. Nasdaq's history for NBIS runs back through Yandex
# (suspended Feb 2022, its price repeated until the Nebius relisting); RKLB's through the Vector Acquisition SPAC; SanDisk's starts with
# when-issued trading before the spin-off from Western Digital
LISTED = {"SNDK": "2025-02-24", "NBIS": "2024-10-21", "RKLB": "2021-08-25", "IREN": "2021-11-17", "APP": "2021-04-15"}
DATA_START = "2019-01-01"           # a year before the index starts, so the 200-day averages exist from its first day
INDEX_START = pd.Timestamp("2020-01-01")
DD_TABLE = -0.10                    # drawdowns listed on the Drawdown tab
DD_STUDY = -0.15                    # drawdowns studied on the After past dips tab
HORIZONS = {"1m": 21, "3m": 63, "6m": 126}          # trading days
# SEC filers reporting in US GAAP with quarterly 10-Qs; TSMC, ASML and Arm file 20-F/6-K under IFRS without quarterly facts in companyfacts
# every dashboard stock's SEC CIK (www.sec.gov/files/company_tickers.json, checked 6 Nov 2026): Form 4 insider filings, companyfacts
CIKS = {"NVDA": 1045810, "AVGO": 1730168, "AMD": 2488, "TSM": 1046179, "ASML": 937966, "MU": 723125, "ARM": 1973239, "MSFT": 789019,
        "GOOGL": 1652044, "AMZN": 1018724, "META": 1326801, "ORCL": 1341439, "PLTR": 1321655, "SNDK": 2023554, "NBIS": 1513845,
        "BE": 1664703, "MRVL": 1835632, "IREN": 1878848, "APP": 1751008, "RKLB": 1819994}
FORM4_LIST = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}&type=4&dateb=&owner=include&count=40"
REV_CIKS = {"NVDA": 1045810, "AVGO": 1730168, "AMD": 2488, "MU": 723125, "MSFT": 789019, "GOOGL": 1652044, "AMZN": 1018724, "META": 1326801,
            "ORCL": 1341439, "PLTR": 1321655}

FRED_VIX = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS"
CBOE_VIX = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
EDGAR = CC.EDGAR

SOURCES = [{"name": "Nasdaq quote API (daily closes of the 13 basket stocks, the owner's 10 picks, QQQ, SPY, SMH)", "url": "https://www.nasdaq.com/market-activity/stocks/nvda/historical", "cadence": "daily"},
           {"name": "FRED: CBOE Volatility Index (VIXCLS)", "url": "https://fred.stlouisfed.org/series/VIXCLS", "cadence": "daily"},
           {"name": "Cboe VIX history (fallback when FRED does not answer)", "url": "https://www.cboe.com/tradable_products/vix/vix_historical_data/", "cadence": "daily"},
           {"name": "SEC EDGAR companyfacts (10-Q, 10-K revenue)", "url": "https://www.sec.gov/edgar/sec-api-documentation", "cadence": "quarterly"},
           {"name": "Hyperscaler capex from the AI Compute, Power & Chips dashboard", "url": "/compute-chips#capex", "cadence": "quarterly"},
           {"name": "SEC EDGAR 13F-HR information tables (10 funds, data/ai-stocks/funds.csv)", "url": "https://www.sec.gov/divisions/investment/13ffaq", "cadence": "quarterly"},
           {"name": "FRED: OECD US share prices (SPASTT01USM661N), Nasdaq Composite, Nasdaq-100, S&P 500 (midterm study)", "url": "https://fred.stlouisfed.org/series/NASDAQ100", "cadence": "daily / monthly"},
           {"name": "SEC EDGAR Form 4 insider filings (open-market purchases and sales)", "url": "https://www.sec.gov/files/forms-3-4-5.pdf", "cadence": "daily"}]
NOTES = ("Not investment advice: this page shows where AI share prices stand against their own history and makes no buy or sell call. "
         "The basket is an equal-weight index of 13 AI stocks, rebalanced daily, 100 on 2 January 2020; prices exclude dividends. "
         "After past dips draws on a handful of drawdowns since 2020: a small sample, history and not a forecast. "
         "Leans: +1 = the setup reads healthier, -1 = more stress.")
FOOTER = "Read-only. Not investment advice: no buy or sell calls, and past drawdowns say nothing certain about the next one."


# ------------------------------------------------------------------ prices
class Pending(LookupError):
    """A view found no kept copy of what it needs: the background job is downloading it (the payload says so, it does not wait)."""


PRICE_REFRESH_S = 3 * 3600          # the background job re-downloads closes older than this (it runs every 6 hours)
_JOBS: dict[str, threading.Lock] = {}


def _kick(job) -> None:
    """Start a BACKGROUND job in a thread unless it is already running: a view that finds no copy never waits for the download."""
    lock = _JOBS.setdefault(job.__name__, threading.Lock())
    if not lock.locked():
        def run():
            with lock:
                job()
        threading.Thread(target=run, daemon=True, name=job.__name__).start()


def _src(sym: str, cls: str) -> str:
    """The stable address of one Nasdaq series (no end date): the snapshot, /api/health and the view's lookup all use it."""
    return B.NASDAQ_ANY.format(sym=sym, cls=cls, a=DATA_START, b="").replace("&todate=", "")


NASDAQ_QUOTE = "https://api.nasdaq.com/api/quote/{sym}/info?assetclass={cls}"
NASDAQ_HEADERS = {"Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}


def nasdaq(sym: str, cls: str = "stocks") -> pd.Series:
    """BACKGROUND (fill_prices) and tests: download one series, kept under _src so a view finds it on any day; and the quote, kept
    under its own URL, for a session the history leaves out (see last_session)."""
    s = B.nasdaq_daily(sym, DATA_START, lambda u, ttl=0, **k: fetch_json(u, PRICE_REFRESH_S, key=_src(sym, cls), **k), assetclass=cls)
    try:
        fetch_json(NASDAQ_QUOTE.format(sym=sym, cls=cls), PRICE_REFRESH_S, headers=NASDAQ_HEADERS, min_bytes=100)
    except Exception:
        pass                                                         # the history alone still serves
    return s


def _price(v) -> float | None:
    try:
        return float(str(v).replace("$", "").replace(",", "").replace("+", ""))
    except (TypeError, ValueError):
        return None


def last_session(hist: pd.Series, quote: dict, now: pd.Timestamp | None = None) -> tuple[pd.Timestamp, float] | None:
    """The close of a session Nasdaq's daily history leaves out (it skipped the half-day of Fri 27 Nov 2026), from its quote: the
    last sale of a finished session (a day before today in New York, or today after 18:00 there) that comes straight after the
    history's last close: that close plus the quote's net change must give its last sale (within 0.5%), so an intraday price or a
    quote several sessions on is never taken. None when there is nothing to add."""
    d = ((quote or {}).get("data") or {}).get("primaryData") or {}
    px, ch = _price(d.get("lastSalePrice")), _price(d.get("netChange"))
    try:
        day = pd.Timestamp(pd.to_datetime(str(d.get("lastTradeTimestamp", "")).split(" ET")[0], format="mixed").date())
    except (ValueError, TypeError):
        return None
    if px is None or ch is None or not len(hist) or day <= hist.index[-1]:
        return None
    ny = (now or pd.Timestamp.now(tz="America/New_York")).tz_convert("America/New_York") if (now is None or now.tzinfo) else now
    if day.date() > ny.date() or (day.date() == ny.date() and ny.hour < 18):
        return None
    if abs(hist.iloc[-1] + ch - px) > 0.005 * px:
        return None
    return day, px


def nasdaq_kept(sym: str, cls: str = "stocks") -> pd.Series:
    """For page views: the kept copy only (memory, else the snapshot on the volume); LookupError when it was never fetched. A
    finished session the history leaves out is added from the kept quote (last_session)."""
    text = _snap_text(_src(sym, cls))
    if text is None:
        raise LookupError("not fetched yet")
    s = B.nasdaq_daily(sym, DATA_START, lambda *a, **k: json.loads(text), assetclass=cls)
    q = _snap_text(NASDAQ_QUOTE.format(sym=sym, cls=cls))
    if q is not None:
        try:
            add = last_session(s, json.loads(q))
        except ValueError:
            add = None
        if add is not None:
            s = pd.concat([s, pd.Series([add[1]], index=[add[0]])])
    return s


def _listed(sym: str, s: pd.Series) -> pd.Series:
    if sym in LISTED:
        s = s[s.index >= LISTED[sym]]
        if len(s) < 2:
            raise LookupError("no closes since listing")
    return s


def _prices_now() -> dict:
    """Kept copies only. A missing series starts fill_prices and shows as "downloading"; with no basket member at all the tab is pending."""
    px, errors = {}, {}
    for sym, cls in [(s, "stocks") for s in STOCKS] + [(s, "etf") for s in ETFS]:
        try:
            px[sym] = _listed(sym, nasdaq_kept(sym, cls))
        except LookupError as e:
            errors[sym] = "downloading" if str(e) == "not fetched yet" else type(e).__name__
        except Exception as e:
            errors[sym] = type(e).__name__
    if any(v == "downloading" for v in errors.values()):
        _kick(fill_prices)
    if not any(k in px for k in BASKET):
        raise Pending("prices")
    return {"px": px, "errors": errors, "sources": [_src(s, "stocks") for s in STOCKS] + [_src(s, "etf") for s in ETFS]}


def _drop_views() -> None:
    """After a background download: the tab payloads built from older copies are dropped, so the next view rebuilds from the new ones."""
    from ..cache import _cache
    for k in [k for k in _cache if k.startswith(f"topic:{SLUG}:")]:
        _cache.pop(k, None)


def fill_prices() -> dict:
    """BACKGROUND job: every stock's and ETF's daily closes from Nasdaq (re-downloaded when older than PRICE_REFRESH_S)."""
    res = {}
    for sym, cls in [(s, "stocks") for s in STOCKS] + [(s, "etf") for s in ETFS]:
        try:
            nasdaq(sym, cls)
            res[sym] = "ok"
        except Exception as e:
            res[sym] = type(e).__name__
    _drop_views()
    return res


def full_months(s: pd.Series) -> pd.Series:
    """A stock joins the picks index from its first full month of trading: the closes from the last one before that month starts
    (so the month's first day is its first return). A stock trading since before DATA_START is unchanged."""
    s = s.dropna()
    if not len(s) or s.index[0] <= pd.Timestamp(DATA_START) + pd.Timedelta(days=7):
        return s
    first = s.index[0]
    start = first if first.day <= 4 else first + pd.offsets.MonthBegin(1)         # listed on the month's first trading day or a later one
    before = s.index[s.index < start]
    return s[s.index >= before[-1]] if len(before) else s


def basket_index(px: dict[str, pd.Series], start: pd.Timestamp = INDEX_START) -> pd.Series:
    """Equal-weight, rebalanced daily: the mean of the members' daily returns (members with a close that day and the day before),
    chained from DATA_START and rebased to 100 on the first trading day on or after `start`."""
    d = pd.DataFrame(px).sort_index()
    if d.empty:
        raise LookupError("no prices")
    r = d.pct_change(fill_method=None).mean(axis=1, skipna=True).fillna(0.0)
    lvl = (1 + r).cumprod()
    base = lvl[lvl.index >= start]
    if base.empty:
        raise LookupError("no prices after the index start")
    return 100 * lvl / base.iloc[0]


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI (the same smoothing as _signals.rsi)."""
    d = s.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return out.mask((dn == 0) & (up > 0), 100.0)                # no down days at all: 100, not a gap


def drawdown(s: pd.Series, since: pd.Timestamp = INDEX_START) -> pd.Series:
    """Fall from the running peak, counted from `since` (0 at a new high, -0.2 = 20% below the peak)."""
    s = s[s.index >= since].dropna()
    return s / s.cummax() - 1


def episodes(s: pd.Series, threshold: float = DD_TABLE, since: pd.Timestamp = INDEX_START) -> list[dict]:
    """Every drawdown deeper than `threshold`: from a peak to the next new high (or today, if not yet recovered)."""
    s = s[s.index >= since].dropna()
    if s.empty:
        return []
    out, peak_t, peak_v, trough_t, trough_v = [], s.index[0], s.iloc[0], s.index[0], s.iloc[0]

    def close(end_t):
        depth = trough_v / peak_v - 1
        if depth <= threshold:
            cross = s[(s.index >= peak_t) & (s / peak_v - 1 <= DD_STUDY)]
            out.append({"peak": str(peak_t.date()), "trough": str(trough_t.date()), "recovered": str(end_t.date()) if end_t is not None else None,
                        "depth": _r(depth, 4), "days_to_bottom": int((trough_t - peak_t).days),
                        "days_to_recover": int((end_t - trough_t).days) if end_t is not None else None,
                        "cross15": str(cross.index[0].date()) if len(cross) and cross.index[0] <= trough_t else None, "ongoing": end_t is None})
    for t, v in s.items():
        if v >= peak_v:
            if trough_v < peak_v:
                close(t)
            peak_t, peak_v, trough_t, trough_v = t, v, t, v
        elif v < trough_v:
            trough_t, trough_v = t, v
    if trough_v < peak_v:
        close(None)
    return out


def _ma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def stock_card(sym: str, s: pd.Series) -> dict:
    s = s.dropna()
    hi = s.rolling(252, min_periods=20).max()
    m50, m200, r = _ma(s, 50), _ma(s, 200), rsi(s)
    last = lambda x: _r(x.iloc[-1], 4) if len(x) and pd.notna(x.iloc[-1]) else None
    return {"sym": sym, "name": NAMES.get(sym, sym), "price": _r(s.iloc[-1], 2), "date": str(s.index[-1].date()),
            "dd52": last(s / hi - 1), "vs50": last(s / m50 - 1), "vs200": last(s / m200 - 1), "rsi": _r(r.iloc[-1], 1),
            "high52": _r(hi.iloc[-1], 2), "high52_date": str(s[s.index >= s.index[-1] - pd.Timedelta(days=366)].idxmax().date())}


def strip(px: dict[str, pd.Series], vix: pd.Series | None = None) -> list[dict]:
    """The row at the top of Setup: SPY, QQQ, SMH and VIX, then every stock of both groups, with the last close and the day's move
    (VIX's in points: it is a level, not a price)."""
    out = []
    v = vix.dropna() if vix is not None else None
    if v is not None and len(v) >= 2:
        vix_row = {"sym": "VIX", "name": "Cboe Volatility Index", "group": "index", "kind": "vix", "price": _r(v.iloc[-1], 2),
                   "day": _r(v.iloc[-1] - v.iloc[-2], 2), "day_pct": _r(v.iloc[-1] / v.iloc[-2] - 1, 4), "date": str(v.index[-1].date())}
    else:
        vix_row = None
    for sym, group in [(e, "index") for e in ("SPY", "QQQ", "SMH")] + [(s, "core") for s in BASKET] + [(s, "picks") for s in PICKS if s not in BASKET]:
        s = px.get(sym)
        if s is None or len(s.dropna()) < 2:
            continue
        s = s.dropna()
        out.append({"sym": sym, "name": NAMES.get(sym, sym), "group": group, "both": sym in BASKET and sym in PICKS, "price": _r(s.iloc[-1], 2),
                    "day": _r(s.iloc[-1] / s.iloc[-2] - 1, 4), "date": str(s.index[-1].date()),
                    **({"form4": FORM4_LIST.format(cik=CIKS[sym])} if sym in CIKS else {})})
        if sym == "SMH" and vix_row:
            out.append(vix_row)
    if vix_row and vix_row not in out:
        out.insert(min(3, len(out)), vix_row)
    return out


def breadth(px: dict[str, pd.Series], n: int, members: tuple = BASKET) -> pd.Series:
    """Share (0-1) of a group's members above their own n-day average, among members that have one that day."""
    above, have = [], []
    for sym in members:
        s = px.get(sym)
        if s is None:
            continue
        m = _ma(s, n)
        above.append((s > m).where(m.notna()))
        have.append(m.notna())
    if not above:
        raise LookupError("no members")
    a, h = pd.concat(above, axis=1).sort_index(), pd.concat(have, axis=1).sort_index()
    cnt = h.sum(axis=1)
    return (a.fillna(0).sum(axis=1) / cnt.replace(0, np.nan)).dropna()


def ret(s: pd.Series, n: int):
    """Return over the last n trading days."""
    s = s.dropna()
    return _r(s.iloc[-1] / s.iloc[-1 - n] - 1, 4) if len(s) > n else None


def _model() -> dict:
    """Everything the tabs share, from the cached prices: the basket, its averages, RSI, breadth, drawdowns and episodes."""
    p = _prices()
    px = p["px"]
    members = {k: v for k, v in px.items() if k in BASKET}
    idx = basket_index(members)
    m50, m200 = _ma(idx, 50), _ma(idx, 200)
    b50, b200 = breadth(members, 50), breadth(members, 200)
    picks = {k: v for k, v in px.items() if k in PICKS}
    pidx = basket_index({k: full_months(v) for k, v in picks.items()}) if picks else None
    return {"px": px, "members": members, "idx": idx, "m50": m50, "m200": m200, "rsi": rsi(idx), "b50": b50, "b200": b200,
            "dd": drawdown(idx), "episodes": episodes(idx), "errors": p["errors"], "sources": p["sources"],
            "picks": picks, "pidx": pidx, "pdd": drawdown(pidx) if pidx is not None else None,
            "pb50": breadth(picks, 50, PICKS) if picks else None}


def crosses(m50: pd.Series, m200: pd.Series) -> list[dict]:
    d = (m50 - m200).dropna()
    d = d[d.index >= INDEX_START - pd.Timedelta(days=30)]
    sign = np.sign(d)
    flips = sign[(sign != sign.shift(1)) & sign.shift(1).notna() & (sign != 0)]
    return [{"date": str(t.date()), "kind": "golden" if v > 0 else "death"} for t, v in flips.items()]


def where_line(dd: float | None, b50: float | None, r: float | None, vix: float | None, idx: pd.Series, m50: pd.Series, study: dict | None) -> str:
    """The plain-English line on Setup, from the same figures as the signals. Describes, never recommends."""
    if dd is None:
        return "Not enough data yet to say where the basket stands."
    depth = ("near its high" if dd > -0.05 else "in a pullback" if dd > -0.10 else "in a correction" if dd > -0.20 else "in a bear market")
    parts = [f"The AI basket is {abs(dd) * 100:.0f}% below its high, {depth}."]
    low20 = idx.iloc[-1] <= idx.iloc[-20:].min() * 1.0001 if len(idx) >= 20 else False
    below50 = pd.notna(m50.iloc[-1]) and idx.iloc[-1] < m50.iloc[-1]
    if (b50 is not None and b50 < 0.20) or (r is not None and r < 30):
        parts.append("Breadth or momentum is at washout levels (" + ", ".join(x for x in (f"{b50 * 100:.0f}% of stocks above their 50-day" if b50 is not None else "",
                                                                                          f"RSI {r:.0f}" if r is not None else "") if x) + ").")
    elif low20 and below50:
        parts.append("It is still making new lows below its 50-day average: breaking down, not yet washing out.")
    elif below50:
        parts.append("It is below its 50-day average but has stopped making new lows.")
    elif dd <= -0.05:
        parts.append("It is back above its 50-day average" + (f", with {b50 * 100:.0f}% of the stocks above theirs." if b50 is not None else "."))
    if vix is not None:
        parts.append(f"VIX is {vix:.0f}" + (" (fear)." if vix > 30 else " (elevated)." if vix > 20 else " (calm)."))
    if study and study.get("n") and dd <= DD_STUDY:
        m = ((study.get("cross") or {}).get("3m") or {})
        if m.get("median") is not None:
            parts.append(f"In the {study['n']} past basket drawdowns of 15% or more since 2020, the median return 3 months after the 15% point was "
                         f"{m['median'] * 100:+.0f}% (range {m['min'] * 100:+.0f}% to {m['max'] * 100:+.0f}%): a small sample, not a forecast.")
    return " ".join(parts)


# ------------------------------------------------------------------ AI Setup Score
# 0 = fear or washout, 100 = euphoria. Bands: (low, high, key, label); the colours live in ai-stocks.js
BANDS = ((0, 10, "washout", "Washout: past bottoms"), (10, 20, "fear", "Fear"), (20, 50, "soft", "Soft"), (50, 80, "neutral", "Neutral"),
         (80, 90, "warm", "Warm"), (90, 100.01, "stretched", "Stretched: drawdown risk"))
SCORE_PARTS = {"dd": "Basket drawdown", "b50": "Share above the 50-day", "rsi": "Basket RSI 14", "vix": "VIX (inverted)", "rel": "AI minus QQQ, 3 months"}
SMOOTH = 5                          # days in the moving mean of the score
EPISODE_GAP = 30                    # calendar days without a day in the band before a new episode starts
FWD = {"1m": 21, "3m": 63, "6m": 126}


def pct_rank(s: pd.Series) -> pd.Series:
    """Percentile rank 0-100 of each day against every day of the series since INDEX_START (ties share the average rank)."""
    s = s[s.index >= INDEX_START].dropna()
    return 100 * (s.rank(method="average") - 0.5) / len(s) if len(s) else s


def score_parts(idx: pd.Series, b50: pd.Series, r: pd.Series, vix: pd.Series | None, qqq: pd.Series | None) -> pd.DataFrame:
    """The five components on the basket's dates, each as its percentile rank (higher = more euphoric): drawdown (0 at a high ranks
    highest), breadth, RSI, VIX inverted, and the basket's 63-day return minus QQQ's."""
    days = idx[idx.index >= INDEX_START].index
    raw = {"dd": drawdown(idx), "b50": b50, "rsi": r}
    if vix is not None and len(vix):
        raw["vix"] = -vix.reindex(vix.index.union(days)).ffill(limit=5).reindex(days)
    if qqq is not None and len(qqq):
        q = qqq.reindex(qqq.index.union(idx.index)).ffill(limit=5).reindex(idx.index)
        raw["rel"] = idx.pct_change(63, fill_method=None) - q.pct_change(63, fill_method=None)
    return pd.DataFrame({k: pct_rank(v.reindex(days)) for k, v in raw.items()}, index=days)


def setup_score(parts: pd.DataFrame) -> pd.Series:
    """The mean of the components a day has (at least three), smoothed with a SMOOTH-day moving mean."""
    raw = parts.mean(axis=1, skipna=True).where(parts.notna().sum(axis=1) >= 3)
    return raw.rolling(SMOOTH, min_periods=SMOOTH).mean().dropna()


def band_of(v) -> str | None:
    if v is None or pd.isna(v):
        return None
    return next(k for lo, hi, k, _ in BANDS if lo <= v < hi) if v < 100.01 else BANDS[-1][2]


def band_changes(score: pd.Series, days: int = 90) -> int:
    """How many times the band changed in the last `days` calendar days: the whipsaw count."""
    if not len(score):
        return 0
    b = score.map(band_of)
    b = b[b.index >= score.index[-1] - pd.Timedelta(days=days - 1)]
    return int((b != b.shift(1)).iloc[1:].sum())


def band_runs(score: pd.Series, inside) -> list[pd.Timestamp]:
    """First day of each episode: a day in the band (inside(v) true) more than EPISODE_GAP calendar days after the last day in it."""
    starts, last = [], None
    for t, v in score.items():
        if inside(v):
            if last is None or (t - last).days > EPISODE_GAP:
                starts.append(t)
            last = t
    return starts


def _events() -> list[tuple[pd.Timestamp, str]]:
    return [(pd.Timestamp(r["date"]), r.get("name", "")) for r in B.manual_rows(SLUG, "events") if r.get("name")]


def _event_name(t: pd.Timestamp, events) -> str | None:
    near = [(abs((d - t).days), n) for d, n in events if abs((d - t).days) <= EPISODE_GAP]
    return min(near)[1] if near else None


def score_episodes(score: pd.Series, idx: pd.Series) -> dict:
    """Washout (<10) episodes with the best gain over the next 6 and 12 months, and stretched (>90) episodes with the worst fall over
    the next 90 calendar days. A horizon not yet complete gives its value so far, marked partial."""
    ev = _events()
    i_of = {t: i for i, t in enumerate(idx.index)}

    def best(t, n):
        i = i_of.get(t)
        if i is None:
            return None, True
        fut = idx.iloc[i + 1:i + 1 + n]
        return (_r(fut.max() / idx.iloc[i] - 1, 4) if len(fut) else None), len(fut) < n

    def worst(t, cal):
        fut = idx[(idx.index > t) & (idx.index <= t + pd.Timedelta(days=cal))]
        done = idx.index[-1] >= t + pd.Timedelta(days=cal)
        return (_r(min(0.0, fut.min() / idx.loc[t] - 1), 4) if len(fut) else None), not done
    green = []
    for t in band_runs(score, lambda v: v < 10):
        g6, p6 = best(t, 126)
        g12, p12 = best(t, 252)
        green.append({"date": str(t.date()), "score": _r(score.loc[t], 1), "level": _r(idx.loc[t], 2), "best6m": g6, "partial6m": p6,
                      "best12m": g12, "partial12m": p12, "name": _event_name(t, ev)})
    red = []
    for t in band_runs(score, lambda v: v >= 90):
        w, p = worst(t, 90)
        red.append({"date": str(t.date()), "score": _r(score.loc[t], 1), "level": _r(idx.loc[t], 2), "worst90d": w, "partial": p,
                    "name": _event_name(t, ev)})
    return {"green": green[::-1], "red": red[::-1]}


def band_stats(score: pd.Series, idx: pd.Series) -> list[dict]:
    """For every day in each band since 2020: forward 1-, 3- and 6-month basket returns (21, 63, 126 trading days), median and hit rate
    (share of days higher), over the days whose horizon is complete; with the days and the independent episodes in the band."""
    lvl = idx.reindex(score.index)
    pos = pd.Series(range(len(idx)), index=idx.index).reindex(score.index)
    bands = score.map(band_of)
    out = []
    for lo, hi, k, label in BANDS:
        days = bands[bands == k].index
        row = {"band": k, "label": label, "lo": lo, "hi": min(hi, 100), "days": int(len(days)),
               "episodes": len(band_runs(score, lambda v, lo=lo, hi=hi: lo <= v < hi))}
        for h, n in FWD.items():
            fw = [idx.iloc[int(pos[t]) + n] / lvl[t] - 1 for t in days if int(pos[t]) + n < len(idx)]
            row[h] = {"n": len(fw), "median": _r(float(np.median(fw)), 4) if fw else None, "hit": _r(float(np.mean([x > 0 for x in fw])), 3) if fw else None}
        out.append(row)
    return out


def band_sentence(stats: list[dict], band: str | None) -> str:
    row = next((r for r in stats if r["band"] == band), None)
    if not row or not row["days"]:
        return "No day since 2020 sat in this band, so there is no history to compare."
    m = row["3m"]
    head = f"Since 2020 the score spent {row['days']} trading days in this band, in {row['episodes']} separate episode{'s' if row['episodes'] != 1 else ''}"
    if m["median"] is None:
        return head + "; none has a full 3 months behind it yet. Small sample, not a forecast."
    return (head + f"; 3 months later the basket's median return was {m['median'] * 100:+.0f}%, and it was higher on {m['hit'] * 100:.0f}% "
            f"of those days ({m['n']} days with 3 months known). Small-sample history, not a forecast.")


# ------------------------------------------------------------------ VIX
def parse_vix(text: str) -> pd.Series:
    """FRED (observation_date,VIXCLS with '.' for holidays) or Cboe (DATE,OPEN,HIGH,LOW,CLOSE, dates MM/DD/YYYY) -> daily closes."""
    d = pd.read_csv(StringIO(text), dtype=str)
    cols = {c.strip().upper(): c for c in d.columns}
    date = cols.get("OBSERVATION_DATE") or cols.get("DATE")
    val = cols.get("VIXCLS") or cols.get("CLOSE")
    if not (date and val):
        raise ValueError("VIX layout changed")
    s = pd.Series(pd.to_numeric(d[val], errors="coerce").values, index=pd.to_datetime(d[date], errors="coerce", format="mixed"))
    s = s[s.index.notna()].dropna().sort_index()
    if len(s) < 20:
        raise ValueError(f"VIX: {len(s)} rows")
    return s[~s.index.duplicated(keep="last")]


CAPEX_KEPT = lambda: B.SNAP_DIR / "ai-stocks-capex.json"           # fill_market's copy of compute_chips' capex (SNAP_DIR read at call time)
VIX_SEED = B.MANUAL_DIR / SLUG / "fred" / "VIXCLS.csv"     # committed copy (FRED, from 2019) for a server that has fetched neither source


def vix() -> tuple[pd.Series, str]:
    """For page views, never a download: VIX daily closes from whichever kept copy (Cboe, FRED) has the latest close (Cboe on a tie:
    FRED posts a day late, and a FRED copy fetched when Cboe failed can be newer than an old Cboe copy), else the committed seed; and
    which one ("Cboe", "FRED", "copy to <date>"). fill_market downloads (Cboe first; FRED only when Cboe fails, once a day)."""
    have = []
    for rank, (url, name) in enumerate(((CBOE_VIX, "Cboe"), (FRED_VIX, "FRED"))):
        text = _snap_text(url)
        if text is not None:
            try:
                s = parse_vix(text)
                have.append((s.index[-1], -rank, s, name))
            except ValueError:
                pass
    if have:
        _, _, s, name = max(have, key=lambda h: (h[0], h[1]))
        return s, name
    _kick(fill_market)
    if VIX_SEED.exists():
        s = parse_vix(VIX_SEED.read_text(encoding="utf-8"))
        return s, f"copy to {s.index[-1].date()}"
    raise LookupError("not fetched yet")


def fill_market() -> dict:
    """BACKGROUND job: VIX (Cboe's file first; FRED, which times out from Railway, only when Cboe fails and at most once a day, its failure
    marked handled while another copy exists), the basket's revenue from EDGAR, and compute_chips' capex (its own cached endpoint)."""
    res = {}
    try:
        parse_vix(fetch(CBOE_VIX, VIX_TTL, min_bytes=500, timeout=30))
        res["cboe"] = "ok"
        handled(FRED_VIX, "VIX from Cboe's history file; FRED is the last resort")
    except Exception as e:
        res["cboe"] = type(e).__name__
        mark = B.SNAP_DIR / "ai-stocks-vix-fred-try.txt"
        try:
            last = float(mark.read_text())
        except (OSError, ValueError):
            last = 0.0
        if time.time() - last >= FRED_RETRY_S:
            B.SNAP_DIR.mkdir(parents=True, exist_ok=True)
            mark.write_text(str(time.time()))
            try:
                parse_vix(B.fred_csv(FRED_VIX, timeout=FRED_TIMEOUT, min_bytes=500))
                res["fred"] = "ok"
            except Exception as e2:
                res["fred"] = type(e2).__name__
                if VIX_SEED.exists() or _snap_text(CBOE_VIX) is not None:
                    handled(FRED_VIX, "FRED does not answer the server; VIX from the kept Cboe copy or the committed seed")
        else:
            res["fred"] = "tried less than a day ago"
    for sym, cik in REV_CIKS.items():
        try:
            revenue_fetch(cik)
            res[f"revenue:{sym}"] = "ok"
        except Exception as e:
            res[f"revenue:{sym}"] = type(e).__name__
    try:
        cap = CC._capex()
        if cap.get("ttm"):                                               # our own copy on the volume, for views after a restart
            B.SNAP_DIR.mkdir(parents=True, exist_ok=True)
            CAPEX_KEPT().write_text(json.dumps({k: cap.get(k) for k in ("ttm", "kpi", "stale")}))
        res["capex"] = "ok"
    except Exception as e:
        res["capex"] = type(e).__name__
    _drop_views()
    return res


# ------------------------------------------------------------------ endpoints
def _setup_now() -> dict:
    M = _model()
    px, idx = M["px"], M["idx"]
    def group_cards(syms):
        out = []
        for sym in syms:
            if sym in px:
                try:
                    out.append(stock_card(sym, px[sym]))
                except Exception:
                    pass
        return out
    cards, pick_cards = group_cards(BASKET), group_cards(PICKS)
    try:
        V, vsrc = vix()
    except Exception:
        V, vsrc = None, None

    def lines():
        out = {"AI basket": _pts(idx[idx.index >= INDEX_START], 2)}
        if M["pidx"] is not None:
            out["Owner's picks"] = _pts(M["pidx"][M["pidx"].index >= INDEX_START], 2)
        for e in ("QQQ", "SPY"):
            if e in px:
                s = px[e][px[e].index >= INDEX_START]
                out[e] = _pts(100 * s / s.iloc[0], 2)
        return out
    dd, b50, r = M["dd"], M["b50"], M["rsi"]
    last = lambda s: _r(s.dropna().iloc[-1], 4) if s is not None and len(s.dropna()) else None
    study = _study(M)
    out = payload({"lines": lines, "dd": lambda: _pts(dd, 4), "breadth50": lambda: _pts(b50[b50.index >= INDEX_START], 3),
                   "rsi": lambda: _pts(r[r.index >= INDEX_START], 1), "vix": lambda: _pts(V[V.index >= INDEX_START], 2) if V is not None else None},
                  sources=M["sources"] + [FRED_VIX, CBOE_VIX])
    out["cards"] = cards
    out["pick_cards"] = pick_cards
    out["strip"] = strip(px, V)
    out["picks_dd"] = _pts(M["pdd"], 4) if M["pdd"] is not None else None
    out["picks_now"] = {"dd": last(M["pdd"]) if M["pdd"] is not None else None, "breadth50": last(M["pb50"]) if M["pb50"] is not None else None,
                        "above200": sum(1 for c in pick_cards if (c["vs200"] or 0) > 0), "n": len(pick_cards),
                        "since": {s: str(full_months(px[s]).index[1].date()) for s in PICKS if s in px and s in LISTED}}
    out["now"] = {"dd": last(dd), "breadth50": last(b50), "breadth200": last(M["b200"]), "rsi": _r(r.iloc[-1], 1), "vix": last(V) if V is not None else None,
                  "above200": sum(1 for c in cards if (c["vs200"] or 0) > 0), "n": len(cards)}
    out["where"] = where_line(out["now"]["dd"], out["now"]["breadth50"], out["now"]["rsi"], out["now"]["vix"], idx, M["m50"], study)
    out["vix_source"] = vsrc
    out |= _score_block(M, V)
    out["errors"] = M["errors"]
    out["as_of"] = B.latest_date(idx)
    return out


def _score_block(M: dict, V: pd.Series | None) -> dict:
    """The AI Setup Score and its backtest for the Setup tab; {} pieces with score_error when it cannot be built."""
    try:
        idx = M["idx"]
        parts = score_parts(idx, M["b50"], M["rsi"], V, M["px"].get("QQQ"))
        sc = setup_score(parts)
        if not len(sc):
            raise LookupError("no score")
        vix_only = pct_rank(-V).rolling(SMOOTH, min_periods=SMOOTH).mean().dropna() if V is not None else None
        now = parts.iloc[-1]
        stats = band_stats(sc, idx)
        band = band_of(sc.iloc[-1])
        return {"score": _pts(sc, 1), "score_now": {"v": _r(sc.iloc[-1], 1), "date": str(sc.index[-1].date()), "band": band,
                                                     "parts": {k: _r(now.get(k), 0) for k in SCORE_PARTS if k in parts}, "names": SCORE_PARTS,
                                                     "changes90": band_changes(sc), "vix_only_changes90": band_changes(vix_only) if vix_only is not None else None,
                                                     "sentence": band_sentence(stats, band)},
                "bands": [{"lo": lo, "hi": min(hi, 100), "key": k, "label": lab} for lo, hi, k, lab in BANDS],
                "score_episodes": score_episodes(sc, idx), "band_stats": stats}
    except Exception as e:
        return {"score": None, "score_error": type(e).__name__}


def _drawdown_now() -> dict:
    M = _model()
    eps = M["episodes"]
    cur = next((e for e in eps if e["ongoing"]), None)
    dd = M["dd"]
    out = payload({"basket": lambda: _pts(dd, 4), "stocks": lambda: {s: _pts(drawdown(v), 4) for s, v in M["members"].items()}},
                  sources=M["sources"])
    out["episodes"] = sorted(eps, key=lambda e: e["peak"], reverse=True)
    peak_t = dd[dd >= 0].index[-1] if (dd >= 0).any() else None
    out["current"] = {"dd": _r(dd.iloc[-1], 4), "peak": str(peak_t.date()) if peak_t is not None else None,
                      "low": _r(dd[dd.index >= peak_t].min(), 4) if peak_t is not None else None,
                      "low_date": str(dd[dd.index >= peak_t].idxmin().date()) if peak_t is not None else None,
                      "days": int((dd.index[-1] - peak_t).days) if peak_t is not None else None, "episode": cur}
    out["stock_now"] = {s: _r(drawdown(v).iloc[-1], 4) for s, v in M["members"].items()}
    pdd = M["pdd"]
    out["picks_basket"] = _pts(pdd, 4) if pdd is not None else None
    out["pick_stocks"] = {s: _pts(drawdown(v), 4) for s, v in M["picks"].items()}
    out["pick_now"] = {s: _r(drawdown(v).iloc[-1], 4) for s, v in M["picks"].items()}
    out["pick_since"] = {s: str(drawdown(v).index[0].date()) for s, v in M["picks"].items()}
    if pdd is not None and len(pdd):
        pk = pdd[pdd >= 0].index[-1] if (pdd >= 0).any() else pdd.index[0]
        out["picks_current"] = {"dd": _r(pdd.iloc[-1], 4), "peak": str(pk.date()), "low": _r(pdd[pdd.index >= pk].min(), 4),
                                "low_date": str(pdd[pdd.index >= pk].idxmin().date()), "days": int((pdd.index[-1] - pk).days)}
    out["errors"] = M["errors"]
    out["as_of"] = B.latest_date(M["idx"])
    return out


def _trend_now() -> dict:
    M = _model()
    idx, m50, m200, r = M["idx"], M["m50"], M["m200"], M["rsi"]
    since = lambda s: s[s.index >= INDEX_START]
    cx = crosses(m50, m200)
    out = payload({"breadth50": lambda: _pts(since(M["b50"]), 3), "breadth200": lambda: _pts(since(M["b200"]), 3), "rsi": lambda: _pts(since(r), 1),
                   "basket": lambda: _pts(since(idx), 2), "ma50": lambda: _pts(since(m50), 2), "ma200": lambda: _pts(since(m200), 2),
                   "spread": lambda: _pts(since(m50 / m200 - 1).dropna(), 4)}, sources=M["sources"])
    out["crosses"] = cx[::-1]
    state = "golden" if m50.iloc[-1] > m200.iloc[-1] else "death"
    out["now"] = {"breadth50": _r(M["b50"].iloc[-1], 3), "breadth200": _r(M["b200"].iloc[-1], 3), "rsi": _r(r.iloc[-1], 1), "state": state,
                  "since": cx[-1]["date"] if cx else None, "vs50": _r(idx.iloc[-1] / m50.iloc[-1] - 1, 4), "vs200": _r(idx.iloc[-1] / m200.iloc[-1] - 1, 4)}
    out["errors"] = M["errors"]
    out["as_of"] = B.latest_date(idx)
    return out


def _fwd(s: pd.Series, t: str, n: int):
    i = s.index.get_indexer([pd.Timestamp(t)])[0]
    return _r(s.iloc[i + n] / s.iloc[i] - 1, 4) if i >= 0 and i + n < len(s) else None


def _summary(vals: list) -> dict:
    v = [x for x in vals if x is not None]
    return {"n": len(v), "median": _r(float(np.median(v)), 4) if v else None, "min": _r(min(v), 4) if v else None, "max": _r(max(v), 4) if v else None,
            "up": sum(1 for x in v if x > 0)}


def _study(M: dict, idx: pd.Series | None = None, eps: list | None = None) -> dict:
    """The 15% dip study on the core basket, or on another index (idx) with its own episodes."""
    idx = M["idx"] if idx is None else idx
    rows = []
    for e in (M["episodes"] if eps is None else eps):
        if e["depth"] is None or e["depth"] > DD_STUDY or not e["cross15"]:
            continue
        lvl15 = idx.loc[pd.Timestamp(e["cross15"])]
        rows.append({**e, "further": _r(idx.loc[pd.Timestamp(e["trough"])] / lvl15 - 1, 4),
                     "cross": {h: _fwd(idx, e["cross15"], n) for h, n in HORIZONS.items()},
                     "bottom": {h: _fwd(idx, e["trough"], n) for h, n in HORIZONS.items()}})
    past = [r for r in rows if not r["ongoing"]]
    return {"rows": rows, "n": len(past),
            "cross": {h: _summary([r["cross"][h] for r in past]) for h in HORIZONS},
            "bottom": {h: _summary([r["bottom"][h] for r in past]) for h in HORIZONS}}


def combined_index(M: dict) -> pd.Series:
    """Core basket and the owner's picks as one equal-weight index (20 stocks, ORCL, AMD and NVDA once), each stock from its first
    full month of trading, the picks' rule; the core basket itself keeps its own (a member joins the day after its first close)."""
    both = {**M["members"], **M["picks"]}
    if not both:
        raise LookupError("no prices")
    return basket_index({k: full_months(v) for k, v in both.items()})


def backtest_of(idx: pd.Series, b50: pd.Series, V: pd.Series | None, qqq: pd.Series | None) -> dict:
    """Both backtests on one index: the 15% dip study, and the Setup Score's bands and episodes (the score built from this index's own
    drawdown, breadth, RSI and relative return, with the shared VIX)."""
    dd = drawdown(idx)
    st = _study({}, idx, episodes(idx))
    out = {"dd_now": _r(dd.iloc[-1], 4), "dd": _pts(dd, 4), "n": st["n"], "cross": st["cross"], "bottom": st["bottom"],
           "rows": sorted(st["rows"], key=lambda r: r["peak"], reverse=True),
           "total": _r(idx.iloc[-1] / idx[idx.index >= INDEX_START].iloc[0] - 1, 4), "worst": _r(dd.min(), 4)}
    try:
        sc = setup_score(score_parts(idx, b50, rsi(idx), V, qqq))
        stats = band_stats(sc, idx)
        out |= {"score_now": _r(sc.iloc[-1], 1), "band_now": band_of(sc.iloc[-1]), "band_stats": stats, "score_episodes": score_episodes(sc, idx),
                "score": _pts(sc, 1), "sentence": band_sentence(stats, band_of(sc.iloc[-1]))}
    except Exception as e:
        out["score_error"] = type(e).__name__
    return out


def _compare(M: dict) -> dict:
    """Core basket against core + picks combined, on the same two backtests."""
    try:
        V = vix()[0]
    except Exception:
        V = None
    q = M["px"].get("QQQ")
    both = {**M["members"], **M["picks"]}
    cidx = combined_index(M)
    return {"core": backtest_of(M["idx"], M["b50"], V, q), "combined": backtest_of(cidx, breadth(both, 50, STOCKS), V, q),
            "combined_members": sorted(both), "combined_since": {s: str(full_months(v).index[min(1, len(full_months(v)) - 1)].date())
                                                                 for s, v in both.items() if full_months(v).index[0] > INDEX_START}}


def _dips_now() -> dict:
    M = _model()
    st = _study(M)
    dd = M["dd"]
    out = payload({"dd": lambda: _pts(dd, 4), "compare": lambda: _compare(M)}, sources=M["sources"] + [FRED_VIX, CBOE_VIX])
    out |= {"rows": sorted(st["rows"], key=lambda r: r["peak"], reverse=True), "n": st["n"], "cross": st["cross"], "bottom": st["bottom"],
            "now": {"dd": _r(dd.iloc[-1], 4)}, "horizons": HORIZONS, "threshold": DD_STUDY}
    out["errors"] = M["errors"]
    out["as_of"] = B.latest_date(M["idx"])
    return out


def _fear_now() -> dict:
    M = _model()
    px, idx = M["px"], M["idx"]
    try:
        V, vsrc = vix()
    except Exception:
        V, vsrc = None, None

    def rel(a: pd.Series, b: pd.Series) -> pd.Series:
        d = pd.concat([a, b], axis=1).dropna()
        d = d[d.index >= INDEX_START]
        r = d.iloc[:, 0] / d.iloc[:, 1]
        return 100 * r / r.iloc[0]

    def vix_pts():
        if V is None:
            raise LookupError("no VIX source answered")
        return _pts(V[V.index >= INDEX_START], 2)
    out = payload({"vix": vix_pts, "ai_qqq": lambda: _pts(rel(idx, px["QQQ"]), 2), "smh_spy": lambda: _pts(rel(px["SMH"], px["SPY"]), 2)},
                  sources=M["sources"] + [FRED_VIX, CBOE_VIX])
    table = {}
    for name, a, b in (("AI basket vs QQQ", idx, px.get("QQQ")), ("SMH vs SPY", px.get("SMH"), px.get("SPY"))):
        if a is None or b is None:
            continue
        row = {}
        for h, n in (("3m", 63), ("12m", 252)):
            ra, rb = ret(a, n), ret(b, n)
            row[h] = {"a": ra, "b": rb, "gap": _r(100 * (ra - rb), 1) if ra is not None and rb is not None else None}
        table[name] = row
    out["relative"] = table
    if V is not None and len(V):
        m = V[V.index >= V.index[-1] - pd.Timedelta(days=31)]
        out["vix_now"] = {"v": _r(V.iloc[-1], 2), "date": str(V.index[-1].date()), "max_1m": _r(m.max(), 2), "pct_since_2020": _r((V[V.index >= INDEX_START] <= V.iloc[-1]).mean(), 3)}
    out["vix_source"] = vsrc
    out["errors"] = M["errors"]
    out["as_of"] = B.latest_date(idx)
    return out


def revenue_fetch(cik: int) -> str:
    """BACKGROUND (fill_market): EDGAR revenue facts, kept under their own cache key: compute_chips caches the same companyfacts URLs cut
    down to capex tags, so its edgar_series would find no revenue in that copy."""
    url = EDGAR.format(cik=cik)
    return fetch(url, DAY, headers=CC.SEC_HEADERS, key=url + "#revenue", reduce=CC._edgar_reduce(CC.REVENUE_TAGS), min_bytes=100)


def revenue(cik: int) -> pd.Series:
    """For page views: quarterly revenue ($bn, calendar quarters) from the kept copy only."""
    text = _snap_text(EDGAR.format(cik=cik) + "#revenue")
    if text is None:
        raise LookupError("not fetched yet")
    j = json.loads(text)
    ss = sorted((CC.quarterly(j[t]) for t in CC.REVENUE_TAGS if t in j), key=lambda s: s.index.max() if len(s) else pd.Timestamp(0))
    out = pd.Series(dtype=float)
    for s in ss:
        out = s.combine_first(out) if len(out) else s
    return CC.cal_quarter(out.sort_index()) / 1e9


def _fundamentals_now() -> dict:
    rev, errors = {}, {}
    for sym, cik in REV_CIKS.items():
        try:
            rev[sym] = revenue(cik)
        except LookupError:
            errors[sym] = "downloading"
        except Exception as e:
            errors[sym] = type(e).__name__
    if any(v == "downloading" for v in errors.values()):
        _kick(fill_market)

    def yoy():
        return {k: _pts((v / v.shift(4) - 1).dropna()[lambda s: s.index >= "2018-01-01"], 4) for k, v in rev.items() if len(v) >= 5}

    def total_yoy():
        """Revenue of the companies that reported both this quarter and the same quarter a year before, summed, against a year before."""
        d = pd.DataFrame(rev).sort_index()
        if d.empty:
            raise LookupError("no revenue")
        out = {}
        for i in range(4, len(d)):
            now, ago = d.iloc[i], d.iloc[i - 4]
            both = now.notna() & ago.notna()
            if both.sum() >= max(3, len(rev) // 2):
                out[d.index[i]] = now[both].sum() / ago[both].sum() - 1
        s = pd.Series(out, dtype=float)
        return _pts(s[s.index >= "2018-01-01"], 4)
    from ..cache import _cache
    hit = _cache.get("topic:compute-chips:capex")                         # compute_chips' own cached payload, else our kept copy: never a download
    cap = (hit[1] if hit else None) or {}
    if not cap.get("ttm") and CAPEX_KEPT().exists():
        try:
            cap = json.loads(CAPEX_KEPT().read_text())
        except ValueError:
            cap = {}
    if not cap.get("ttm"):
        errors["capex"] = "downloading"
        _kick(fill_market)

    def capex_yoy():
        t = cap.get("ttm") or []
        return [[t[i][0], _r(t[i][1] / t[i - 4][1] - 1, 4)] for i in range(4, len(t)) if t[i - 4][1]]
    out = payload({"revenue_yoy": yoy, "basket_yoy": total_yoy, "capex_ttm": lambda: cap.get("ttm") or None, "capex_yoy": lambda: capex_yoy() or None},
                  sources=[EDGAR.format(cik=c) + "#revenue" for c in REV_CIKS.values()])
    last = {}
    for k, v in rev.items():
        if len(v) >= 5:
            last[k] = {"quarter": str(v.index[-1].to_period("Q")), "revenue": _r(v.iloc[-1], 2), "yoy": _r(v.iloc[-1] / v.iloc[-5] - 1, 4) if v.iloc[-5] else None}
    out["last"] = last
    out["capex_kpi"] = cap.get("kpi")
    out["left_out"] = [s for s in BASKET if s not in REV_CIKS]
    out["errors"] = errors
    out["as_of"] = B.latest_date(*rev.values()) if rev else None
    out["stale"] = {**out.get("stale", {}), **(cap.get("stale") or {})}
    return out


def _layout_now() -> dict:
    """Not a tab: what this server gets back from each source (status, size, start of body). /api/ai-stocks/layout."""
    from concurrent.futures import ThreadPoolExecutor
    import requests
    a, b = (pd.Timestamp.now() - pd.Timedelta(days=40)).strftime("%Y-%m-%d"), pd.Timestamp.now().strftime("%Y-%m-%d")
    nh = {"Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
    urls = {"fred vix": (FRED_VIX, {}), "cboe vix": (CBOE_VIX, {}),
            "nasdaq NVDA": (B.NASDAQ_ANY.format(sym="NVDA", cls="stocks", a=a, b=b), nh), "nasdaq SMH etf": (B.NASDAQ_ANY.format(sym="SMH", cls="etf", a=a, b=b), nh),
            "edgar PLTR": (EDGAR.format(cik=REV_CIKS["PLTR"]), CC.SEC_HEADERS)}

    def one(item):
        k, (u, h) = item
        try:
            r = requests.get(u, headers={**B.UA, **h}, timeout=25)
            return k, {"status": r.status_code, "bytes": len(r.content), "type": r.headers.get("content-type", ""), "start": r.text[:300]}
        except Exception as e:
            return k, {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with ThreadPoolExecutor(max_workers=6) as ex:
        out = dict(ex.map(one, urls.items()))
    import subprocess                                         # FRED resets python-requests connections; _base fetches it with curl
    try:
        c = subprocess.run(["curl", "-s", "-L", "--max-time", "20", "-A", B.UA["User-Agent"], "-o", "/dev/null", "-w", "%{http_code} %{size_download}", FRED_VIX],
                           capture_output=True, text=True, timeout=30)
        out["fred vix (curl)"] = c.stdout.strip() or f"exit {c.returncode}"
    except Exception as e:
        out["fred vix (curl)"] = type(e).__name__
    return out


# ------------------------------------------------------------------ SEC EDGAR, paced and cached on disk (13F and Form 4)
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
EDGAR_PACE = 0.15                   # seconds between EDGAR downloads: under 7 a second, well inside the SEC's 10
_EDGAR_TURN = __import__("threading").Lock()
_edgar_last = [0.0]


def _snap_text(url: str, max_age: float | None = None) -> str | None:
    """The text kept for `url` (memory, else the disk snapshot), when younger than max_age seconds; None otherwise. Never downloads
    and never marks a source stale: these files are refreshed by the background jobs on their own schedule."""
    from ..cache import _cache
    hit = _cache.get(f"topic:{url}")
    if hit and (max_age is None or time.time() - hit[0] < max_age):
        return hit[1]
    f = B._snap(url)
    if f.exists() and (max_age is None or time.time() - f.stat().st_mtime < max_age):
        return f.read_text(encoding="utf-8")
    return None


def edgar(url: str, ttl: float, reduce=None, min_bytes: int = 20, key: str = "") -> str:
    """For the BACKGROUND jobs: the disk copy while it is younger than ttl, else a paced download through fetch (which keeps the new
    copy, reduced, as the snapshot). Uses compute_chips' SEC User-Agent (name and email, as the SEC asks)."""
    have = _snap_text(url + key, ttl)
    if have is not None:
        return have
    with _EDGAR_TURN:
        wait = _edgar_last[0] + EDGAR_PACE - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            return fetch(url, ttl, headers={**CC.SEC_HEADERS, "Accept": "*/*"}, reduce=reduce, min_bytes=min_bytes, timeout=90,
                         **({"key": url + key} if key else {}))
        finally:
            _edgar_last[0] = time.time()


def cached_text(url: str, ttl: float = 0, reduce=None, min_bytes: int = 0, key: str = "") -> str:
    """For page views: the kept copy only (LookupError when the background job has not fetched it yet)."""
    have = _snap_text(url + key)
    if have is None:
        raise LookupError("not fetched yet")
    return have


def _reduce_subs(forms: tuple[str, ...]):
    """Submissions JSON -> only the recent filings of these forms: [[form, accession, filed, report date, primary document], ...]."""
    def go(text: str) -> str:
        r = json.loads(text)["filings"]["recent"]
        keep = [[f, a, d, p, doc] for f, a, d, p, doc in zip(r["form"], r["accessionNumber"], r["filingDate"], r["reportDate"], r["primaryDocument"]) if f in forms]
        return json.dumps({"name": json.loads(text).get("name"), "filings": keep})
    return go


# ------------------------------------------------------------------ 13F: institutions
F13_TTL = 7 * DAY                   # submissions; a filing's own files never change, so they are kept a year
FOREVER = 365 * DAY


def funds() -> list[dict]:
    return [{"name": r["name"], "short": r.get("short") or r["name"], "cik": int(r["cik"])} for r in B.manual_rows(SLUG, "funds") if r.get("cik")]


def cusip_map() -> dict[str, str]:
    """CUSIP -> ticker (data/ai-stocks/cusips.csv). A 13F row counts only when its CUSIP is here: names are never matched."""
    return {r["cusip"].upper(): r["ticker"] for r in B.manual_rows(SLUG, "cusips") if r.get("cusip") and r.get("ticker")}


def reduce_13f(cusips: dict[str, str]):
    """An information table XML -> {"total": $ of every row, "rows": n, "hold": {ticker: {"shares", "value"}}, "options": {ticker: $}}.
    Parsed streaming (iterparse, each row cleared once read); only rows whose CUSIP is in the map are kept. Share rows (no putCall)
    make the position; put and call rows are summed apart and not counted as holdings."""
    import io
    from xml.etree import ElementTree as ET

    def go(text: str) -> str:
        total, n, hold, opts = 0.0, 0, {}, {}
        for _, e in ET.iterparse(io.StringIO(text.lstrip("\ufeff"))):
            if not e.tag.endswith("infoTable"):
                continue
            g = {c.tag.rsplit("}", 1)[-1]: (c.text or "").strip() for c in e.iter()}
            v = float(g.get("value") or 0)
            total += v
            n += 1
            tk = cusips.get((g.get("cusip") or "").upper())
            if tk:
                if g.get("putCall"):
                    opts[tk] = opts.get(tk, 0.0) + v
                elif g.get("sshPrnamtType", "SH") == "SH":
                    h = hold.setdefault(tk, {"shares": 0.0, "value": 0.0})
                    h["shares"] += float(g.get("sshPrnamt") or 0)
                    h["value"] += v
            e.clear()
        if not n:
            raise ValueError("no information table rows")
        return json.dumps({"total": total, "rows": n, "hold": hold, "options": opts})
    return go


def _infotable_name(index_json: str) -> str:
    items = json.loads(index_json)["directory"]["item"]
    xs = [i["name"] for i in items if i["name"].lower().endswith(".xml") and i["name"].lower() != "primary_doc.xml"]
    if not xs:
        raise LookupError("no information table in the filing")
    return xs[0]


def classify(prev: dict, now: dict) -> list[dict]:
    """Position changes between two quarters for one fund: New (not held before), Added (more shares), Trimmed (fewer), Sold (no
    longer reported). dollars: New = the value now; Sold = minus the value before; Added and Trimmed = the change in shares at this
    quarter's end price (value / shares), so a price move alone is not a purchase."""
    out = []
    for tk in sorted(set(prev) | set(now)):
        p, n = prev.get(tk, {}).get("shares", 0) or 0, now.get(tk, {}).get("shares", 0) or 0
        if n > 0 and p <= 0:
            tag, usd = "New", now[tk]["value"]
        elif n <= 0 and p > 0:
            tag, usd = "Sold", -prev[tk]["value"]
        elif n > p:
            tag, usd = "Added", (n - p) * now[tk]["value"] / n
        elif n < p:
            tag, usd = "Trimmed", (n - p) * now[tk]["value"] / n
        else:
            continue
        out.append({"ticker": tk, "tag": tag, "usd": _r(usd, 0), "shares": _r(n, 0), "prev_shares": _r(p, 0), "value": _r(now.get(tk, {}).get("value", 0), 0)})
    return out


def consensus(cards: list[dict]) -> list[dict]:
    """Per stock: funds that opened or added it, funds that trimmed or sold it, and the net dollar change; most net buyers first."""
    per: dict[str, dict] = {}
    for c in cards:
        for ch in c.get("changes") or []:
            r = per.setdefault(ch["ticker"], {"ticker": ch["ticker"], "name": NAMES.get(ch["ticker"], ch["ticker"]), "buyers": [], "sellers": [], "net_usd": 0.0})
            (r["buyers"] if ch["tag"] in ("New", "Added") else r["sellers"]).append(c["short"] + " (" + ch["tag"].lower() + ")")
            r["net_usd"] += ch["usd"] or 0
    rows = [{**r, "n_buy": len(r["buyers"]), "n_sell": len(r["sellers"]), "net": len(r["buyers"]) - len(r["sellers"]), "net_usd": _r(r["net_usd"], 0)} for r in per.values()]
    return sorted(rows, key=lambda r: (-r["net"], -(r["net_usd"] or 0)))


def fund_card(f: dict, get) -> dict:
    """One fund's latest two 13F-HR quarters through `get` (edgar in the background job, cached_text on a page view)."""
    subs = json.loads(get(SUBMISSIONS.format(cik=f["cik"]), F13_TTL, reduce=_reduce_subs(("13F-HR",))))
    by_q: dict[str, list] = {}
    for form, acc, filed, rep, doc in subs["filings"]:                 # newest first; the first original filing of each quarter
        if rep and rep not in by_q:
            by_q[rep] = [acc, filed]
    qs = sorted(by_q, reverse=True)[:2]
    if not qs:
        raise LookupError("no 13F-HR filed")
    cmap = cusip_map()
    tables = []
    for q in qs:
        acc, filed = by_q[q]
        base = ARCHIVE.format(cik=f["cik"], acc=acc.replace("-", ""))
        name = _infotable_name(get(base + "index.json", FOREVER))
        tables.append({"quarter": q, "filed": filed, "acc": acc, "link": base + acc + "-index.htm",
                       **json.loads(get(base + name, FOREVER, reduce=reduce_13f(cmap)))})
    now, prev = tables[0], (tables[1] if len(tables) > 1 else None)
    changes = classify(prev["hold"], now["hold"]) if prev else []
    return {"name": f["name"], "short": f["short"], "cik": f["cik"], "quarter": now["quarter"], "filed": now["filed"], "link": now["link"],
            "total": _r(now["total"], 0), "positions": now["rows"], "prev_quarter": prev["quarter"] if prev else None,
            "prev_total": _r(prev["total"], 0) if prev else None, "held": {k: _r(v["value"], 0) for k, v in now["hold"].items()},
            "ai_value": _r(sum(v["value"] for v in now["hold"].values()), 0), "options": {k: _r(v, 0) for k, v in now["options"].items()},
            "changes": changes, "top": sorted(changes, key=lambda c: -abs(c["usd"] or 0))[:3],
            "net_usd": _r(sum(c["usd"] or 0 for c in changes), 0) if prev else None}


def fill_13f() -> dict:
    """BACKGROUND job: download what is missing or older than its TTL (submissions 7 days, filings once), paced."""
    res = {}
    for f in funds():
        try:
            fund_card(f, edgar)
            res[f["short"]] = "ok"
        except Exception as e:
            res[f["short"]] = type(e).__name__
    return res


def _institutions_now() -> dict:
    cards, errors = [], {}
    for f in funds():
        try:
            cards.append(fund_card(f, cached_text))
        except Exception as e:
            errors[f["short"]] = "not fetched yet" if isinstance(e, LookupError) and "fetched" in str(e) else type(e).__name__
    cs = consensus(cards)
    adding = [c for c in cards if c.get("net_usd") is not None]
    out = {"funds": cards, "consensus": cs, "errors": errors, "net_adding": sum(1 for c in adding if c["net_usd"] > 0), "with_change": len(adding),
           "stocks": list(STOCKS), "updated": int(time.time()),
           "as_of": max((c["quarter"] for c in cards), default=None), "stale": {}}
    return out


# ------------------------------------------------------------------ Form 4: insiders
F4_DAYS = 90                        # transactions shown
F4_TTL = DAY                        # submissions; each Form 4 never changes, so it is kept a year
CLUSTER_DAYS, CLUSTER_MIN = 30, 2   # a cluster buy: 2 or more insiders of one company buying within 30 days
FOREIGN = {"TSM", "ASML", "ARM"}    # file 20-F/6-K as foreign private issuers: no quarterly facts in companyfacts, insiders exempt from Form 4


PLAN_RE = __import__("re").compile(r"10b\s*5\s*[-\u2010\u2011\u2013]\s*1", __import__("re").I)   # "Rule 10b5-1", "10B5-1(c)", "10b5\u20111"


def reduce_form4(text: str) -> str:
    """A Form 4 XML -> its transaction table only: the reporting owners and their roles, whether the filing marks a Rule 10b5-1 plan
    (the aff10b5One box, or a footnote naming 10b5-1), and the open-market purchases (P) and sales (S) of non-derivative stock."""
    from xml.etree import ElementTree as ET
    root = ET.fromstring(text.lstrip("\ufeff").encode("utf-8") if text.lstrip().startswith("<?xml") else text.lstrip("\ufeff"))
    val = lambda e, path: ((e.find(path).text or "").strip() if e is not None and e.find(path) is not None else "")
    owners = []
    for o in root.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        roles = [r for r, k in (("Director", "isDirector"), ("10% owner", "isTenPercentOwner")) if val(rel, k) in ("1", "true")]
        if val(rel, "isOfficer") in ("1", "true"):
            roles.insert(0, val(rel, "officerTitle") or "Officer")
        if val(rel, "isOther") in ("1", "true") and not roles:
            roles.append(val(rel, "otherText") or "Other")
        owners.append({"name": val(o, "reportingOwnerId/rptOwnerName"), "role": ", ".join(roles)})
    notes = [f.text or "" for f in root.iter("footnote")] + [r.text or "" for r in root.iter("remarks")]
    plan = val(root, "aff10b5One").lower() in ("1", "true") or any(PLAN_RE.search(n) for n in notes)
    txns = []
    for x in root.iter("nonDerivativeTransaction"):
        code = val(x, "transactionCoding/transactionCode")
        if code not in ("P", "S"):
            continue
        try:
            sh = float(val(x, "transactionAmounts/transactionShares/value") or 0)
            px = float(val(x, "transactionAmounts/transactionPricePerShare/value") or 0)
        except ValueError:
            continue
        txns.append({"code": code, "date": val(x, "transactionDate/value")[:10], "shares": sh, "price": px})
    return json.dumps({"issuer": int(val(root, "issuer/issuerCik") or 0), "owners": owners, "plan": plan, "txns": txns})


def form4_rows(sym: str, get, today: pd.Timestamp | None = None) -> list[dict]:
    """Every open-market purchase and sale of `sym` in the last F4_DAYS days, from its Form 4 filings (issuer = the company: filings
    where the company is itself the reporting owner of another stock are left out)."""
    cik = CIKS[sym]
    today = today or pd.Timestamp.now().normalize()
    since = today - pd.Timedelta(days=F4_DAYS)
    subs = json.loads(get(SUBMISSIONS.format(cik=cik), F4_TTL, reduce=_reduce_subs(("4", "4/A")), key="#form4"))
    out = []
    for form, acc, filed, rep_, doc in subs["filings"]:
        if pd.Timestamp(filed) < since - pd.Timedelta(days=5):
            continue
        base = ARCHIVE.format(cik=cik, acc=acc.replace("-", ""))
        f = json.loads(get(base + doc.split("/")[-1], FOREVER, reduce=reduce_form4))
        if f["issuer"] and f["issuer"] != cik:
            continue
        who = " & ".join(o["name"] for o in f["owners"]) or "–"
        role = next((o["role"] for o in f["owners"] if o["role"]), "")
        for x in f["txns"]:
            if not x["date"] or pd.Timestamp(x["date"]) < since:
                continue
            out.append({"sym": sym, "name": who, "role": role, "date": x["date"], "filed": filed, "code": x["code"], "shares": _r(x["shares"], 0),
                        "price": _r(x["price"], 2), "value": _r(x["shares"] * x["price"], 0), "plan": f["plan"], "link": base + acc + "-index.htm"})
    return out


def flag_clusters(buys: list[dict]) -> list[dict]:
    """Mark each purchase made within CLUSTER_DAYS of a purchase by another insider of the same company."""
    for b in buys:
        t = pd.Timestamp(b["date"])
        others = {x["name"] for x in buys if x["sym"] == b["sym"] and abs((pd.Timestamp(x["date"]) - t).days) <= CLUSTER_DAYS}
        b["cluster"] = len(others) >= CLUSTER_MIN
    return buys


def insider_summary(rows: list[dict]) -> dict:
    buys = [r for r in rows if r["code"] == "P"]
    sells = [r for r in rows if r["code"] == "S"]
    plan = [r for r in sells if r["plan"]]
    return {"buys": sorted(buys, key=lambda r: r["date"], reverse=True),
            "sales": {"n": len(sells), "insiders": len({r["name"] for r in sells}), "shares": _r(sum(r["shares"] or 0 for r in sells), 0),
                      "value": _r(sum(r["value"] or 0 for r in sells), 0), "plan_value": _r(sum(r["value"] or 0 for r in plan), 0), "plan_n": len(plan)}}


def _insiders_now() -> dict:
    per, errors, buys = {}, {}, []
    for sym in STOCKS:
        if sym in FOREIGN:
            continue
        try:
            rows = form4_rows(sym, cached_text)
        except Exception as e:
            errors[sym] = "not fetched yet" if isinstance(e, LookupError) and "fetched" in str(e) else type(e).__name__
            continue
        per[sym] = rows
        buys += [r for r in rows if r["code"] == "P"]
    flag_clusters(buys)
    stocks = {s: insider_summary(r) for s, r in per.items()}
    today = pd.Timestamp.now().normalize()
    last30 = [b for b in buys if pd.Timestamp(b["date"]) >= today - pd.Timedelta(days=30)]
    return {"buys": sorted(buys, key=lambda r: (r["date"], r["value"] or 0), reverse=True), "stocks": stocks, "errors": errors,
            "foreign": sorted(FOREIGN & set(STOCKS)), "days": F4_DAYS, "cluster_days": CLUSTER_DAYS,
            "buys30": len(last30), "clusters30": sorted({b["sym"] for b in last30 if b["cluster"]}),
            "as_of": max((r["filed"] for rs in per.values() for r in rs), default=None), "updated": int(time.time()), "stale": {}}


# ------------------------------------------------------------------ per-stock fundamentals (companyfacts, for the stock panel)
FACT_TAGS = {"rev": CC.REVENUE_TAGS, "gp": ("GrossProfit",), "cogs": ("CostOfRevenue", "CostOfGoodsAndServicesSold"), "op": ("OperatingIncomeLoss",),
             "ni": ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"), "eps": ("EarningsPerShareDiluted",), "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
             "capex": CC.CAPEX_TAGS, "eq": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"), "debt": ("LongTermDebt",), "debt_nc": ("LongTermDebtNoncurrent",),
             "debt_c": ("LongTermDebtCurrent",)}
INSTANT = {"eq", "debt", "debt_nc", "debt_c"}
FORMS = ("10-Q", "10-K", "10-Q/A", "10-K/A")


def reduce_facts(text: str) -> str:
    """companyfacts -> the us-gaap tags FACT_TAGS uses, in USD (EPS in USD per share), from 10-Q and 10-K only."""
    j = json.loads(text)
    g = (j.get("facts") or {}).get("us-gaap") or {}
    keep = {}
    for tags in FACT_TAGS.values():
        for tg in tags:
            units = (g.get(tg) or {}).get("units") or {}
            facts = units.get("USD/shares" if tg == "EarningsPerShareDiluted" else "USD") or []
            rows = [{k: f.get(k) for k in ("start", "end", "val", "filed", "form")} for f in facts if f.get("form") in FORMS]
            if rows:
                keep[tg] = rows
    return json.dumps({"taxonomies": sorted((j.get("facts") or {}).keys()), "facts": keep})


def _instant(facts: list[dict]) -> pd.Series:
    per = {}
    for f in sorted(facts, key=lambda f: f.get("filed") or ""):
        if f.get("end") and f.get("val") is not None and not f.get("start"):
            per[pd.Timestamp(f["end"])] = float(f["val"])
    return pd.Series(per, dtype=float).sort_index()


def _series(facts: dict, key: str) -> pd.Series:
    """One measure by period end; where tags overlap, the tag with the latest data wins (Nvidia's revenue tag of 2022 is not used)."""
    make = _instant if key in INSTANT else CC.quarterly
    ss = sorted((make(facts[t]) for t in FACT_TAGS[key] if t in facts), key=lambda s: s.index.max() if len(s) else pd.Timestamp(0))
    out = pd.Series(dtype=float)
    for s in ss:
        out = s.combine_first(out) if len(out) else s
    return out.sort_index()


def ttm(s: pd.Series) -> pd.Series:
    """Sum of four consecutive quarters (the four ends spanning 250-300 days), else a gap."""
    s = s.dropna()
    out = {}
    for i in range(3, len(s)):
        if 250 <= (s.index[i] - s.index[i - 3]).days <= 300:
            out[s.index[i]] = s.iloc[i - 3:i + 1].sum()
    return pd.Series(out, dtype=float)


def fundamentals_of(reduced: str, today: pd.Timestamp | None = None) -> dict:
    """Trailing-four-quarter measures from 10-Q and 10-K facts, each with its quarterly history (5 years) for a sparkline."""
    j = json.loads(reduced)
    f = j["facts"]
    today = today or pd.Timestamp.now().normalize()
    S = {k: _series(f, k) for k in FACT_TAGS}
    if not len(S["rev"]):
        return {"available": False, "why": "no US GAAP revenue facts from 10-Q or 10-K filings in EDGAR", "taxonomies": j.get("taxonomies")}
    rev, op, ni, eps = ttm(S["rev"]), ttm(S["op"]), ttm(S["ni"]), ttm(S["eps"])
    gp = ttm(S["gp"]) if len(S["gp"]) else ttm((S["rev"] - S["cogs"]).dropna())
    fcf = ttm(S["cfo"]) - ttm(S["capex"]).reindex(ttm(S["cfo"]).index).fillna(0)
    eq = S["eq"].reindex(rev.index, method="ffill", tolerance=pd.Timedelta(days=10)) if len(S["eq"]) else pd.Series(dtype=float)
    cands = [s for s in (S["debt"], S["debt_nc"].add(S["debt_c"], fill_value=0) if len(S["debt_nc"]) else pd.Series(dtype=float)) if len(s)]
    debt = max(cands, key=lambda s: s.index.max()) if cands else pd.Series(dtype=float)       # whichever is reported up to date
    debt = debt.reindex(rev.index, method="ffill", tolerance=pd.Timedelta(days=10)) if len(debt) else pd.Series(dtype=float)

    def growth(x):
        b = x.shift(4)
        span = pd.Series(x.index, index=x.index).diff(4).dt.days
        return (x / b - 1).where((b > 0) & span.between(350, 380))
    m = {"rev_growth": growth(rev), "eps_growth": growth(eps), "gross_margin": gp / rev, "op_margin": op / rev, "fcf": fcf / 1e9,
         "roe": ni / eq.where(eq > 0) if len(eq) else pd.Series(dtype=float), "debt_equity": debt / eq.where(eq > 0) if len(eq) and len(debt) else pd.Series(dtype=float)}
    last_end = S["rev"].index.max()
    filed = max((x.get("filed") or "", x.get("form") or "", x.get("end") or "") for tg in FACT_TAGS["rev"] for x in f.get(tg, []))
    out = {"available": True, "period_end": str(last_end.date()), "form": filed[1], "filed": filed[0], "stale": bool((today - last_end).days > 200), "metrics": {}}
    for k, s in m.items():
        s = s.replace([np.inf, -np.inf], np.nan).dropna()
        s = s[s.index >= last_end - pd.Timedelta(days=5 * 365 + 10)]
        cur = len(s) and s.index[-1] >= last_end - pd.Timedelta(days=10)      # a figure for the latest quarter, not an older one
        out["metrics"][k] = {"v": _r(s.iloc[-1], 4) if cur else None, "end": str(s.index[-1].date()) if len(s) else None, "spark": _pts(s, 4)}
    return out


def _companies_now() -> dict:
    """Not a tab: each stock's fundamentals for the stock panel, from the copies the background job kept."""
    out, errors = {}, {}
    for sym in STOCKS:
        if sym in FOREIGN:
            out[sym] = {"available": False, "foreign": True,
                        "why": "files 20-F and 6-K as a foreign issuer (TSMC and ASML under IFRS), so EDGAR has no quarterly facts for it"}
            continue
        try:
            out[sym] = fundamentals_of(cached_text(EDGAR.format(cik=CIKS[sym]), key="#panel"))
        except Exception as e:
            errors[sym] = "not fetched yet" if isinstance(e, LookupError) and "fetched" in str(e) else type(e).__name__
    return {"stocks": out, "errors": errors, "names": NAMES, "ciks": CIKS, "updated": int(time.time()), "stale": {},
            "as_of": max((v["period_end"] for v in out.values() if v.get("available")), default=None)}


def fill_insiders() -> dict:
    """BACKGROUND job: each company's submissions (a day), the Form 4 filings of the last 90 days (once each) and its companyfacts cut
    down to the panel's tags (a day), paced."""
    res = {}
    for sym in STOCKS:
        if sym in FOREIGN:
            continue
        try:
            form4_rows(sym, edgar)
            edgar(EDGAR.format(cik=CIKS[sym]), DAY, reduce=reduce_facts, key="#panel")
            res[sym] = "ok"
        except Exception as e:
            res[sym] = type(e).__name__
    return res


# ------------------------------------------------------------------ midterms: an event study of the 12 months after each US midterm election
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
# broad market: the OECD's US share-price index (monthly average of daily closes, FRED SPASTT01USM661N, from 1957), the only free series
# reaching back to the 1958 midterm; the S&P 500's daily closes (FRED SP500) cover only the last ten years
MARKET_SERIES, SP500_SERIES = "SPASTT01USM661N", "SP500"
# the AI proxy of each cycle: the index the era's leading technology companies traded in, daily from FRED; the AI basket from 2022
PROXY_SERIES = {"NASDAQCOM": "Nasdaq Composite", "NASDAQ100": "Nasdaq-100"}
MIDTERM_FIRST = 1958
YEAR_DAYS = 252                     # trading days in the path chart (about 12 months)


def election_day(y: int) -> pd.Timestamp:
    """US general election: the Tuesday after the first Monday of November."""
    d = pd.Timestamp(f"{y}-11-01")
    monday = d + pd.Timedelta(days=(0 - d.weekday()) % 7)
    return monday + pd.Timedelta(days=1)


def midterm_years(today: pd.Timestamp | None = None) -> list[int]:
    today = today or pd.Timestamp.now().normalize()
    return [y for y in range(MIDTERM_FIRST, today.year + 1, 4) if election_day(y) <= today]


def proxy_for(y: int) -> str | None:
    """The tech proxy of a cycle: Nasdaq Composite from 1974 (it starts in 1971), Nasdaq-100 from 1986 (it starts in 1985);
    none before 1974. The AI basket is added alongside from 2022 (it starts in 2020)."""
    return "NASDAQ100" if y >= 1986 else "NASDAQCOM" if y >= 1974 else None


FRED_SEED = B.MANUAL_DIR / SLUG / "fred"     # committed copies (cut to the midterm windows) for when FRED has never answered this server
FRED_TIMEOUT = 30
VIX_TTL = 3 * HOUR                  # under the 6-hour background cadence, so every run asks Cboe again (12 hours missed Monday's close until Tuesday)
FRED_RETRY_S = DAY                 # FRED is tried at most once a day (it times out from Railway: /api/health would fill with it)
_MT_RUNNING = threading.Lock()


def midterm_windows(text: str) -> str:
    """fetch(reduce=...): a FRED CSV cut to what the study reads, so memory, snapshot and seed stay small: a monthly series whole, a
    daily one only from 10 days before each midterm to 380 days after it (the current cycle included)."""
    lines = text.strip().splitlines()
    if len(lines) < 3:
        return text
    days = [ln.split(",", 1)[0] for ln in lines[1:]]
    if len(days) < 2000:                                                  # monthly (or short): keep it all
        return text
    wins = [(str((election_day(y) - pd.Timedelta(days=10)).date()), str((election_day(y) + pd.Timedelta(days=380)).date()))
            for y in range(MIDTERM_FIRST, pd.Timestamp.now().year + 1, 4)]
    keep = [ln for ln, d in zip(lines[1:], days) if any(a <= d <= b for a, b in wins)]
    return "\n".join([lines[0], *keep])


def parse_fred(text: str, sid: str) -> pd.Series:
    d = pd.read_csv(StringIO(text), dtype=str)
    if len(d.columns) < 2:
        raise ValueError(f"FRED {sid}: layout changed")
    s = pd.Series(pd.to_numeric(d.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(d.iloc[:, 0], errors="coerce"))
    s = s[s.index.notna()].dropna().sort_index()
    if len(s) < 20:
        raise ValueError(f"FRED {sid}: {len(s)} rows")
    return s


def fred_series(sid: str) -> pd.Series:
    """BACKGROUND / tests: download a FRED series (curl, then requests: B.fred_csv), cut to the midterm windows; raises when FRED did not answer."""
    return parse_fred(B.fred_csv(FRED_CSV.format(sid=sid), timeout=FRED_TIMEOUT, min_bytes=500, reduce=midterm_windows), sid)


def fred_kept(sid: str) -> tuple[pd.Series, str | None]:
    """For page views, never a download: the copy fetched last (memory, then the snapshot on the volume), else the committed seed.
    Returns the series and, when it is the seed, the seed's last date (shown as a stale source)."""
    url = FRED_CSV.format(sid=sid)
    try:
        return parse_fred(B.cached_only(url), sid), None
    except LookupError:
        pass
    f = FRED_SEED / f"{sid}.csv"
    if not f.exists():
        raise LookupError("not fetched yet")
    s = parse_fred(f.read_text(encoding="utf-8"), sid)
    return s, str(s.index[-1].date())


def fill_midterms() -> dict:
    """BACKGROUND job: the four FRED series, in parallel, each at most FRED_TIMEOUT seconds (curl retries twice); then the Midterms
    payload is dropped from the cache so the next view reads the fresh copies. Also started by a page view that finds no copy."""
    from concurrent.futures import ThreadPoolExecutor
    from ..cache import _cache
    if not _MT_RUNNING.acquire(blocking=False):
        return {"midterms": "already running"}
    try:
        mark = B.SNAP_DIR / "ai-stocks-midterms-fred-try.txt"           # on the volume: a restart does not reset the once-a-day rule
        try:
            last = float(mark.read_text())
        except (OSError, ValueError):
            last = 0.0
        if time.time() - last < FRED_RETRY_S:
            return {"midterms": "FRED tried less than a day ago"}
        B.SNAP_DIR.mkdir(parents=True, exist_ok=True)
        mark.write_text(str(time.time()))

        def one(sid):
            try:
                fred_series(sid)
                url = FRED_CSV.format(sid=sid)
                if url in B.STALE and (FRED_SEED / f"{sid}.csv").exists():   # fetch served its old snapshot: FRED failed all the same
                    handled(url, "FRED does not answer the server; history from the committed copy, the current cycle from SPY and QQQ")
                    return sid, "stale"
                return sid, "ok"
            except Exception as e:
                if (FRED_SEED / f"{sid}.csv").exists():                 # the page reads the seed and the ETFs: no alert for this
                    handled(FRED_CSV.format(sid=sid), "FRED does not answer the server; history from the committed copy, the current cycle from SPY and QQQ")
                return sid, "stale" if isinstance(e, B.StaleServed) else type(e).__name__
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = dict(ex.map(one, (MARKET_SERIES, SP500_SERIES, *PROXY_SERIES)))
        _cache.pop(f"topic:{SLUG}:midterms", None)
        return res
    finally:
        _MT_RUNNING.release()


def _kick_midterms() -> None:
    if not _MT_RUNNING.locked():
        threading.Thread(target=fill_midterms, daemon=True, name="fill_midterms").start()


def fwd_daily(s: pd.Series, t: pd.Timestamp, days: int = 365) -> tuple[float | None, bool]:
    """Return from the last close on or before t to the last close on or before t + days; (value so far, True) when not yet complete."""
    a = s[s.index <= t]
    if not len(a) or (t - a.index[-1]).days > 7:
        return None, False
    end = t + pd.Timedelta(days=days)
    b = s[s.index <= end]
    partial = s.index[-1] < end
    return _r(b.iloc[-1] / a.iloc[-1] - 1, 4), partial


def worst_daily(s: pd.Series, t: pd.Timestamp, days: int = 365):
    """The deepest fall below the election-day close in the next `days` calendar days (0 when it never closed lower)."""
    a = s[s.index <= t]
    if not len(a) or (t - a.index[-1]).days > 7:
        return None
    fut = s[(s.index > t) & (s.index <= t + pd.Timedelta(days=days))]
    return _r(min(0.0, fut.min() / a.iloc[-1] - 1), 4) if len(fut) else None


def fwd_monthly(s: pd.Series, t: pd.Timestamp, months: int = 12):
    """Election month's average to the same month a year on (monthly series dated the 1st); None until that month is published."""
    m0, m1 = t.to_period("M").to_timestamp(), (t.to_period("M") + months).to_timestamp()
    return _r(s[m1] / s[m0] - 1, 4) if m0 in s.index and m1 in s.index else None


def path(s: pd.Series, t: pd.Timestamp, n: int = YEAR_DAYS) -> list[list]:
    """[[trading day after the election, level rebased to 100 at the election-day close]] for the path chart."""
    a = s[s.index <= t]
    if not len(a) or (t - a.index[-1]).days > 7:
        return []
    seg = pd.concat([a.iloc[-1:], s[s.index > t].iloc[:n]])
    return [[i, _r(100 * v / seg.iloc[0], 2)] for i, v in enumerate(seg.values)]


def _midterms_now() -> dict:
    """Reads kept copies only (fred_kept) and answers at once; fill_midterms downloads. A series never fetched and not seeded starts
    the download and shows as pending."""
    from ..cache import _cache
    errors, ser, seeded = {}, {}, {}
    for sid in (MARKET_SERIES, SP500_SERIES, *PROXY_SERIES):
        try:
            ser[sid], seed = fred_kept(sid)
            if seed:
                seeded[sid] = seed
        except Exception as e:
            errors[sid] = "downloading" if isinstance(e, LookupError) else type(e).__name__
    if errors or seeded:
        _kick_midterms()                                                # returns at once; fill_midterms tries FRED at most once a day
    ai, etf = None, {}
    try:                                                                 # kept closes only (_prices never downloads): Pending when none
        m = _model()
        ai, etf = m["idx"], {k: m["px"][k] for k in ("SPY", "QQQ") if k in m["px"]}
    except Pending:
        errors["AI basket"] = "prices downloading"
    except Exception as e:
        errors["AI basket"] = type(e).__name__
    mkt, sp = ser.get(MARKET_SERIES), ser.get(SP500_SERIES)
    rows, paths = [], {}
    for y in midterm_years():
        t = election_day(y)
        row = {"year": y, "date": str(t.date())}
        row["market"] = fwd_monthly(mkt, t) if mkt is not None else None
        if sp is not None and sp.index[0] <= t:
            row["sp500"], row["sp500_partial"] = fwd_daily(sp, t)
            row["sp500_worst"] = worst_daily(sp, t)
        pid = proxy_for(y)
        if pid and pid in ser:
            r, p = fwd_daily(ser[pid], t)
            row["proxy"] = {"sid": pid, "name": PROXY_SERIES[pid], "r12": r, "partial": p, "r6": fwd_daily(ser[pid], t, 182)[0],
                            "worst": worst_daily(ser[pid], t)}
            paths[str(y)] = path(ser[pid], t)
        if ai is not None and ai.index[0] <= t:
            r, p = fwd_daily(ai, t)
            row["ai"] = {"r12": r, "partial": p, "r6": fwd_daily(ai, t, 182)[0], "worst": worst_daily(ai, t)}
            paths[f"{y} AI basket"] = path(ai, t)
        row["complete"] = pd.Timestamp.now().normalize() >= t + pd.Timedelta(days=365)
        if not row["complete"]:                                         # the cycle under way: Nasdaq's SPY and QQQ closes (fresh), not FRED
            if "SPY" in etf and etf["SPY"].index[0] <= t:
                row["sp500"], row["sp500_partial"] = fwd_daily(etf["SPY"], t)
                row["sp500_worst"], row["sp500_source"] = worst_daily(etf["SPY"], t), "SPY"
            if "QQQ" in etf and etf["QQQ"].index[0] <= t and proxy_for(y) == "NASDAQ100":
                r, p = fwd_daily(etf["QQQ"], t)
                row["proxy"] = {"sid": "QQQ", "name": "Nasdaq-100 (QQQ)", "r12": r, "partial": p, "r6": fwd_daily(etf["QQQ"], t, 182)[0],
                                "worst": worst_daily(etf["QQQ"], t)}
                paths[str(y)] = path(etf["QQQ"], t)
        rows.append(row)
    done = [r for r in rows if r["complete"]]

    def summ(vals):
        v = [x for x in vals if x is not None]
        return {"n": len(v), "median": _r(float(np.median(v)), 4) if v else None, "mean": _r(float(np.mean(v)), 4) if v else None,
                "up": sum(1 for x in v if x > 0), "min": _r(min(v), 4) if v else None, "max": _r(max(v), 4) if v else None}
    proxy_done = [r["proxy"]["r12"] for r in done if r.get("proxy")]
    med_path = []
    full = [p for k, p in paths.items() if "AI" not in k and len(p) > YEAR_DAYS]
    if full:
        med_path = [[i, _r(float(np.median([p[i][1] for p in full])), 2)] for i in range(YEAR_DAYS + 1)]
    cur = rows[-1] if rows and not rows[-1]["complete"] else None
    out = {"rows": rows[::-1], "summary": {"market": summ([r["market"] for r in done]), "proxy": summ(proxy_done),
                                           "sp500": summ([r.get("sp500") for r in done])},
           "paths": paths, "median_path": med_path, "current": cur, "errors": errors, "proxies": PROXY_SERIES,
           "stale": {**stale_info_fred(), **{FRED_CSV.format(sid=k): v for k, v in seeded.items()}}, "seeded": seeded,
           "pending": any(v == "downloading" for v in errors.values()), "updated": int(time.time())}
    out["as_of"] = B.latest_date(*[s for s in ser.values()]) if ser else None
    return out


def stale_info_fred() -> dict:
    return B.stale_info([FRED_CSV.format(sid=s) for s in (MARKET_SERIES, SP500_SERIES, *PROXY_SERIES)])


# ------------------------------------------------------------------ readings and signals (cached payloads only)
def _cached_payload(name: str) -> dict:
    from ..cache import _cache
    return (_cache.get(f"topic:{SLUG}:{name}") or (0, {}))[1] or {}


def _band(x, lo, hi):
    return 0 if x is None else 1 if x > hi else -1 if x < lo else 0


def READINGS() -> list[dict]:
    """Headline figures per tab as they read now, from cached payloads. lean +1 = healthier setup, -1 = more stress."""
    out = []

    def add(tab, key, label, value, lean, note):
        if value is not None:
            out.append({"tab": tab, "key": key, "label": label, "value": value, "lean": lean, "note": note})
    s, d, t, p, f, u = (_cached_payload(n) for n in ("setup", "drawdown", "trend", "dips", "fear", "fundamentals"))
    n = s.get("now") or {}
    if n.get("n"):
        add("setup", "above200", "Stocks above their 200-day average (of 13)", n.get("above200"), _band(n["above200"] / n["n"], 0.4, 0.6),
            "+1 when more than 60% are above, -1 when fewer than 40%")
    sn = s.get("score_now") or {}
    if sn.get("v") is not None:
        add("setup", "setup_score", "AI Setup Score (0 = washout, 100 = euphoria)", sn["v"], _band(sn["v"], 20, 80),
            "+1 above 80 (broad strength), -1 below 20 (fear); below 10 or above 90 is the signal")
    dd = (d.get("current") or {}).get("dd")
    if dd is not None:
        add("drawdown", "basket_drawdown", "AI basket below its high (%)", _r(100 * dd, 1), 1 if dd > -0.05 else -1 if dd < -0.10 else 0,
            "+1 within 5% of the high, -1 more than 10% below")
    tn = t.get("now") or {}
    if tn.get("breadth50") is not None:
        add("trend", "breadth_50d", "Share of the basket above its 50-day average (%)", _r(100 * tn["breadth50"], 0), _band(tn["breadth50"], 0.4, 0.6),
            "+1 above 60%, -1 below 40%")
    if tn.get("rsi") is not None:
        add("trend", "rsi_basket", "Basket RSI 14", tn["rsi"], _band(tn["rsi"], 40, 60), "+1 above 60, -1 below 40")
    if tn.get("state"):
        add("trend", "cross", "Basket 50-day vs 200-day average", "50 above 200" if tn["state"] == "golden" else "50 below 200",
            1 if tn["state"] == "golden" else -1, "+1 while the 50-day is above the 200-day")
    if p.get("rows") is not None:
        add("dips", "past_dips", "Past basket drawdowns of 15% or more since 2020", p.get("n"), 0, "context only: the sample the forward returns come from")
    v = (f.get("vix_now") or {}).get("v")
    if v is not None:
        add("fear", "vix", "VIX", v, 1 if v < 20 else -1 if v > 25 else 0, "+1 below 20, -1 above 25")
    g = (((f.get("relative") or {}).get("AI basket vs QQQ") or {}).get("3m") or {}).get("gap")
    if g is not None:
        add("fear", "ai_vs_qqq", "AI basket minus QQQ, 3-month return (pts)", g, _band(g, -3, 3), "+1 when AI leads by more than 3 points, -1 when it lags by more")
    ins = _cached_payload("institutions")
    if ins.get("with_change"):
        k, n = ins["net_adding"], ins["with_change"]
        add("institutions", "funds_net_adding", f"Funds net-adding AI stocks in their latest 13F (of {n})", k, _band(k / n, 0.4, 0.6),
            "+1 when more than 60% of the funds added to the dashboard's stocks on the quarter, -1 when fewer than 40%")
    ii = _cached_payload("insiders")
    if ii.get("stocks"):
        cl = ii.get("clusters30") or []
        add("insiders", "insider_buys_30d", "Insider open-market purchases across both groups, last 30 days", ii.get("buys30", 0), 1 if cl else 0,
            "+1 when there is a cluster buy (2 or more insiders of one company within 30 days)" + (": " + ", ".join(cl) if cl else "; 0 otherwise (selling is mostly planned or tax-driven, so it is not counted)"))
    by = u.get("basket_yoy") or []
    if by:
        add("fundamentals", "revenue_yoy", "Basket revenue growth on a year, latest quarter (%)", _r(100 * by[-1][1], 1),
            _band(by[-1][1] - (by[-2][1] if len(by) >= 2 else by[-1][1]), -0.02, 0.02), "+1 when growth sped up by more than 2 points on the quarter before, -1 when it slowed")
    mt = _cached_payload("midterms")
    c, mp = mt.get("current") or {}, mt.get("median_path") or []
    cp = (mt.get("paths") or {}).get(str(c.get("year"))) or []
    if c and cp and len(mp) > len(cp) - 1:
        day, now = cp[-1]
        gap = _r(now - mp[day][1], 1)
        add("midterms", "midterm_vs_median", f"{c['year']} midterm: Nasdaq-100 against the median past cycle, day {day} (points, 100 = election day)", gap,
            _band(gap, -3, 3), "+1 when this cycle is more than 3 points ahead of the median midterm path at the same trading day, -1 when more than 3 behind")
    return out


def SIGNALS() -> list[dict]:
    """The owner's approved watch points (data/signals/watchlist.json, approved 6 Nov 2026), from cached payloads only.
    lean +1 = healthier setup, -1 = more stress. Each crossed comes from its own test."""
    out = []

    s, t, f = _cached_payload("setup"), _cached_payload("trend"), _cached_payload("fear")
    px_day = s.get("as_of") or f.get("as_of")                       # the latest close the prices reach

    def add(key, tab, label, value, unit, lean, watch, crossed, note=None):
        if key != "vix" and px_day:                                  # the VIX note gives its own date
            note = "; ".join(x for x in (note, f"close of {pd.Timestamp(px_day).strftime('%-d %b %Y')}") if x)
        out.append({"key": key, "tab": tab, "label": label, "value": value, "unit": unit, "lean": lean, "watch": watch, "crossed": bool(crossed),
                    **({"note": note} if note else {})})
    dd = s.get("dd") or []
    if dd:
        now = dd[-1][1]
        recent = [v for ts, v in dd if ts >= dd[-1][0] - 91 * 86400]
        was_deep = min(recent) <= -0.10
        repaired = now >= -0.05 and was_deep
        add("basket_drawdown", "drawdown", "AI basket drawdown from its high", _r(100 * now, 1), "%", 1 if now > -0.05 else -1 if now < -0.10 else 0,
            "deeper than -20% (a bear market), or back within -5% (dip repaired)", now < -0.20 or repaired,
            "bear market" if now < -0.20 else f"repaired: within 5% of the high after {min(recent) * 100:.0f}% in the last 3 months" if repaired
            else f"low in the last 3 months {min(recent) * 100:.1f}%; 'repaired' counts only after a 10%+ dip")
    b = s.get("breadth50") or []
    if b:
        now = b[-1][1]
        low3m = min(v for ts, v in b if ts >= b[-1][0] - 91 * 86400)
        back = now > 0.60 and low3m < 0.40
        add("breadth_50d", "trend", "Share of the basket above its 50-day average", _r(100 * now, 0), "%", _band(now, 0.4, 0.6),
            "below 20% (washout) or back above 60% (recovery broadening)", now < 0.20 or back,
            "washout" if now < 0.20 else "recovery broadening" if back else f"low in the last 3 months {low3m * 100:.0f}%; 'back above 60%' counts after a dip below 40%")
    sc = s.get("score") or []
    if sc:
        v = sc[-1][1]
        add("setup_score", "setup", "AI Setup Score", v, "", _band(v, 20, 80), "below 10 (washout) or above 90 (stretched)", v < 10 or v >= 90,
            "washout: the band that has come near past bottoms" if v < 10 else "stretched: the band that has come before drawdowns" if v >= 90
            else f"band: {band_of(v)}")
    vn = f.get("vix_now") or {}
    v, vdate, vsrc = vn.get("v"), vn.get("date"), f.get("vix_source")
    if v is None and s.get("vix"):
        v = s["vix"][-1][1]
        vdate, vsrc = str(pd.Timestamp(s["vix"][-1][0], unit="s").date()), s.get("vix_source")
        m = max(x for ts, x in s["vix"] if ts >= s["vix"][-1][0] - 31 * 86400)
    else:
        m = vn.get("max_1m")
    if v is not None:
        calm = v < 20 and m is not None and m > 25
        what = "fear" if v > 30 else f"back below 20 after {m:.0f} in the last month" if calm else (f"high in the last month {m:.1f}" if m is not None else "")
        px = f.get("as_of") or s.get("as_of")                       # the latest close of the prices
        when = (f"close of {pd.Timestamp(vdate).strftime('%-d %b %Y')}" + (f" ({vsrc})" if vsrc else "")) if vdate else ""
        lag = f"; lags the prices (to {pd.Timestamp(px).strftime('%-d %b')})" if vdate and px and vdate < px else ""
        add("vix", "fear", "VIX", v, "", 1 if v < 20 else -1 if v > 25 else 0, "above 30 (fear), or back below 20 after being above 25 in the last month",
            v > 30 or calm, "; ".join(x for x in (what, when + lag) if x) or None)
    g = ((f.get("relative") or {}).get("AI basket vs QQQ") or {}).get("3m") or {}
    if g.get("gap") is not None:
        add("ai_vs_qqq", "fear", "AI basket minus QQQ, 3-month return", g["gap"], " pts", _band(g["gap"], -3, 3), "a 10-point gap either way", abs(g["gap"]) >= 10,
            f"AI basket {g['a'] * 100:+.1f}%, QQQ {g['b'] * 100:+.1f}%")
    return out


# ------------------------------------------------------------------ cached endpoints
def _cached_ep(name, fn, ttl=6 * 3600):
    """A tab's payload, cached; when its prices were never fetched it answers at once with {"pending": ...} (fill_prices drops it when done)."""
    from ..cache import _cached

    def go():
        try:
            return fn()
        except Pending as e:
            return {"pending": str(e), "stale": {}, "updated": int(time.time()), "as_of": None}
    return lambda: _cached(f"topic:{SLUG}:{name}", ttl, go)


def _prices():
    """The kept closes for every tab (raises Pending when none were ever fetched; that is not cached, so the next view looks again)."""
    from ..cache import _cached
    return _cached(f"topic:{SLUG}:prices", 6 * 3600, _prices_now)
ENDPOINTS = {"setup": _cached_ep("setup", _setup_now), "drawdown": _cached_ep("drawdown", _drawdown_now), "trend": _cached_ep("trend", _trend_now),
             "dips": _cached_ep("dips", _dips_now), "fear": _cached_ep("fear", _fear_now), "fundamentals": _cached_ep("fundamentals", _fundamentals_now),
             "institutions": _cached_ep("institutions", _institutions_now, 1800), "insiders": _cached_ep("insiders", _insiders_now, 1800),
             "companies": _cached_ep("companies", _companies_now, 1800),
             "midterms": _cached_ep("midterms", _midterms_now, 600),
             "layout": _cached_ep("layout", _layout_now, 1800)}
BACKGROUND = [fill_prices, fill_market, fill_midterms, fill_13f, fill_insiders]             # slow, paced EDGAR downloads the server runs outside page requests (app/server.py _warm)
