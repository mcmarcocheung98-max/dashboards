"""Shared plumbing for the dashboards: fetch with a disk snapshot, hand-entered series, payload helpers.

Every dashboard module (housing.py, ai_jobs.py, ...) follows public_charts.py: ENDPOINTS = {name: fn}, each fn cached, each chart
built with _part so one dead source blanks one chart. What is new here:

  fetch(url, ttl)      download, cache in memory for `ttl` seconds AND keep the raw text on the volume (SNAPSHOT_DIR, see config.py). When the source
                       is down the last snapshot is served instead and the payload says since when ("stale"), so a visitor sees the last
                       good chart with a small warning rather than nothing.
  manual(slug, name)   a hand-entered series from data/<slug>/<name>.csv (date,value,source,note; or date,series,value,...)
                       for data that has no free API (announcements, surveys). Adding a point = one committed line; Railway redeploys.
  payload(parts)       builds {key: value, key_error: ..., as_of, stale} from {key: fn}.
  handled(key, how)    a failure the page already makes up for (another source answered, the source is closed to servers and the card
                       says so): /api/health still lists it as failing, with `handled`, but raises no alert.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import threading
import time
from urllib.parse import urlparse
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from ..cache import _cached, _num
from ..config import DATA_DIR, SNAP_DIR

MANUAL_DIR = DATA_DIR
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "text/csv,application/json,text/plain,*/*"}
HOUR, DAY = 3600, 86400


def _r(x, d: int = 4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, d) if np.isfinite(x) else None


def _pts(s: pd.Series, d: int = 4, since: pd.Timestamp | None = None) -> list[list]:
    s = pd.to_numeric(s, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if since is not None:
        s = s[s.index >= since]
    return [[int(pd.Timestamp(t).timestamp()), _r(v, d)] for t, v in s.items()]


def _part(out: dict, key: str, fn) -> None:
    """Fill out[key] from fn(); on failure leave None and say why (type only), so one dead source blanks one chart."""
    try:
        out[key] = fn()
    except Exception as e:
        out[key] = None
        out[f"{key}_error"] = type(e).__name__


def _years_ago(n: float) -> pd.Timestamp:
    return pd.Timestamp.now("UTC").tz_localize(None).normalize() - pd.Timedelta(days=int(n * 365.25))


def _last(s: pd.Series):
    s = pd.to_numeric(s, errors="coerce").dropna()
    return (str(s.index[-1].date()), _r(s.iloc[-1], 4)) if len(s) else (None, None)


# ------------------------------------------------------------------ fetch with a disk snapshot
STALE: dict[str, float] = {}            # url -> snapshot time, for sources served from the snapshot because the download failed
HEALTH: dict[str, dict] = {}            # url -> {"module", "ok", "fail", "error"}: last success / failure (unix s) of each real download
COOLDOWN: dict[str, float] = {}         # host -> unix s until which it is not asked again, after it answered 429 or timed out
COOL_WHY: dict[str, str] = {}           # host -> why it is cooling down, for the error the skipped calls report
COOL_S, COOL_MAX_S = 15 * 60, 2 * 3600  # how long a 429 keeps a host quiet when it sends no (or an absurd) Retry-After
TIMEOUT_COOL_S = 10 * 60                # how long a request timeout keeps a host quiet (Nasdaq timed out from Railway on 17-18 Dec 2026:
                                        # each page view waited 60 s per symbol, and pages that read several symbols never loaded)


def _caller_module() -> str:
    """The dashboard module that asked for this download (app.topics.<name>), for grouping /api/health by dashboard."""
    import inspect
    for f in inspect.stack()[2:12]:
        m = f.frame.f_globals.get("__name__", "")
        if m.startswith("app.topics.") and not m.endswith("._base"):
            return m.rsplit(".", 1)[1]
    return "unknown"


def _snap(url: str) -> Path:
    return SNAP_DIR / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt")


def _download(url: str, timeout: int = 60, curl: bool = False, headers: dict | None = None, binary: bool = False, post: dict | None = None) -> str:
    """The body as text. binary=True returns the bytes decoded as latin-1 (lossless: .encode("latin-1") gives the bytes back), so a
    workbook or zip goes through the same snapshot path as a CSV."""
    if curl:    # FRED (and some UK sites) reset python-requests connections (TLS fingerprinting); plain curl is unaffected (see events._curl)
        cmd = ["curl", "-s", "-L", "--http1.1", "--retry", "2", "--max-time", str(timeout), "-A", UA["User-Agent"], "-w", "\n%{http_code}", url]   # --http1.1: FRED resets HTTP/2 streams from cloud hosts (curl exit 92)
        r = subprocess.run(cmd, capture_output=True, text=not binary)
        out = r.stdout if not binary else r.stdout.decode("latin-1")
        body, _, code = out.rpartition("\n")
        if r.returncode != 0 or not code.isdigit() or int(code) >= 400:
            raise RuntimeError(f"curl exit {r.returncode}, HTTP {code or '?'}: {body[:120]!r}")
        return body
    if post is not None:
        r = requests.post(url, json=post, headers={**UA, "Content-Type": "application/json", **(headers or {})}, timeout=timeout)
    else:
        r = requests.get(url, headers={**UA, **(headers or {})}, timeout=timeout)
    r.raise_for_status()
    return r.content.decode("latin-1") if binary else r.text


def _retry_after(e: Exception) -> float | None:
    """Seconds to keep away from a host that answered 429 (its Retry-After, else COOL_S) or timed out through requests (TIMEOUT_COOL_S);
    None for any other failure. A curl timeout is left out: fred_csv's second route goes to the same host and must still be tried."""
    if isinstance(e, requests.exceptions.Timeout):
        return float(TIMEOUT_COOL_S)
    r = getattr(e, "response", None)
    if getattr(r, "status_code", None) != 429:
        return None
    try:
        s = float(r.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        s = COOL_S
    return min(max(s, 60.0), COOL_MAX_S)


def _read_snap(p: Path) -> str:
    """A snapshot exactly as written: newline="" keeps \r and \r\n, which text mode would fold into \n and so corrupt a binary
    download kept as latin-1 text (an xlsx came back 30% shorter and failed as BadZipFile; found by the AI session, 2 Dec 2026)."""
    with open(p, encoding="utf-8", newline="") as f:
        return f.read()


def _write_snap(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def fetch(url: str, ttl: float = DAY, *, curl: bool = False, headers: dict | None = None, timeout: int = 60, min_bytes: int = 50, binary: bool = False,
          post: dict | None = None, key: str | None = None, mirrors: tuple[str, ...] = (), reduce=None) -> str:
    """The text at `url`, cached in memory for `ttl` seconds and kept on disk; the disk copy is served (and STALE[key] set) when the
    download fails. Raises only when there is neither.

    key      a stable address for the cache, the snapshot and /api/health when the URL itself changes on every call (an end date of
             now): without it every call has a new snapshot file, so a failure never finds the last good copy.
    mirrors  other URLs for the same data (Yahoo's query2 host), tried in turn when the first fails.
    reduce   a function text -> text applied to each fresh download before it is cached and snapshotted, for large files of which a
             page needs a small part (Ember's yearly CSV): memory and disk hold only the reduced text, and min_bytes applies to it,
             so a download that reduces to (almost) nothing falls back to the snapshot. Not applied to binary bodies.
    A host that answers 429 is left alone until its Retry-After (else COOL_S) has passed: the snapshot is served meanwhile instead
    of asking again and lengthening the block."""
    base = key or url
    key = base if post is None else base + "#" + json.dumps(post, sort_keys=True)     # a POST is cached and snapshotted per body

    def go():
        snap = _snap(key)
        h = HEALTH.setdefault(base, {"module": _caller_module(), "ok": None, "fail": None, "error": None})
        err: Exception | None = None
        for u in (url, *mirrors):
            host = urlparse(u).netloc
            if COOLDOWN.get(host, 0) > time.time():
                err = err or RuntimeError(f"{host} {COOL_WHY.get(host, 'answered 429 Too Many Requests')}; not asked again until "
                                          + time.strftime("%H:%M UTC", time.gmtime(COOLDOWN[host])))
                continue
            try:
                text = _download(u, timeout, curl, headers, binary, post)
                if reduce is not None and not binary:
                    text = reduce(text)                   # min_bytes then applies to what is kept
                if len(text) < min_bytes:
                    raise ValueError(f"short response ({len(text)} bytes)" + (" after reduce" if reduce is not None and not binary else ""))
            except Exception as e:
                err = e
                wait = _retry_after(e)
                if wait:
                    COOLDOWN[host] = time.time() + wait
                    COOL_WHY[host] = "timed out" if isinstance(e, requests.exceptions.Timeout) else "answered 429 Too Many Requests"
                continue
            SNAP_DIR.mkdir(parents=True, exist_ok=True)
            _write_snap(snap, text)
            STALE.pop(key, None)
            STALE.pop(base, None)
            h.update(ok=time.time(), error=None)
            return text
        h.update(fail=time.time(), error=f"{type(err).__name__}: {str(err)[:160]}")
        if snap.exists():
            STALE[key] = snap.stat().st_mtime
            if key != base:
                STALE[base] = snap.stat().st_mtime
            return _read_snap(snap)
        raise err
    return _cached(f"topic:{key}", ttl, go)


def handled(key: str, how: str) -> None:
    """Say that the failure of the source at `key` (its /api/health address) is made up for on the page: another source answered, or
    the source is closed to servers and the card says so. It keeps its status in /api/health (failing or stale), with `handled`, but
    raises no alert while it is renewed (within two days)."""
    h = HEALTH.get(key)
    if h is not None:
        h.update(handled=time.time(), handled_how=how[:160])


def cached_only(url: str) -> str:
    """The text last fetched for `url` (memory, else the disk snapshot) without downloading; LookupError when it was never fetched.
    Used by pages that must answer at once while a background job does the slow, rate-limited downloads."""
    from ..cache import _cache
    hit = _cache.get(f"topic:{url}")
    if hit:
        return hit[1]
    snap = _snap(url)
    if snap.exists():
        if time.time() - snap.stat().st_mtime > 2 * DAY:
            STALE[url] = snap.stat().st_mtime
        return _read_snap(snap)
    raise LookupError("not fetched yet")


class StaleServed(RuntimeError):
    """fetch could not download and served its last snapshot instead (fetch itself does not raise when a snapshot exists)."""


PLAIN_UA = {"User-Agent": "dashboards/1.0 (+https://github.com/mcmarcocheung98-max/dashboards)"}   # FRED answers a plain client at once where the browser UA stalls


def fresh(url: str, *, key: str | None = None, **kw) -> str:
    """BACKGROUND only: fetch, but raise StaleServed when the download failed and fetch fell back to its snapshot, so the caller can try
    its next route (and mark the failure handled) instead of taking the old copy for a success. The memory copy is dropped first, so a
    retry really downloads. Moved here from luxury.py (roadmap r-shared-fresh, approved 5 Dec 2026)."""
    from ..cache import _cache
    k = key or url
    _cache.pop(f"topic:{k}", None)
    text = fetch(url, DAY, key=key, **kw)
    if k in STALE:
        raise StaleServed(f"download failed; served the snapshot of {time.strftime('%Y-%m-%d', time.gmtime(STALE[k]))} "
                          f"({(HEALTH.get(k) or {}).get('error') or 'no error kept'})")
    return text


def fred_csv(url: str, *, timeout: int = 30, min_bytes: int = 300, **kw) -> str:
    """BACKGROUND only: a FRED CSV through curl (HTTP/1.1), then, when curl fails or only the old snapshot came back, through requests with a
    plain user-agent. Raises (StaleServed or the download error) when neither route downloaded, even if a snapshot was served, so every
    FRED reader gets Luxury's fallback: from 18 Nov FRED answered the server again only on the second route."""
    try:
        return fresh(url, curl=True, timeout=timeout, min_bytes=min_bytes, **kw)
    except Exception as e:
        try:
            return fresh(url, curl=False, timeout=timeout, min_bytes=min_bytes, headers=PLAIN_UA, **kw)
        except Exception:
            raise e


def fetch_csv(url: str, ttl: float = DAY, **kw) -> pd.DataFrame:
    from io import StringIO
    read = {k: kw.pop(k) for k in list(kw) if k in ("sep", "skiprows", "header", "names", "usecols", "dtype", "engine")}
    return pd.read_csv(StringIO(fetch(url, ttl, **kw)), **read)


def fetch_json(url: str, ttl: float = DAY, **kw):
    return json.loads(fetch(url, ttl, **kw))


def stale_info(urls: list[str]) -> dict:
    """{url: 'YYYY-MM-DD'} for the sources served from a snapshot (empty when everything is fresh)."""
    return {u: pd.Timestamp(STALE[u], unit="s").strftime("%Y-%m-%d") for u in urls if u in STALE}


# ------------------------------------------------------------------ hand-entered series (data/<slug>/<name>.csv)
def manual_rows(slug: str, name: str) -> list[dict]:
    f = MANUAL_DIR / slug / f"{name}.csv"
    if not f.exists():
        return []
    with f.open(newline="", encoding="utf-8") as fh:
        rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(fh)]
    return [r for r in rows if r.get("date") and not r["date"].startswith("#")]


def manual(slug: str, name: str) -> pd.Series | dict[str, pd.Series]:
    """date,value[,source,note] -> Series (float, sorted); date,series,value,... -> {series: Series}."""
    rows = manual_rows(slug, name)
    if not rows:
        return pd.Series(dtype=float)

    def ser(rs):
        s = pd.Series({pd.Timestamp(r["date"]): pd.to_numeric(r["value"], errors="coerce") for r in rs if r.get("value") not in (None, "")}, dtype=float)
        return s.sort_index().dropna()
    if "series" in rows[0]:
        out: dict[str, list] = {}
        for r in rows:
            out.setdefault(r["series"], []).append(r)
        return {k: ser(v) for k, v in out.items()}
    return ser(rows)


def manual_sources(slug: str, name: str) -> list[dict]:
    """Distinct sources cited in a manual file, newest first: [{source, date}]."""
    seen, out = set(), []
    for r in sorted(manual_rows(slug, name), key=lambda r: r["date"], reverse=True):
        s = r.get("source", "")
        if s and s not in seen:
            seen.add(s)
            out.append({"source": s, "date": r["date"]})
    return out


# ------------------------------------------------------------------ payloads
def health(module_to_slug: dict[str, str], stale_days: float = 3, failing_days: float = 1) -> dict:
    """Every source downloaded since the server started, grouped by dashboard: fresh (last download worked), stale (serving a snapshot
    because downloads fail), failing (no snapshot to fall back on). `alert` marks those past the thresholds the daily check uses."""
    now = time.time()
    out: dict = {}
    for url, h in sorted(HEALTH.items()):
        slug = module_to_slug.get(h["module"], h["module"])
        if url in STALE:
            status, since = "stale", STALE[url]
        elif h["ok"] and (not h["fail"] or h["ok"] >= h["fail"]):
            status, since = "fresh", h["ok"]
        else:
            status, since = "failing", h["fail"]
        age = (now - since) / 86400 if since else None
        alert = (status == "stale" and age is not None and age > stale_days) or (status == "failing" and (h["ok"] is None or (now - h["ok"]) / 86400 > failing_days))
        how = h.get("handled_how") if status != "fresh" and h.get("handled") and now - h["handled"] < 2 * 86400 else None
        alert = alert and not how
        d = out.setdefault(slug, {"fresh": 0, "stale": 0, "failing": 0, "alerts": 0, "sources": []})
        d[status] += 1
        d["alerts"] += int(bool(alert))
        d["sources"].append({"host": urlparse(url).netloc, "url": url, "status": status, "since": time.strftime("%Y-%m-%d %H:%M", time.gmtime(since)) if since else None,
                             "days": round(age, 2) if age is not None else None, "error": h["error"], "alert": bool(alert),
                             **({"handled": how} if how else {})})
    return {"dashboards": out, "checked": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now)), "thresholds": {"stale_days": stale_days, "failing_days": failing_days}}


def payload(parts: dict, sources: list[str] = (), as_of=None) -> dict:
    """{key: fn()} with _part; adds as_of (latest date seen, or the one given) and stale ({url: since} for snapshot-served sources)."""
    out: dict = {}
    for k, fn in parts.items():
        _part(out, k, fn)
    out["as_of"] = as_of
    out["stale"] = stale_info(list(sources))
    out["updated"] = int(time.time())
    return out


def latest_date(*series: pd.Series | None) -> str | None:
    ds = [s.dropna().index.max() for s in series if s is not None and len(s.dropna())]
    return str(max(ds).date()) if ds else None


def yoy(s: pd.Series, periods: int = 12) -> pd.Series:
    return s / s.shift(periods) - 1


def monthly(s: pd.Series, how: str = "last") -> pd.Series:
    s = s.dropna()
    s.index = pd.to_datetime(s.index)
    return getattr(s.resample("MS"), how)().dropna()


def weekly(s: pd.Series, how: str = "mean") -> pd.Series:
    s = s.dropna()
    s.index = pd.to_datetime(s.index)
    return getattr(s.resample("W"), how)().dropna()


YAHOO = "https://query{n}.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}&interval=1d"
_YAHOO_TURN = threading.Lock()          # one Yahoo download at a time: the warmer, the background fill and visitors share Railway's IP


def yahoo_key(sym: str, start: str = "2020-01-01") -> str:
    """The stable address of one Yahoo series (no end date) for the snapshot and /api/health."""
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={int(pd.Timestamp(start).timestamp())}&interval=1d"


def yahoo_daily(sym: str, start: str = "2020-01-01", fetcher=None) -> pd.Series:
    """Daily closes from Yahoo's chart API (ported from the trading bot: explicit dates, the query2 host when query1 fails). Yahoo
    answers Railway with 429 often: then fetch serves the last good copy (stale) and leaves Yahoo alone for a while; a US ticker
    takes Nasdaq's quote API instead when it answers (fresher than the copy, and the only source when there is no copy), which marks
    the Yahoo failure handled. `fetcher` is the calling module's fetch_json, so tests can replace it there."""
    fetcher = fetcher or fetch_json

    def go():
        p1, p2 = int(pd.Timestamp(start).timestamp()), int(time.time())
        key = yahoo_key(sym, start)
        try:
            with _YAHOO_TURN:
                j = fetcher(YAHOO.format(n=1, sym=sym, p1=p1, p2=p2), DAY, min_bytes=200, key=key, mirrors=(YAHOO.format(n=2, sym=sym, p1=p1, p2=p2),))
            res = j["chart"]["result"][0]
            s = pd.Series(res["indicators"]["quote"][0]["close"], index=pd.to_datetime(res["timestamp"], unit="s").normalize(), dtype=float)
            copy = s[~s.index.duplicated(keep="last")].dropna()
            if key not in STALE or "." in sym or "-" in sym:
                return copy
            last = None                                      # Yahoo refused and served its last good copy: try Nasdaq for fresher closes
        except Exception as e:
            last, copy = e, None
        if "." not in sym and "-" not in sym:                # US tickers from Nasdaq's quote API instead
            try:
                s = nasdaq_daily(sym, start, fetcher)
                handled(key, "Yahoo refused; prices from Nasdaq's quote API")
                return s
            except Exception as e:
                if copy is not None:
                    return copy
                last = e
        raise last
    return _cached(f"yahoo:{sym}:{start}", 6 * 3600, go)


NASDAQ = "https://api.nasdaq.com/api/quote/{sym}/historical?assetclass=stocks&fromdate={a}&todate={b}&limit=9999"
NASDAQ_ANY = "https://api.nasdaq.com/api/quote/{sym}/historical?assetclass={cls}&fromdate={a}&todate={b}&limit=9999"


def nasdaq_daily(sym: str, start: str = "2020-01-01", fetcher=None, assetclass: str = "stocks") -> pd.Series:
    """Daily closes of a US-listed stock (assetclass "stocks") or ETF ("etf") from Nasdaq's public quote API (needs browser-like headers)."""
    if assetclass not in ("stocks", "etf", "index"):
        raise ValueError(f"unknown assetclass {assetclass!r}")
    fetcher = fetcher or fetch_json
    url = NASDAQ_ANY.format(sym=sym, cls=assetclass, a=pd.Timestamp(start).strftime("%Y-%m-%d"), b=pd.Timestamp.now().strftime("%Y-%m-%d"))
    j = fetcher(url, DAY, headers={"Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"})
    rows = (((j or {}).get("data") or {}).get("tradesTable") or {}).get("rows") or []
    rows = [r for r in rows if r.get("close")]
    # one vectorised date parse (a to_datetime per row cost seconds for 20 symbols of seven years); a repeated date keeps its last row
    s = pd.Series([float(str(r["close"]).replace("$", "").replace(",", "")) for r in rows],
                  index=pd.to_datetime([r["date"] for r in rows], format="%m/%d/%Y"), dtype=float)
    s = s[~s.index.duplicated(keep="last")]
    if len(s) < 20:
        raise ValueError(f"Nasdaq: {len(s)} rows for {sym}")
    return s.sort_index()


def json_safe(obj):
    """What the server does to every payload (json.dumps allow_nan=False) must not fail: a quick check used in tests."""
    return json.loads(json.dumps(obj, default=str, allow_nan=False))


__all__ = ["fetch", "fetch_csv", "fetch_json", "manual", "manual_rows", "manual_sources", "payload", "handled", "_pts", "_part", "_r", "_num",
           "_years_ago", "_last", "latest_date", "yoy", "monthly", "weekly", "stale_info", "STALE", "SNAP_DIR", "MANUAL_DIR", "HOUR", "DAY"]
