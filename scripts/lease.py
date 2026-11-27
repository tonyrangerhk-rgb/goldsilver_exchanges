#!/usr/bin/env python3
"""Implied gold / silver lease rate, calculated from COMEX calendar spreads.

NOT the Bloomberg ".SILVER G Index" and not an official LBMA rate: there is no
free, programmatically fetchable quoted lease-rate index (LBMA GOFO/SIFO were
discontinued, Bloomberg/Refinitiv/Monetary Metals rates are not downloadable).

Method (cost of carry between two futures delivery months A < B):
    carry   = (F_B / F_A) ** (365 / days(A->B)) - 1       # annualised
    lease   = EFFR - carry                                # percentage points
i.e. the dollar interest rate minus the forward premium that the futures
curve pays for holding metal; a lower premium (flatter or backwardated curve)
means a higher implied lease rate. Rates are in % per year.

The pair used on each date is the nearest two listed contracts in the liquid
cycle whose first-notice date is still in the future (silver H,K,N,U,Z; gold
G,J,M,Q,V,Z). Yahoo only serves contracts that are still listed, so past days
are kept in data/history/lease/lease_points.json and never rewritten (only the
latest few days may be revised). Points are only produced when the front
contract is <= MAX_HORIZON_DAYS from expiry so that the number describes a near
window, not a far-forward one.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CYCLES = {
    "silver": {"root": "SI", "months": {3: "H", 5: "K", 7: "N", 9: "U", 12: "Z"}},
    "gold": {"root": "GC", "months": {2: "G", 4: "J", 6: "M", 8: "Q", 10: "V", 12: "Z"}},
}
MAX_HORIZON_DAYS = 200
REVISE_LAST_N_DATES = 3


def _last_bday_of(y: int, m: int) -> date:
    d = date(y + (m == 12), (m % 12) + 1, 1) - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def last_trade_date(y: int, m: int) -> date:
    """COMEX gold/silver futures: third last business day of the delivery month (weekends only)."""
    d = date(y + (m == 12), (m % 12) + 1, 1) - timedelta(days=1)
    n = 0
    while True:
        if d.weekday() < 5:
            n += 1
            if n == 3:
                return d
        d -= timedelta(days=1)


def first_notice(y: int, m: int) -> date:
    """Roughly the last business day of the month before the delivery month."""
    py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
    return _last_bday_of(py, pm)


def contracts(metal: str, today: date):
    cyc = CYCLES[metal]
    out = []
    for y in range(today.year - 1, today.year + 3):
        for m, code in sorted(cyc["months"].items()):
            out.append({
                "ticker": f"{cyc['root']}{code}{str(y)[2:]}.CMX",
                "y": y, "m": m,
                "expiry": last_trade_date(y, m),
                "fnd": first_notice(y, m),
            })
    return sorted(out, key=lambda c: c["expiry"])


def fetch_contract(session, ticker: str, timeout=30):
    """Return {date: close} or None if Yahoo has no such (listed) contract."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=5y"
    r = session.get(url, timeout=timeout, headers={"Accept": "application/json"})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    res = (r.json().get("chart") or {}).get("result")
    if not res:
        return None
    res = res[0]
    ts = res.get("timestamp") or []
    cl = (res.get("indicators") or {}).get("quote", [{}])[0].get("close") or []
    out = {}
    for t, c in zip(ts, cl):
        if c is None:
            continue
        out[datetime.fromtimestamp(t, timezone.utc).date().isoformat()] = round(float(c), 4)
    return out or None


def fetch_all(session, cache_dir: Path, today: date, log=print):
    """Download every listed contract; returns {metal: [ticker,...]} that succeeded.
    Network errors on one ticker never abort the rest; stale cache files are kept."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    ok = {"gold": [], "silver": []}
    errors = []
    for metal in CYCLES:
        for c in contracts(metal, today):
            path = cache_dir / f"{c['ticker']}.json"
            try:
                closes = fetch_contract(session, c["ticker"])
                if closes:
                    path.write_text(json.dumps(closes), encoding="utf-8")
                    ok[metal].append(c["ticker"])
                elif path.exists():
                    ok[metal].append(c["ticker"])  # delisted now but cached earlier
            except Exception as e:  # keep going
                errors.append(f"{c['ticker']}: {e}")
                if path.exists():
                    ok[metal].append(c["ticker"])
    return ok, errors


def _eff_on(effr_sorted, d: str):
    """Last EFFR (%) on or before d."""
    best = None
    for dd, v in effr_sorted:
        if dd <= d:
            best = v
        else:
            break
    return best


def compute(cache_dir: Path, effr: list, today: date):
    """Return {metal: {date: [lease_pct, "A/B"]}} from cached closes (fresh calc)."""
    effr_sorted = sorted((d, float(v)) for d, v in effr)
    result = {}
    for metal in CYCLES:
        cons = contracts(metal, today)
        closes = {}
        for c in cons:
            p = cache_dir / f"{c['ticker']}.json"
            if p.exists():
                try:
                    closes[c["ticker"]] = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
        avail = [c for c in cons if c["ticker"] in closes]
        pts = {}
        all_dates = sorted({d for t in closes.values() for d in t})
        for d in all_dates:
            dd = date.fromisoformat(d)
            front_i = next((i for i, c in enumerate(avail) if c["fnd"] > dd and c["expiry"] > dd), None)
            if front_i is None or front_i + 1 >= len(avail):
                continue
            a, b = avail[front_i], avail[front_i + 1]
            # b must be the very next contract of the cycle (expired months are often missing)
            ci = cons.index(a)
            if ci + 1 >= len(cons) or cons[ci + 1]["ticker"] != b["ticker"]:
                continue
            if (a["expiry"] - dd).days > MAX_HORIZON_DAYS:
                continue
            fa, fb = closes[a["ticker"]].get(d), closes[b["ticker"]].get(d)
            r = _eff_on(effr_sorted, d)
            gap = (b["expiry"] - a["expiry"]).days
            if not fa or not fb or r is None or gap <= 0:
                continue
            carry = (fb / fa) ** (365.0 / gap) - 1.0
            pts[d] = [round(r - carry * 100.0, 3), f"{a['ticker'][:-4]}/{b['ticker'][:-4]}"]
        result[metal] = pts
    return result


def merge_history(hist_path: Path, fresh: dict):
    """Never rewrite old days; add new ones; revise only the latest few dates."""
    hist = {"silver": {}, "gold": {}}
    if hist_path.exists():
        try:
            hist.update(json.loads(hist_path.read_text(encoding="utf-8")))
        except Exception:
            pass
    for metal, pts in fresh.items():
        h = hist.setdefault(metal, {})
        revisable = set(sorted(h)[-REVISE_LAST_N_DATES:])
        for d, v in pts.items():
            if d not in h or d in revisable:
                h[d] = v
    return hist


def save_history(hist_path: Path, hist: dict):
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(hist, ensure_ascii=False, sort_keys=True, indent=0, separators=(",", ":")) + "\n"
    if not hist_path.exists() or hist_path.read_text(encoding="utf-8") != text:
        hist_path.write_text(text, encoding="utf-8")


def to_payload(hist: dict):
    out = {"method": "calendar_spread", "series": {}, "pairs": {}}
    for metal in ("silver", "gold"):
        h = hist.get(metal) or {}
        ds = sorted(h)
        out["series"][metal] = [[d, h[d][0]] for d in ds]
        out["pairs"][metal] = h[ds[-1]][1] if ds else None
    return out
