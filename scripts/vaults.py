#!/usr/bin/env python3
"""Monthly "global vault stock" table (gold and silver), in the style of pmbug's
"Global Silver Vault Stock" post: Market | this month | last month | difference.

Every row is built from a public file that was actually downloaded:
  * LBMA London vault holdings (monthly xlsx, already fetched by update.py)
  * COMEX Daily Metal Stocks (history already kept in data/history/comex/)
  * SHFE weekly warehouse stocks (history already kept in data/history/shfe/)
  * SGE weekly report PDF, section 指定仓库库存周报 (silver only)  -> data/history/sge/
  * ETF custodian bar lists (point-in-time) -> data/history/vault/snapshots.json
      - J.P. Morgan London "Bullion Weightlist" PDFs: SLV, SSLN (silver); GLD, IAU, SGLN (gold)
        page 1 gives fine ounces per vault (London / New York)
      - HSBC bar list for GLD's HSBC account (London) via api.spdrgoldshares.com

Rules:
  * Bar lists only show today's holdings, so we keep each day's reading
    (snapshots.json, keyed by the as-at date printed on the file) and never
    overwrite a date we already have.
  * A month's value is the last reading dated inside that month. If a fund has
    no reading inside the table's latest month (for example the first month this
    job ran), the first reading within 12 days after month-end is used and the
    cell is marked "≈" with its real date. Nothing is interpolated.
  * Once a month has been over for 7 days its values are written to
    data/history/vault/monthly.json and never rewritten.
  * Rows with no free automatable source (Sprott PSLV/PHYS, MCX, SGE gold) are
    shown as "—" with a footnote. They are never estimated.
"""
from __future__ import annotations

import calendar
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

TOZ_PER_TONNE = 32150.746568627
TOZ_PER_KG = 32.150746568627

JPM = "https://emea-markets.jpmorgan.com/metalicsWebAppJanus/publicUnauthenticated/"
BARLISTS = {
    # id: (url, metal, fund label)
    "slv": (JPM + "BONY_SLV.pdf", "silver", "iShares Silver Trust (SLV)"),
    "ssln": (JPM + "SSLNBARLIST.pdf", "silver", "iShares Physical Silver ETC (SSLN)"),
    "gld_jpm": (JPM + "SPDR_GOLD_TRUST_JPM_BARLIST.pdf", "gold", "SPDR Gold Shares (GLD) — JPMorgan"),
    "iau": (JPM + "BONY_IAU.pdf", "gold", "iShares Gold Trust (IAU)"),
    "sgln": (JPM + "SGLNBARLIST.pdf", "gold", "iShares Physical Gold ETC (SGLN)"),
}
GLD_HSBC = "https://api.spdrgoldshares.com/api/v1/barlist?underlying=gld"
SGE_LIST = "https://www.sge.com.cn/sjzx/hqzb"
SGE_BASE = "https://www.sge.com.cn"

# snapshot series -> (fund id, vault)
FUND_SERIES = {
    "slv_london": ("slv", "London"), "slv_ny": ("slv", "New York"),
    "ssln_london": ("ssln", "London"),
    "gld_jpm_london": ("gld_jpm", "London"), "gld_jpm_ny": ("gld_jpm", "New York"),
    "gld_hsbc_london": ("gld_hsbc", "London"),
    "iau_london": ("iau", "London"), "iau_ny": ("iau", "New York"),
    "sgln_london": ("sgln", "London"),
}
FUND_LABEL = {k: v[2] for k, v in BARLISTS.items()}
FUND_LABEL["gld_hsbc"] = "SPDR Gold Shares (GLD) — HSBC"
FUND_URL = {k: v[0] for k, v in BARLISTS.items()}
FUND_URL["gld_hsbc"] = GLD_HSBC

ETF_LONDON = {
    "silver": ["slv_london", "ssln_london"],
    "gold": ["gld_jpm_london", "gld_hsbc_london", "iau_london", "sgln_london"],
}
ETF_NY = {"silver": ["slv_ny"], "gold": ["gld_jpm_ny", "iau_ny"]}

MONTHS_EN = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS_EN.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})

APPROX_DAYS = 12
FREEZE_AFTER_DAYS = 7


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _parse_day(s: str) -> str | None:
    """'09-December-2026' or '10 December 2026' -> ISO date."""
    m = re.search(r"(\d{1,2})[-\s]+([A-Za-z]+)[-\s]+(\d{4})", s or "")
    if not m:
        return None
    mon = MONTHS_EN.get(m.group(2).lower())
    if not mon:
        return None
    return date(int(m.group(3)), mon, int(m.group(1))).isoformat()


def month_end(ym: str) -> date:
    y, m = int(ym[:4]), int(ym[5:7])
    return date(y, m, calendar.monthrange(y, m)[1])


def prev_month(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _pdf_first_page_text(content: bytes) -> str:
    from pypdf import PdfReader
    return PdfReader(io.BytesIO(content)).pages[0].extract_text() or ""


# ---------------------------------------------------------------------------
# parsers
# ---------------------------------------------------------------------------

def parse_jpm_weightlist(text: str):
    """Page 1 of a J.P. Morgan 'Bullion Weightlist'. Returns (as_at, {vault_city: fine_oz})."""
    as_at = None
    m = re.search(r"As at\s*:\s*([0-9]{1,2}-[A-Za-z]+-[0-9]{4})", text)
    if m:
        as_at = _parse_day(m.group(1))
    out = {}
    for line in text.splitlines():
        lm = re.match(r"^(JPM .+?)\s+(London, United Kingdom|New York, USA|[A-Za-z .]+, [A-Za-z .]+)\s+(\d+)\s+([\d,]+\.\d+)(?:\s+([\d,]+\.\d+))?\s+\d+\s*$", line.strip())
        if not lm:
            continue
        loc = lm.group(2)
        fine = _num(lm.group(5) or lm.group(4))  # with gross+fine columns, fine is the last
        city = "London" if loc.startswith("London") else ("New York" if loc.startswith("New York") else loc)
        out[city] = out.get(city, 0.0) + fine
    return as_at, out


def parse_hsbc_holdings(text: str):
    """HSBC 'Client Gold Stock Holdings' page 1: date, bar count, gross, fine."""
    as_at = _parse_day(text)
    nums = re.findall(r"\b\d{1,3}(?:,\d{3})+\.\d+\b|\b\d+\.\d{3}\b", text.split("BAR NUMBER")[0])
    if len(nums) < 2:
        return as_at, None
    return as_at, _num(nums[1])  # gross, then fine


def parse_sge_weekly(text: str):
    """SGE 行情周报: returns (week_end_iso, this_week_kg, prev_week_kg) for silver."""
    ym = re.search(r"(\d{4})年第\d+期", text)
    rng = re.search(r"(\d{1,2})月(\d{1,2})日\s*-\s*(\d{1,2})月(\d{1,2})日", text)
    # text order differs between extractors: anchor on the table header row
    inv = re.search(r"上周库存\s*本周增减\s*本周库存\s*白银\s+([\d,]+\.\d+)\s+(-?[\d,]+\.\d+)\s+([\d,]+\.\d+)", text, re.S)
    if not inv or "指定仓库库存" not in text:
        return None
    a, b, c = (_num(inv.group(i)) for i in (1, 2, 3))
    if abs(a + b - c) > 1:  # last week + change must equal this week
        return None
    if not (ym and rng):
        return None
    year = int(ym.group(1))
    m1, m2, d2 = int(rng.group(1)), int(rng.group(3)), int(rng.group(4))
    end_year = year + 1 if m2 < m1 else year
    end = date(end_year, m2, d2)
    return end.isoformat(), _num(inv.group(3)), _num(inv.group(1))


# ---------------------------------------------------------------------------
# history files
# ---------------------------------------------------------------------------

def _load(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def _add_point(store: dict, series: str, day: str, value: float) -> bool:
    s = store.setdefault(series, {})
    if day in s:  # never overwrite a reading we already have
        return False
    s[day] = round(float(value), 3)
    return True


# ---------------------------------------------------------------------------
# fetch
# ---------------------------------------------------------------------------

def fetch_barlists(get, hist_dir: Path, record, log):
    """get(url, timeout) -> requests.Response. Adds today's readings to snapshots.json."""
    path = hist_dir / "snapshots.json"
    store = _load(path, {})
    for fid, (url, metal, label) in BARLISTS.items():
        name = f"barlist_{fid}"
        try:
            r = get(url, timeout=180)
            if r.status_code != 200 or r.content[:4] != b"%PDF":
                raise RuntimeError(f"HTTP {r.status_code}, {len(r.content)} bytes")
            as_at, vaults = parse_jpm_weightlist(_pdf_first_page_text(r.content))
            if not as_at or not vaults:
                raise RuntimeError("could not read the vault summary on page 1")
            added = 0
            for city, oz in vaults.items():
                key = f"{fid}_{'london' if city == 'London' else 'ny' if city == 'New York' else re.sub(r'[^a-z]+', '_', city.lower())}"
                added += _add_point(store, key, as_at, oz)
            record(name, "ok", as_of=as_at, url=url, note=f"{added} new reading(s)" if added else "reading already stored")
            log(f"  bar list {fid}: {as_at} {', '.join(f'{c} {v:,.0f} oz' for c, v in vaults.items())}")
        except Exception as e:
            record(name, "fail", url=url, note=str(e))
            log(f"  bar list {fid} failed: {e}")
    try:
        r = get(GLD_HSBC, timeout=120)
        if r.status_code != 200 or r.content[:4] != b"%PDF":
            raise RuntimeError(f"HTTP {r.status_code}, {len(r.content)} bytes")
        as_at, fine = parse_hsbc_holdings(_pdf_first_page_text(r.content))
        if not as_at or not fine:
            raise RuntimeError("could not read HSBC holdings header")
        added = _add_point(store, "gld_hsbc_london", as_at, fine)
        record("barlist_gld_hsbc", "ok", as_of=as_at, url=GLD_HSBC, note="new reading" if added else "reading already stored")
        log(f"  bar list gld_hsbc: {as_at} {fine:,.0f} oz")
    except Exception as e:
        record("barlist_gld_hsbc", "fail", url=GLD_HSBC, note=str(e))
        log(f"  bar list gld_hsbc failed: {e}")
    _save(path, store)
    return store


def fetch_sge(get, hist_dir: Path, record, log, max_pages=8):
    """SGE weekly report (行情周报) -> silver warehouse stock, kg, keyed by week-end date."""
    path = hist_dir / "sge_silver_weekly.json"
    store = _load(path, {})
    weeks = store.setdefault("silver_kg", {})
    seen = set(store.setdefault("report_ids", []))
    got = 0
    last_err = None
    ids, err = None, None
    for _ in range(3):  # the SGE host is slow and sometimes times out
        try:
            r = get(SGE_LIST, timeout=60)
            r.raise_for_status()
            ids = re.findall(r'href="/sjzx/hqzb/(\d+)"', r.text)
            break
        except Exception as e:
            err = e
    if ids is None:
        record("sge_weekly", "kept" if weeks else "fail", url=SGE_LIST,
               as_of=max(weeks) if weeks else None, note=f"list page not reachable, history kept: {err}")
        log(f"  SGE weekly list failed: {err}")
        return store
    for rid in ids[:max_pages]:
        if rid in seen:
            continue
        try:
            page = None
            for _ in range(3):
                try:
                    pr = get(f"{SGE_BASE}/sjzx/hqzb/{rid}", timeout=60)
                    if pr.status_code == 200:
                        page = pr.text
                        break
                except Exception as e:  # flaky host: retry
                    last_err = e
            if not page:
                raise RuntimeError("detail page not reachable")
            m = re.search(r'(https://www\.sge\.com\.cn)?(/upload/file/\d{6}/\d{2}/[0-9a-f]+\.pdf)', page)
            if not m:
                raise RuntimeError("no PDF link on detail page")
            pdf = None
            for _ in range(3):
                try:
                    rr = get(SGE_BASE + m.group(2), timeout=90)
                    if rr.status_code == 200 and rr.content[:4] == b"%PDF":
                        pdf = rr.content
                        break
                except Exception as e:
                    last_err = e
            if not pdf:
                raise RuntimeError("PDF not downloaded")
            from pypdf import PdfReader
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages)
            parsed = parse_sge_weekly(text)
            if not parsed:
                raise RuntimeError("inventory table not found in PDF")
            end, this_kg, prev_kg = parsed
            if end not in weeks:
                weeks[end] = this_kg
                got += 1
            # the report also prints the previous week's closing stock
            prev_end = (date.fromisoformat(end) - timedelta(days=7)).isoformat()
            if prev_end not in weeks:
                weeks[prev_end] = prev_kg
                got += 1
            seen.add(rid)
        except Exception as e:
            last_err = e
            log(f"  SGE weekly {rid} failed: {e}")
    store["report_ids"] = sorted(seen)
    _save(path, store)
    latest = max(weeks) if weeks else None
    if latest:
        record("sge_weekly", "ok", as_of=latest, url=SGE_LIST,
               note=(f"{got} new week value(s)" if got else "no new weeks") + (f"; last error: {last_err}" if last_err else ""))
    else:
        record("sge_weekly", "fail", url=SGE_LIST, note=str(last_err))
    return store


# ---------------------------------------------------------------------------
# monthly table
# ---------------------------------------------------------------------------

def _month_from_points(points: dict, ym: str, allow_after: bool):
    """points: {iso_date: value}. Last reading inside the month; optionally the
    first reading within APPROX_DAYS after month-end (flagged approx)."""
    inside = sorted(d for d in points if d[:7] == ym)
    if inside:
        d = inside[-1]
        return {"v": points[d], "date": d, "approx": False}
    if allow_after:
        me = month_end(ym)
        after = sorted(d for d in points if me < date.fromisoformat(d) <= me + timedelta(days=APPROX_DAYS))
        if after:
            d = after[0]
            return {"v": points[d], "date": d, "approx": True}
    return None


def _base_series(data: dict, snaps: dict, sge: dict):
    """All raw inputs as {series: {iso_date: toz}}."""
    inv = data.get("inventories") or {}
    out = {}
    lb = (inv.get("lbma") or {}).get("series") or []
    out["lbma_gold"] = {month_end(r[0]).isoformat(): r[1] for r in lb if r[1] is not None}
    out["lbma_silver"] = {month_end(r[0]).isoformat(): r[2] for r in lb if r[2] is not None}
    for metal in ("gold", "silver"):
        s = (inv.get(f"comex_{metal}") or {}).get("series") or []
        pts = {}
        for r in s:
            d = r[1] or r[0]  # activity date: the day the stocks describe
            if r[5] is not None:
                pts[d] = r[5]
        out[f"comex_{metal}"] = pts
    sh = (inv.get("shfe") or {}).get("series") or []
    out["shfe_gold"] = {r[0]: r[1] * TOZ_PER_KG for r in sh if r[1] is not None}
    out["shfe_silver"] = {r[0]: r[2] * TOZ_PER_KG for r in sh if r[2] is not None}
    out["sge_silver"] = {d: v * TOZ_PER_KG for d, v in ((sge or {}).get("silver_kg") or {}).items()}
    for k, v in (snaps or {}).items():
        out[k] = v
    return out


ROWS = {
    "silver": [
        {"id": "lbma", "src": ["lbma_silver"]},
        {"id": "etf_london", "src": ETF_LONDON["silver"], "op": "sum", "etf": True},
        {"id": "lbma_ff", "calc": ("lbma", "-", "etf_london"), "bold": True},
        {"id": "comex", "src": ["comex_silver"]},
        {"id": "etf_ny", "src": ETF_NY["silver"], "op": "sum", "etf": True},
        {"id": "comex_ff", "calc": ("comex", "-", "etf_ny"), "bold": True},
        {"id": "shfe", "src": ["shfe_silver"]},
        {"id": "sge", "src": ["sge_silver"]},
        {"id": "china", "calc": ("shfe", "+", "sge")},
        {"id": "pslv", "gap": True},
        {"id": "mcx", "gap": True},
    ],
    "gold": [
        {"id": "lbma", "src": ["lbma_gold"]},
        {"id": "etf_london", "src": ETF_LONDON["gold"], "op": "sum", "etf": True},
        {"id": "lbma_ff", "calc": ("lbma", "-", "etf_london"), "bold": True},
        {"id": "comex", "src": ["comex_gold"]},
        {"id": "etf_ny", "src": ETF_NY["gold"], "op": "sum", "etf": True},
        {"id": "comex_ff", "calc": ("comex", "-", "etf_ny"), "bold": True},
        {"id": "shfe", "src": ["shfe_gold"]},
        {"id": "sge", "gap": True},
        {"id": "phys", "gap": True},
    ],
}


def build_payload(data: dict, hist_dir: Path, sge_dir: Path, today: date, log=print):
    snaps = _load(hist_dir / "snapshots.json", {})
    sge = _load(sge_dir / "sge_silver_weekly.json", {})
    frozen_path = hist_dir / "monthly.json"
    frozen = _load(frozen_path, {})
    series = _base_series(data, snaps, sge)

    lbma_months = sorted(r[0] for r in ((data.get("inventories") or {}).get("lbma") or {}).get("series") or [])
    if not lbma_months:
        return None
    cur = lbma_months[-1]          # table anchors on the latest LBMA month
    prv = prev_month(cur)

    def cell(key: str, ym: str):
        f = (frozen.get(key) or {}).get(ym)
        if f:
            return f
        c = _month_from_points(series.get(key) or {}, ym, allow_after=(ym == cur))
        # freeze months that have been over for a week; never rewrite
        if c and today > month_end(ym) + timedelta(days=FREEZE_AFTER_DAYS):
            frozen.setdefault(key, {})[ym] = c
        return c

    out = {"months": {"this": cur, "last": prv}, "unit": "tonnes"}
    for metal, rows in ROWS.items():
        vals = {}
        res = []
        for row in rows:
            rid = row["id"]
            entry = {"id": rid, "bold": bool(row.get("bold")), "gap": bool(row.get("gap"))}
            for col, ym in (("this", cur), ("last", prv)):
                v = None
                if row.get("gap"):
                    v = None
                elif "calc" in row:
                    a, op, b = row["calc"]
                    va, vb = vals.get((a, col)), vals.get((b, col))
                    if va and vb:
                        x = va["t"] - vb["t"] if op == "-" else va["t"] + vb["t"]
                        v = {"t": round(x, 3), "dates": sorted(set(va["dates"] + vb["dates"])),
                             "approx": va["approx"] or vb["approx"]}
                else:
                    parts = [cell(k, ym) for k in row["src"]]
                    if parts and all(parts):
                        v = {"t": round(sum(p["v"] for p in parts) / TOZ_PER_TONNE, 3),
                             "dates": sorted({p["date"] for p in parts}),
                             "approx": any(p["approx"] for p in parts)}
                vals[(rid, col)] = v
                entry[col] = v
            th, la = entry.get("this"), entry.get("last")
            entry["diff"] = round(th["t"] - la["t"], 3) if th and la else None
            if row.get("etf"):
                entry["funds"] = row["src"]
            res.append(entry)
        out[metal] = res

    # latest reading of each fund, for the "which ETFs are counted" list
    funds = []
    for key, (fid, vault) in FUND_SERIES.items():
        pts = snaps.get(key) or {}
        if not pts:
            continue
        d = max(pts)
        metal = "silver" if key in ETF_LONDON["silver"] + ETF_NY["silver"] else "gold"
        funds.append({"series": key, "fund": FUND_LABEL.get(fid, fid), "vault": vault, "metal": metal,
                      "date": d, "toz": pts[d], "tonnes": round(pts[d] / TOZ_PER_TONNE, 3),
                      "url": FUND_URL.get(fid)})
    out["funds"] = funds
    _save(frozen_path, frozen)
    return out
