#!/usr/bin/env python3
"""Compile official gold/silver exchange data into data.json for the dashboard."""
from __future__ import annotations

import csv
import json
import math
import re
import shutil
import zipfile
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from collections import OrderedDict, defaultdict

import openpyxl
import xlrd
from bs4 import BeautifulSoup

SRC = Path("/tmp/gsx-fetch")  # overridden by update.py
OUT = Path("/tmp/gsx-dataset-out")  # unused when imported
RAW = OUT / "raw"
CSV = OUT / "csv"
HKT = timezone(timedelta(hours=8))

TOZ_PER_KG = 1000 / 31.1034768  # 32.150746568...
TOZ_PER_TONNE = 1_000_000 / 31.1034768  # 32,150.746568...
G_PER_TOZ = 31.1034768

SOURCES = []  # filled as we go


def now_hkt():
    return datetime.now(HKT)


def iso(d):
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    return str(d)


def fnum(x):
    if x is None or x == "" or x == ".":
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= -9998:  # Fed holiday sentinel
        return None
    return v


def add_source(**kw):
    SOURCES.append(kw)


def copy_raw(src: Path, dest_name: str | None = None):
    if src.exists() and src.is_file() and src.stat().st_size > 1000:
        dest = RAW / (dest_name or src.name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(src, dest)
        return dest
    return None


def write_csv(name, rows, header):
    path = CSV / name
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)
    return path


def ms_to_date(t):
    if t is None:
        return None
    t = float(t)
    if t > 1e12:
        t = t / 1000.0
    # filter pathological timestamps
    if t < 0 or t > 2e10:
        return None
    try:
        return datetime.fromtimestamp(t, timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


def parse_us_date(s):
    s = str(s).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    return None


# ---------------------------------------------------------------------------
# Prices
# ---------------------------------------------------------------------------

def load_wgc_main(path: Path, period_label: str):
    d = json.loads(path.read_text())
    cd = d["chartData"]
    out = {}
    meta = {
        "period": cd.get("period") or period_label,
        "startDate": cd.get("startDate"),
        "endDate": cd.get("endDate"),
        "asOfDate": cd.get("asOfDate"),
        "file": str(path),
    }
    for k, v in cd.items():
        if not (isinstance(v, list) and v and isinstance(v[0], list)):
            continue
        series = []
        for item in v:
            if len(item) < 2:
                continue
            dt = ms_to_date(item[0])
            val = fnum(item[1])
            if dt and val is not None:
                series.append({"date": dt.isoformat(), "value": val})
        # sort unique by date, last wins
        by = OrderedDict()
        for p in series:
            by[p["date"]] = p["value"]
        out[k] = [{"date": k_, "value": v_} for k_, v_ in by.items()]
    return out, meta


def load_yahoo_chart(path: Path):
    d = json.loads(path.read_text())
    r = d["chart"]["result"][0]
    meta = r["meta"]
    ts = r["timestamp"]
    q = r["indicators"]["quote"][0]
    closes = q.get("close") or []
    vols = q.get("volume") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    opens = q.get("open") or []
    points = []
    for i, t in enumerate(ts):
        dt = datetime.fromtimestamp(t, timezone.utc).date().isoformat()
        rec = {
            "date": dt,
            "close": fnum(closes[i] if i < len(closes) else None),
            "volume": fnum(vols[i] if i < len(vols) else None),
            "high": fnum(highs[i] if i < len(highs) else None),
            "low": fnum(lows[i] if i < len(lows) else None),
            "open": fnum(opens[i] if i < len(opens) else None),
        }
        if rec["close"] is not None:
            points.append(rec)
    info = {
        "symbol": meta.get("symbol"),
        "exchange": meta.get("exchangeName"),
        "instrumentType": meta.get("instrumentType"),
        "shortName": meta.get("shortName"),
        "currency": meta.get("currency"),
        "regularMarketPrice": fnum(meta.get("regularMarketPrice")),
        "regularMarketTimeUtc": (
            datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc).isoformat()
            if meta.get("regularMarketTime")
            else None
        ),
        "regularMarketTimeHkt": (
            datetime.fromtimestamp(meta["regularMarketTime"], HKT).strftime("%Y-%m-%d %H:%M HKT")
            if meta.get("regularMarketTime")
            else None
        ),
    }
    return points, info


# ---------------------------------------------------------------------------
# Macro
# ---------------------------------------------------------------------------

def load_treasury_nominal():
    rows = []
    for y in range(2020, datetime.now().year + 2):
        p = SRC / "macro" / f"ust_nominal_{y}.csv"
        if not p.exists():
            continue
        with p.open() as f:
            r = csv.DictReader(f)
            for rec in r:
                dt = parse_us_date(rec.get("Date") or rec.get("date") or "")
                if not dt:
                    continue
                v = fnum(rec.get("10 Yr") or rec.get("10Yr"))
                rows.append((dt.isoformat(), v))
    rows.sort()
    # unique
    by = OrderedDict(rows)
    add_source(
        name="US Treasury 10-year CMT (source of FRED DGS10)",
        url="https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve",
        accessed="2026-11-24",
        series="Daily Treasury par yield curve, 10 Yr column, 2020–2026",
        notes="FRED fredgraph.csv timed out from this environment; official Treasury CSV used instead. This is the underlying series for FRED DGS10.",
    )
    return [{"date": k, "value": v} for k, v in by.items() if v is not None]


def load_treasury_real():
    rows = []
    for y in range(2020, datetime.now().year + 2):
        p = SRC / "macro" / f"ust_real_{y}.csv"
        if not p.exists():
            continue
        with p.open() as f:
            r = csv.DictReader(f)
            for rec in r:
                dt = parse_us_date(rec.get("Date") or rec.get("date") or "")
                if not dt:
                    continue
                v = fnum(rec.get("10 YR") or rec.get("10YR") or rec.get("10 Yr"))
                rows.append((dt.isoformat(), v))
    rows.sort()
    by = OrderedDict(rows)
    add_source(
        name="US Treasury 10-year real yield / TIPS (source of FRED DFII10)",
        url="https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve",
        accessed="2026-11-24",
        series="Daily Treasury real yield curve, 10 YR column, 2020–2026",
        notes="Official Treasury CSV used because FRED downloads were unreachable. This is the underlying series for FRED DFII10. The 10-year real yield is typically the most closely watched macro driver for gold.",
    )
    return [{"date": k, "value": v} for k, v in by.items() if v is not None]


def load_effr():
    p = SRC / "macro" / "nyfed_effr.json"
    d = json.loads(p.read_text())
    pts = []
    for rec in d.get("refRates", []):
        if rec.get("type") != "EFFR":
            continue
        dt = rec.get("effectiveDate")
        v = fnum(rec.get("percentRate"))
        if dt and v is not None:
            pts.append({"date": dt[:10], "value": v})
    pts.sort(key=lambda x: x["date"])
    add_source(
        name="NY Fed Effective Federal Funds Rate (EFFR)",
        url="https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate=2018-01-01&endDate=2026-11-24",
        accessed="2026-11-24",
        series="EFFR percentRate, daily",
        notes="Used instead of FRED DFF (Board effective federal funds rate). EFFR is the official New York Fed volume-weighted median; it tracks DFF very closely but is not the same series identifier.",
    )
    return pts


def load_wti():
    p = SRC / "macro" / "eia_rwtc.xls"
    wb = xlrd.open_workbook(p)
    # find the data sheet
    pts = []
    for name in wb.sheet_names():
        sh = wb.sheet_by_name(name)
        # look for date/value columns
        # typical layout: row headers then dates in col 0, values in col 1
        for r in range(sh.nrows):
            c0 = sh.cell_value(r, 0)
            c1 = sh.cell_value(r, 1) if sh.ncols > 1 else None
            dt = None
            if isinstance(c0, float) and c0 > 20000:  # excel serial
                try:
                    dt = xlrd.xldate_as_datetime(c0, wb.datemode).date()
                except Exception:
                    dt = None
            elif isinstance(c0, str):
                dt = parse_us_date(c0)
            v = fnum(c1)
            if dt and v is not None and v > 0:
                if dt.year >= 2018:
                    pts.append({"date": dt.isoformat(), "value": v})
    # unique
    by = OrderedDict((p["date"], p["value"]) for p in pts)
    pts = [{"date": k, "value": v} for k, v in by.items()]
    add_source(
        name="EIA Cushing WTI spot (source of FRED DCOILWTICO)",
        url="https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls",
        accessed="2026-11-24",
        series="Cushing, OK WTI Spot Price FOB, dollars per barrel, daily",
        notes="Official EIA Excel file. This is the source series for FRED DCOILWTICO.",
    )
    return pts


def load_broad_dollar():
    p = SRC / "macro" / "broad_dollar_daily.csv"
    if not p.exists():
        # parse on the fly
        vals = []
        xml = SRC / "macro" / "h10xml" / "H10_data.xml"
        in_series = False
        with xml.open() as f:
            for line in f:
                if 'SERIES_NAME="JRXWTFB_N.B"' in line and 'FREQ="9"' in line:
                    in_series = True
                    continue
                if in_series:
                    if "<kf:Series" in line:
                        break
                    m = re.search(r'OBS_VALUE="([^"]+)" TIME_PERIOD="([^"]+)"', line)
                    if m:
                        v = fnum(m.group(1))
                        if v is not None and m.group(2) >= "2018-01-01":
                            vals.append({"date": m.group(2), "value": v})
        pts = vals
    else:
        pts = []
        with p.open() as f:
            r = csv.DictReader(f)
            for rec in r:
                v = fnum(rec["broad_dollar_index"])
                if v is not None:
                    pts.append({"date": rec["date"], "value": v})
    add_source(
        name="Fed H.10 Nominal Broad Dollar Index (goods and services)",
        url="https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip",
        accessed="2026-11-24",
        series="JRXWTFB_N.B, daily, Index Jan 2006=100 (FRED DTWEXBGS equivalent)",
        notes="This is the Federal Reserve Board Nominal Broad Dollar Index (goods and services), not the ICE U.S. Dollar Index (DXY). The XML unit tag still says 1997 in places, but the series begins at 101.4 on 2006-01-02 and the 2026-11-13 value of 122.6503 matches FRED DTWEXBGS (Index Jan 2006=100). Holiday sentinels of -9999 were dropped.",
    )
    return pts


def load_cny():
    xml = SRC / "macro" / "h10xml" / "H10_data.xml"
    pts = []
    in_series = False
    with xml.open() as f:
        for line in f:
            if 'SERIES_NAME="RXI_N.B.CH"' in line and 'FREQ="9"' in line:
                in_series = True
                continue
            if in_series:
                if "<kf:Series" in line:
                    break
                m = re.search(r'OBS_VALUE="([^"]+)" TIME_PERIOD="([^"]+)"', line)
                if m:
                    v = fnum(m.group(1))
                    if v is not None and m.group(2) >= "2018-01-01":
                        pts.append({"date": m.group(2), "value": v})
    add_source(
        name="Fed H.10 China / Yuan Renminbi (CNY per USD)",
        url="https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip",
        accessed="2026-11-24",
        series="RXI_N.B.CH, daily, currency units per US dollar",
        notes="Used only to express the SGE gold benchmark (CNY/gram) in USD per troy ounce. Rate is CNY per USD.",
    )
    return pts


def load_cpi():
    p = SRC / "macro" / "cpi_cusr.json"
    d = json.loads(p.read_text())
    data = d["Results"]["series"][0]["data"]
    pts = []
    for rec in data:
        year = int(rec["year"])
        month = int(rec["period"][1:])
        v = fnum(rec["value"])
        if v is not None:
            pts.append({"date": f"{year:04d}-{month:02d}", "value": v})
    pts.sort(key=lambda x: x["date"])
    # YoY
    by = {p["date"]: p["value"] for p in pts}
    yoy = []
    for p in pts:
        y, m = p["date"].split("-")
        prev = f"{int(y)-1}-{m}"
        if prev in by and by[prev]:
            yoy.append({"date": p["date"], "value": (p["value"] / by[prev] - 1) * 100})
    add_source(
        name="BLS CPI-U seasonally adjusted (CUSR0000SA0, FRED CPIAUCSL equivalent)",
        url="https://api.bls.gov/publicAPI/v2/timeseries/data/CUSR0000SA0?startyear=2018&endyear=2026",
        accessed="2026-11-24",
        series="Monthly SA CPI-U index, Jan 2018–Oct 2026",
        notes="Official BLS Public API. CUSR0000SA0 is the same concept as FRED CPIAUCSL. Year-over-year change is computed from this official index, not downloaded as a separate series.",
    )
    return pts, yoy


# ---------------------------------------------------------------------------
# Inventories
# ---------------------------------------------------------------------------

def _latest_lbma(prefix: str) -> Path:
    cands = []
    for folder in (SRC, SRC / "raw", Path(__file__).resolve().parents[1] / "data" / "raw"):
        if folder.exists():
            cands.extend(folder.glob(prefix + "*.xlsx"))
    valid = [p for p in cands if p.is_file() and p.stat().st_size > 1000]
    if not valid:
        raise FileNotFoundError("No valid " + prefix + " workbook found")
    def key(path: Path):
        import re
        m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)-(\d{4})", path.name, re.I)
        months = {n.lower(): i for i, n in enumerate(["January","February","March","April","May","June","July","August","September","October","November","December"], 1)}
        if m:
            return (int(m.group(2)), months[m.group(1).lower()])
        return (0, 0)
    return sorted(valid, key=key)[-1]


def load_lbma_vaults():
    p = _latest_lbma("LBMA-London-Vault-Holdings-Data-")
    wb = openpyxl.load_workbook(p, data_only=True)
    ws = wb.active
    pts = []
    for i, row in enumerate(ws.iter_rows(values_only=True), 1):
        if i <= 3:
            continue
        month, gold, silver = row[0], row[1], row[2]
        if month is None:
            continue
        if isinstance(month, datetime):
            # month start dating; treat as month-end of that month
            d = date(month.year, month.month, 1)
            key = d.strftime("%Y-%m")
        else:
            key = str(month)[:7]
        g = fnum(gold)
        s = fnum(silver)
        if g is None:
            continue
        # values are thousand troy ounces
        pts.append({
            "month": key,
            "gold_koz": g,
            "silver_koz": s,
            "gold_toz": g * 1000,
            "silver_toz": (s * 1000) if s is not None else None,
            "gold_tonnes": g * 1000 / TOZ_PER_TONNE,
            "silver_tonnes": (s * 1000 / TOZ_PER_TONNE) if s is not None else None,
        })
    pts.sort(key=lambda x: x["month"])
    add_source(
        name="LBMA London Vault Holdings (monthly)",
        url="https://cdn.lbma.org.uk/downloads/LBMA-London-Vault-Holdings-Data-October-2026.xlsx",
        page="https://www.lbma.org.uk/prices-and-data/london-vault-data",
        accessed="2026-11-24",
        series="Month-end gold and silver holdings, thousand troy ounces, Jul 2016–Oct 2026",
        notes="Gold includes commercial vaults inside the M25 and Bank of England gold. Silver is commercial vaults only (BoE does not hold silver). Published about one month in arrears. November 2026 file was not yet available (CDN 403). Figures are not COMEX or SHFE inventories and must not be added together.",
    )
    copy_raw(p)
    return pts


def load_lbma_clearing():
    p = _latest_lbma("LBMA-Clearing-Data-")
    wb = openpyxl.load_workbook(p, data_only=True)
    ws = wb.active
    pts = []
    for i, row in enumerate(ws.iter_rows(values_only=True), 1):
        if i <= 3:
            continue
        month = row[0]
        if month is None:
            continue
        if isinstance(month, datetime):
            key = month.strftime("%Y-%m")
        else:
            key = str(month)[:7]
        g_oz, g_val, g_tr, s_oz, s_val, s_tr = [fnum(x) for x in row[1:7]]
        implied_g = (g_val * 1e9 / (g_oz * 1e6)) if g_oz and g_val else None
        implied_s = (s_val * 1e9 / (s_oz * 1e6)) if s_oz and s_val else None
        ratio = (implied_g / implied_s) if implied_g and implied_s else None
        pts.append({
            "month": key,
            "gold_moz": g_oz,
            "gold_value_usdbn": g_val,
            "gold_transfers": g_tr,
            "silver_moz": s_oz,
            "silver_value_usdbn": s_val,
            "silver_transfers": s_tr,
            "implied_gold_usd_per_toz": implied_g,
            "implied_silver_usd_per_toz": implied_s,
            "implied_au_ag_ratio": ratio,
        })
    pts.sort(key=lambda x: x["month"])
    add_source(
        name="LBMA Clearing Data (monthly daily averages)",
        url="https://cdn.lbma.org.uk/downloads/LBMA-Clearing-Data-September-2026.xlsx",
        page="https://www.lbma.org.uk/prices-and-data/clearing-data",
        accessed="2026-11-24",
        series="Daily-average ounces, US$ value and number of transfers, gold and silver, Oct 1996–Sep 2026",
        notes="OTC wholesale clearing among LPMCL members — not futures volume and not physical 'deliveries' in the COMEX/SHFE sense. Includes book transfers, physical shipments by clearers, and transfers over BoE accounts. Excludes allocations against unallocated accounts. October and November 2026 files were not yet published (CDN 403). Implied average prices are value ÷ ounces, computed from the official columns, and are a monthly average — not the LBMA Gold/Silver Price.",
    )
    copy_raw(p)
    return pts


def parse_shfe_week(path: Path):
    html = path.read_text(errors="replace")
    if len(html) < 10000:
        return None
    soup = BeautifulSoup(html, "html.parser")
    m = re.search(r"weeklystock_(\d{8})", path.name)
    week = m.group(1) if m else None
    week_iso = f"{week[:4]}-{week[4:6]}-{week[6:]}" if week else None
    result = {"week": week_iso, "file": path.name, "gold_kg": None, "silver_kg": None, "silver_warehouses": []}
    tables = soup.find_all("table")
    for tb in tables:
        rows = tb.find_all("tr")
        texts = [" ".join(c.get_text(" ", strip=True).split()) for c in tb.find_all(["td", "th"])]
        blob = " | ".join(texts)
        # GOLD total-only table
        if re.search(r"\bGOLD\b", blob) and re.search(r"Unit：Kg|Unit:Kg|Unit：kg", blob, re.I):
            # find numeric row
            for tr in rows:
                cells = [c.get_text(" ", strip=True).replace(",", "") for c in tr.find_all(["td", "th"])]
                nums = []
                for c in cells:
                    try:
                        nums.append(float(c))
                    except ValueError:
                        pass
                if len(nums) >= 2 and max(nums) > 1000:
                    # previous, this week, change
                    result["gold_prev_kg"] = nums[0]
                    result["gold_kg"] = nums[1]
                    result["gold_chg_kg"] = nums[2] if len(nums) > 2 else None
        if re.search(r"\bSILVER\b", blob) and re.search(r"Unit：Kg|Unit:Kg", blob, re.I):
            current_region = ""
            for tr in rows:
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                if not cells:
                    continue
                joined = " ".join(cells)
                if "SILVER" in joined or "Region" in joined or "Last week" in joined:
                    continue
                # warehouse rows have a name and numbers
                # Typical: Region, Warehouse, Prev, This, Change, Cap last, cap this, cap chg
                # or Warehouse first if region omitted
                clean = [c.replace(",", "") for c in cells]
                nums_idx = []
                for i, c in enumerate(clean):
                    try:
                        float(c)
                        nums_idx.append(i)
                    except ValueError:
                        pass
                if not nums_idx:
                    continue
                label_cells = [clean[i] for i in range(len(clean)) if i not in nums_idx]
                nums = [float(clean[i]) for i in nums_idx]
                name = " ".join(label_cells).strip()
                if name in ("Total", "Subtotal") or name.endswith("Subtotal"):
                    if name == "Total" and nums:
                        # this week is usually second number (on warrant this week)
                        result["silver_kg"] = nums[1] if len(nums) > 1 else nums[0]
                    continue
                # region-only row? if first cell is a region and second is warehouse
                # Store warehouse this-week on-warrant (2nd numeric)
                if len(nums) >= 2 and name:
                    # skip pure capacity-looking huge only? keep all warehouses
                    wh = name
                    # if first label looks like region and there's a second, already joined
                    result["silver_warehouses"].append({
                        "name": wh,
                        "prev_kg": nums[0],
                        "this_kg": nums[1],
                        "chg_kg": nums[2] if len(nums) > 2 else None,
                    })
    if result["gold_kg"] is None and result["silver_kg"] is None:
        return None
    return result


def load_shfe_stocks():
    weeks = []
    for p in sorted((SRC / "shfe").glob("weeklystock_*_EN.html")):
        rec = parse_shfe_week(p)
        if rec:
            weeks.append(rec)
            copy_raw(p, rec["file"])
    weeks.sort(key=lambda x: x["week"])
    add_source(
        name="SHFE weekly warehouse stocks (AU / AG)",
        url="https://www.shfe.com.cn/reports/tradedata/dailyandweeklydata/?query_params=weeklystock",
        example="https://www.shfe.com.cn/data/tradedata/future/stockdata/weeklystock_20261120/EN/all.html",
        accessed="2026-11-24",
        series="On-warrant stocks, kilograms, weekly Fridays 2026 (available weeks)",
        notes="Gold is published as a single on-warrant total (no warehouse breakdown in the English weekly report). Silver is listed by warehouse (Shanghai and Guangdong in recent weeks). Units are kilograms. These are SHFE futures delivery warehouse warrants, not SGE inventory and not London or COMEX stocks. Some holiday weeks return 404 and are omitted.",
    )
    return weeks


def parse_comex_xls(path: Path, metal: str):
    try:
        wb = xlrd.open_workbook(path)
    except Exception:
        return None
    sh = wb.sheet_by_index(0)
    report_date = None
    activity_date = None
    current = None
    depos = {}
    totals = {}
    for r in range(sh.nrows):
        rowvals = [sh.cell_value(r, c) if c < sh.ncols else "" for c in range(max(sh.ncols, 9))]
        for v in rowvals:
            if isinstance(v, str) and "Report Date" in v:
                report_date = parse_us_date(v)
            if isinstance(v, str) and "Activity Date" in v:
                activity_date = parse_us_date(v)
        c0 = str(rowvals[0]).strip() if rowvals else ""
        typ = c0.strip()
        if typ in ("Registered", "Pledged", "Eligible", "Total"):
            today = fnum(rowvals[7] if len(rowvals) > 7 else None)
            if current:
                depos.setdefault(current, {})[typ.lower()] = today
        elif typ.startswith("TOTAL") or typ.startswith("COMBINED"):
            today = fnum(rowvals[7] if len(rowvals) > 7 else None)
            totals[typ] = today
        elif typ and typ not in (
            "DEPOSITORY", "Troy Ounce", "GOLD", "SILVER",
            "COMMODITY EXCHANGE, INC.", "METAL DEPOSITORY STATISTICS",
        ) and not typ.lower().startswith("note") and not typ.lower().startswith("the information") \
           and not typ.lower().startswith("this report") and not typ.lower().startswith("for questions") \
           and "ELIGIBLE BRANDS" not in typ.upper():
            if any(k in typ.upper() for k in [
                "BANK", "BRINK", "JPM", "HSBC", "ASAHI", "LOOMIS", "MALCA", "MANFRA",
                "STONE", "TEXAS", "DELAWARE", "INTERNATIONAL", "DEPOSITORY", "PRECIOUS",
                "SCOTIA", "CNT", "VIA MAT", "J.P", "JP MORGAN", "JPMORGAN",
            ]) or typ.isupper() and len(typ) > 3:
                current = typ
    if not report_date and not totals:
        return None
    return {
        "metal": metal,
        "report_date": report_date.isoformat() if report_date else None,
        "activity_date": activity_date.isoformat() if activity_date else None,
        "source_file": path.name,
        "totals_toz": {
            "registered": totals.get("TOTAL REGISTERED"),
            "pledged": totals.get("TOTAL PLEDGED"),
            "eligible": totals.get("TOTAL ELIGIBLE"),
            "combined": totals.get("COMBINED TOTAL"),
        },
        "depositories": [
            {"name": k, **{kk: vv for kk, vv in v.items()}}
            for k, v in depos.items()
        ],
    }


def load_comex_stocks():
    gold, silver = [], []
    seen_g, seen_s = set(), set()
    for p in sorted((SRC / "cme").glob("Gold_Stocks_*.xls")):
        if p.stat().st_size < 5000:
            continue
        rec = parse_comex_xls(p, "gold")
        if rec and rec["report_date"] and rec["report_date"] not in seen_g:
            seen_g.add(rec["report_date"])
            gold.append(rec)
            copy_raw(p)
    for p in sorted((SRC / "cme").glob("Silver_stocks_*.xls")):
        if p.stat().st_size < 5000:
            continue
        rec = parse_comex_xls(p, "silver")
        if rec and rec["report_date"] and rec["report_date"] not in seen_s:
            seen_s.add(rec["report_date"])
            silver.append(rec)
            copy_raw(p)
    gold.sort(key=lambda x: x["report_date"])
    silver.sort(key=lambda x: x["report_date"])
    add_source(
        name="COMEX Daily Metal Stocks (Gold / Silver) via Internet Archive",
        url="https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls",
        url_silver="https://www.cmegroup.com/delivery_reports/Silver_stocks.xls",
        archive="https://web.archive.org/web/*/https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls",
        accessed="2026-11-24",
        series="Registered, pledged, eligible and combined stocks by depository, troy ounces",
        notes="cmegroup.com returned HTTP 403 to this environment. Files were retrieved from Internet Archive snapshots of the official CME daily Excel reports. Report Date and Activity Date are those printed on each file. Combined total includes registered, pledged and eligible stocks for both the standard Gold (GC) contract and the Gold Enhanced Delivery (4GC) contract where that note appears. Registered metal is eligible and in position for delivery against futures; eligible metal is in a licensed depository but not registered for delivery. These figures are not London vault holdings or SHFE warrants. CME does not publish a long official history; the time series here is only the archived snapshots we could fetch. To refresh, drop a newly downloaded official .xls into gsx-data/raw/.",
    )
    return gold, silver


# ---------------------------------------------------------------------------
# CFTC
# ---------------------------------------------------------------------------

def load_cot(path: Path, metal: str):
    data = json.loads(path.read_text())
    pts = []
    for rec in data:
        dt = (rec.get("report_date_as_yyyy_mm_dd") or "")[:10]
        if not dt:
            continue
        def gi(*keys):
            for k in keys:
                if rec.get(k) is not None:
                    return fnum(rec.get(k))
            return None
        mm_long = gi("m_money_positions_long_all")
        mm_short = gi("m_money_positions_short_all")
        pr_long = gi("prod_merc_positions_long")
        pr_short = gi("prod_merc_positions_short")
        sw_long = gi("swap_positions_long_all")
        sw_short = gi("swap__positions_short_all")
        ot_long = gi("other_rept_positions_long")
        ot_short = gi("other_rept_positions_short")
        nr_long = gi("nonrept_positions_long_all")
        nr_short = gi("nonrept_positions_short_all")
        oi = gi("open_interest_all")
        pts.append({
            "date": dt,
            "open_interest": oi,
            "managed_money_long": mm_long,
            "managed_money_short": mm_short,
            "managed_money_net": (mm_long - mm_short) if mm_long is not None and mm_short is not None else None,
            "producer_long": pr_long,
            "producer_short": pr_short,
            "producer_net": (pr_long - pr_short) if pr_long is not None and pr_short is not None else None,
            "swap_long": sw_long,
            "swap_short": sw_short,
            "swap_net": (sw_long - sw_short) if sw_long is not None and sw_short is not None else None,
            "other_long": ot_long,
            "other_short": ot_short,
            "other_net": (ot_long - ot_short) if ot_long is not None and ot_short is not None else None,
            "nonreportable_long": nr_long,
            "nonreportable_short": nr_short,
            "contract": rec.get("contract_market_name"),
            "market": rec.get("market_and_exchange_names"),
            "code": rec.get("cftc_contract_market_code"),
        })
    # unique by date, keep latest appearance (file is DESC already)
    by = OrderedDict()
    for p in sorted(pts, key=lambda x: x["date"]):
        by[p["date"]] = p
    pts = list(by.values())
    add_source(
        name=f"CFTC Disaggregated Commitments of Traders, COMEX {metal}",
        url="https://publicreporting.cftc.gov/resource/72hh-3qpy.json",
        page="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
        accessed="2026-11-24",
        series=f"Futures-only, contract market code {'088691' if metal=='gold' else '084691'}, weekly",
        notes="Positioning (open interest by trader category), not volume and not deliveries. Managed money is typically hedge funds / CTAs; producer/merchant is typically commercials hedging physical exposure. Figures are number of futures contracts (COMEX gold is 100 troy oz; silver is 5,000 troy oz).",
    )
    return pts


# ---------------------------------------------------------------------------
# Main compile
# ---------------------------------------------------------------------------

def last(pts, key="value"):
    if not pts:
        return None
    return pts[-1]


def find_on(pts, d, key="value"):
    by = {p["date"] if "date" in p else p.get("month"): p for p in pts}
    return by.get(d)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    CSV.mkdir(parents=True, exist_ok=True)

    compiled = now_hkt()

    # prices
    wgc3, wgc3_meta = load_wgc_main(SRC / "prices" / "wgc_main.json", "3y")
    wgc10, wgc10_meta = load_wgc_main(SRC / "prices" / "wgc_main_10y.json", "10y")
    add_source(
        name="World Gold Council / LBMA gold prices and SGE benchmark",
        url="https://fsapi.gold.org/api/goldprice/v13/chart/main?period=10y",
        page="https://www.gold.org/goldhub/data/gold-prices",
        accessed="2026-11-24",
        series="LBMA Gold Price AM/PM in USD, GBP, EUR; SGE AM/PM in CNY per gram; 10-year and 3-year windows, as-of 2026-11-23",
        notes="WGC redistributes the LBMA Gold Price (administered auction, formerly the London PM fix). SGE series are the Shanghai Gold Exchange AM/PM benchmarks in Chinese yuan per gram, not USD/oz. The 10-year 'main' feed is a lower-frequency sample (about 40 observations per year) starting 2016-11-23; the 3-year feed is denser. Daily COMEX futures (below) are used where a full daily path is needed. Licensed full daily LBMA history was not available as a free download.",
    )
    gcf, gcf_info = load_yahoo_chart(SRC / "prices" / "yahoo_chart_gcf.json")
    sif, sif_info = load_yahoo_chart(SRC / "prices" / "yahoo_chart_sif.json")
    add_source(
        name="Yahoo Finance chart API — COMEX front-month gold and silver futures",
        url="https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1d&range=10y",
        url_silver="https://query1.finance.yahoo.com/v8/finance/chart/SI=F?interval=1d&range=10y",
        accessed="2026-11-24",
        series="GC=F and SI=F daily OHLC and volume, plus last trade at fetch time",
        notes="These are COMEX futures, not the LBMA Gold or Silver Price. GC=F was quoted as 'Gold Dec 26' and SI=F as 'Silver Dec 26' at fetch time. The 24 Nov 2026 print is an in-progress session last trade (fetched about 13:23 HKT), not the official daily settlement. Volume on that date is therefore a partial session. Used for daily silver (no free LBMA silver history was obtained), COMEX volume, and a long daily gold path to sit beside macro drivers.",
    )

    # macros
    dgs10 = load_treasury_nominal()
    dfii10 = load_treasury_real()
    # breakeven from official legs
    dmap = {p["date"]: p["value"] for p in dgs10}
    rmap = {p["date"]: p["value"] for p in dfii10}
    breakeven = []
    for d in sorted(set(dmap) & set(rmap)):
        breakeven.append({"date": d, "value": dmap[d] - rmap[d]})
    add_source(
        name="10-year breakeven inflation (constructed)",
        url="https://home.treasury.gov/resource-center/data-chart-center/interest-rates/",
        accessed="2026-11-24",
        series="Treasury 10-year CMT minus Treasury 10-year real yield, daily",
        notes="Constructed from the two official Treasury curves above. This is the same concept as FRED T10YIE but is not the FRED series file (which could not be downloaded).",
    )
    effr = load_effr()
    wti = load_wti()
    dollar = load_broad_dollar()
    cny = load_cny()
    cpi, cpi_yoy = load_cpi()

    # inventories
    lbma_vaults = load_lbma_vaults()
    lbma_clearing = load_lbma_clearing()
    shfe = load_shfe_stocks()
    comex_g, comex_s = load_comex_stocks()

    # positioning
    cot_g = load_cot(SRC / "cftc" / "cot_gold.json", "gold")
    cot_s = load_cot(SRC / "cftc" / "cot_silver.json", "silver")

    # KPIs
    lbma_pm = wgc3.get("lbma_pm_usd") or wgc10.get("lbma_pm_usd") or []
    lbma_am = wgc3.get("lbma_am_usd") or []
    sge_pm = wgc3.get("sge_pm_cny") or wgc10.get("sge_pm_cny") or []
    sge_am = wgc3.get("sge_am_cny") or []

    latest_lbma = last(lbma_pm)
    latest_gcf = last(gcf)
    latest_sif = last(sif)
    latest_sge = last(sge_pm)
    latest_cny = last(cny)

    sge_usd_oz = None
    sge_usd_oz_note = None
    if latest_sge and latest_cny:
        # SGE is CNY per gram. USD/oz = (CNY/g * 31.1034768) / (CNY per USD)
        # Need CNY on same or previous day
        # find cny on or before sge date
        cny_on = None
        for p in reversed(cny):
            if p["date"] <= latest_sge["date"]:
                cny_on = p
                break
        if cny_on and cny_on["value"]:
            sge_usd_oz = latest_sge["value"] * G_PER_TOZ / cny_on["value"]
            sge_usd_oz_note = f"SGE PM {latest_sge['value']} CNY/g on {latest_sge['date']} converted with H.10 CNY per USD {cny_on['value']} on {cny_on['date']}."

    au_ag_comex = None
    if latest_gcf and latest_sif and latest_sif["close"]:
        au_ag_comex = latest_gcf["close"] / latest_sif["close"]

    # inventory snapshots
    lbma_last = last(lbma_vaults, "gold_toz")
    shfe_last = last(shfe)
    comex_g_last = last(comex_g)
    comex_s_last = last(comex_s)

    gaps = [
        {
            "topic": "FRED CSV downloads",
            "detail": "fred.stlouisfed.org/graph/fredgraph.csv timed out or returned 500 from this environment. Official source files were used instead (Treasury, NY Fed, EIA, Fed H.10, BLS) and are labelled as the source series of the named FRED IDs, not as FRED files.",
        },
        {
            "topic": "CME Group live site",
            "detail": "www.cmegroup.com returned HTTP 403 for Gold_Stocks.xls, Silver_stocks.xls, delivery notices and volume pages. Inventories were recovered from Internet Archive snapshots of those official files. COMEX delivery-notice counts and official daily volume/OI spreadsheets were not obtained. Yahoo Finance GC=F/SI=F volume is used as a COMEX futures volume proxy. Official URLs for the user to drop in are listed in Sources.",
        },
        {
            "topic": "LBMA silver daily price history",
            "detail": "No free daily LBMA Silver Price history could be downloaded (LBMA prices API returned 403; FRED daily silver was discontinued in 2022). Silver price charts use COMEX SI=F futures (labelled as such). A monthly implied average from LBMA clearing (value ÷ ounces) is shown as an OTC wholesale check, not as the official Silver Price.",
        },
        {
            "topic": "LBMA latest months",
            "detail": "London vault holdings are current through end-October 2026. Clearing data are current through September 2026. Newer month files returned 403 and were not on the LBMA pages.",
        },
        {
            "topic": "SGE inventory and volume",
            "detail": "SGE benchmark gold prices are included via the World Gold Council (CNY/gram). SGE warehouse inventory, volume and the official silver benchmark were not present as parseable tables in the public HTML (pages are largely JavaScript). Monthly 'Data Highlights' announcements exist on en.sge.com.cn but the figures were not extracted from a downloadable file this run.",
        },
        {
            "topic": "Hong Kong volume, open interest and inventories",
            "detail": "HKEX still lists USD Gold, CNH Gold, USD Silver and CNH Silver futures, physically delivered in Hong Kong (1 kg, 0.9999 gold for the USD gold contract). The product and statistics pages are JavaScript-driven and did not yield a usable public time series in the downloaded HTML (turnover cells on the commodities page were blank placeholders). CGSE (Chinese Gold & Silver Exchange Society / 金銀業貿易場) is the traditional Hong Kong tael market; its public homepage required login for prices and had no downloadable series. No public Loco Hong Kong vs Loco London premium series was found. SGE announced a Hong Kong Certified Vault in June 2025, but no vault-holdings series was obtained.",
        },
        {
            "topic": "Options volume, open interest and put/call",
            "detail": "COMEX options on GC/SI exist but CME market-data files were blocked (403). SHFE lists gold and silver options; no public options volume/OI file was parsed from the weekly stock pages or the data-download landing page. HKEX product pages describe gold and silver futures; a listed options time series was not obtained. The Options section therefore explains coverage honestly and does not show invented charts. CFTC figures in this dashboard are futures-only.",
        },
        {
            "topic": "COMEX deliveries vs volume",
            "detail": "Delivery-notice reports were not obtained (CME 403). Physically delivered COMEX gold and silver are typically a very small share of futures volume; that qualitative fact is noted on the page without a numeric deliveries series.",
        },
        {
            "topic": "SHFE futures volume and open interest",
            "detail": "Tried several daily-data URL patterns on shfe.com.cn; a complete parseable AU/AG volume & OI history was not confirmed in the files retrieved in this run. Warehouse stocks are included. If a daily file is later saved into gsx-data/raw/, the dashboard can be rebuilt.",
        },
    ]

    # compact series for the page (don't ship every COT field twice)
    def slim_price(pts):
        return [{"d": p["date"], "v": p["close"] if "close" in p else p["value"]} for p in pts]

    def slim_vol(pts):
        return [{"d": p["date"], "v": p.get("volume")} for p in pts if p.get("volume") is not None]

    data = {
        "meta": {
            "title": "Gold & Silver Exchanges Dashboard",
            "compiled_at_hkt": compiled.strftime("%Y-%m-%d %H:%M HKT"),
            "compiled_at_iso": compiled.isoformat(),
            "timezone": "Asia/Hong_Kong (UTC+8)",
            "disclaimer": "Every figure is taken from a file fetched on 24 Nov 2026. Series that could not be obtained are shown as labelled gaps, not estimates. Inventories are not summed across venues: definitions differ (COMEX registered vs eligible vs pledged, SHFE on-warrant kilograms, LBMA London commercial vaults plus Bank of England gold). LBMA is an OTC wholesale market, not a futures exchange.",
            "unit_factors": {
                "toz_per_kg": TOZ_PER_KG,
                "toz_per_tonne": TOZ_PER_TONNE,
                "grams_per_toz": G_PER_TOZ,
            },
        },
        "kpis": {
            "lbma_gold_pm_usd": latest_lbma,
            "lbma_gold_am_usd": last(lbma_am),
            "comex_gold_fut_usd": {"date": latest_gcf["date"], "value": latest_gcf["close"], "info": gcf_info} if latest_gcf else None,
            "comex_silver_fut_usd": {"date": latest_sif["date"], "value": latest_sif["close"], "info": sif_info} if latest_sif else None,
            "au_ag_ratio_comex": {"value": au_ag_comex, "basis": "COMEX GC=F close / SI=F close", "as_of": latest_gcf["date"] if latest_gcf else None},
            "sge_gold_pm_cny_per_g": latest_sge,
            "sge_gold_pm_usd_per_toz": {"value": sge_usd_oz, "note": sge_usd_oz_note},
            "effr": last(effr),
            "real_10y": last(dfii10),
            "nom_10y": last(dgs10),
            "breakeven_10y": last(breakeven),
            "wti": last(wti),
            "broad_dollar": last(dollar),
            "cpi_yoy": last(cpi_yoy),
        },
        "inventories": {
            "lbma_vaults": {
                "as_of_month": lbma_last["month"] if lbma_last else None,
                "latest": lbma_last,
                "series": lbma_vaults,
                "caveat": "Gold includes Bank of England holdings; silver does not. Month-end, published with a one-month lag.",
            },
            "shfe": {
                "as_of": shfe_last["week"] if shfe_last else None,
                "latest": {k: shfe_last[k] for k in shfe_last if k != "silver_warehouses"} if shfe_last else None,
                "latest_warehouses": shfe_last["silver_warehouses"] if shfe_last else [],
                "series": [
                    {
                        "week": w["week"],
                        "gold_kg": w.get("gold_kg"),
                        "silver_kg": w.get("silver_kg"),
                        "gold_tonnes": (w["gold_kg"] / 1000) if w.get("gold_kg") is not None else None,
                        "silver_tonnes": (w["silver_kg"] / 1000) if w.get("silver_kg") is not None else None,
                    }
                    for w in shfe
                ],
                "warehouse_history_latest_only": True,
            },
            "comex_gold": {
                "as_of_report_date": comex_g_last["report_date"] if comex_g_last else None,
                "as_of_activity_date": comex_g_last["activity_date"] if comex_g_last else None,
                "latest": comex_g_last,
                "series": [
                    {
                        "report_date": r["report_date"],
                        "activity_date": r["activity_date"],
                        **r["totals_toz"],
                    }
                    for r in comex_g
                ],
            },
            "comex_silver": {
                "as_of_report_date": comex_s_last["report_date"] if comex_s_last else None,
                "as_of_activity_date": comex_s_last["activity_date"] if comex_s_last else None,
                "latest": comex_s_last,
                "series": [
                    {
                        "report_date": r["report_date"],
                        "activity_date": r["activity_date"],
                        **r["totals_toz"],
                    }
                    for r in comex_s
                ],
            },
        },
        "prices": {
            "lbma_gold_pm_usd_3y": lbma_pm,
            "lbma_gold_am_usd_3y": lbma_am,
            "lbma_gold_pm_usd_10y_sampled": wgc10.get("lbma_pm_usd") or [],
            "sge_gold_pm_cny": sge_pm,
            "sge_gold_am_cny": sge_am,
            "comex_gold_fut": gcf,
            "comex_silver_fut": sif,
            "lbma_clearing_implied_monthly": [
                {
                    "month": p["month"],
                    "gold": p["implied_gold_usd_per_toz"],
                    "silver": p["implied_silver_usd_per_toz"],
                    "ratio": p["implied_au_ag_ratio"],
                }
                for p in lbma_clearing
                if p["month"] >= "2018-01"
            ],
        },
        "futures": {
            "comex_gold_volume": slim_vol(gcf),
            "comex_silver_volume": slim_vol(sif),
            "comex_gold_oi_cftc": [{"d": p["date"], "v": p["open_interest"]} for p in cot_g],
            "comex_silver_oi_cftc": [{"d": p["date"], "v": p["open_interest"]} for p in cot_s],
            "lbma_clearing": lbma_clearing,
            "contract_units": {
                "comex_gold_toz_per_contract": 100,
                "comex_silver_toz_per_contract": 5000,
                "hkex_usd_gold": "1 kilogram, 0.9999 fineness, physically delivered in Hong Kong (from HKEX product page, 2026).",
            },
        },
        "positioning": {
            "gold": cot_g,
            "silver": cot_s,
        },
        "drivers": {
            "effr": effr,
            "dgs10": dgs10,
            "dfii10": dfii10,
            "breakeven10": breakeven,
            "wti": wti,
            "broad_dollar": dollar,
            "cny_per_usd": cny,
            "cpi_sa": cpi,
            "cpi_yoy": cpi_yoy,
        },
        "venues": {
            "lbma": {
                "name": "LBMA (London Bullion Market Association)",
                "zh": "倫敦金銀市場協會",
                "role": "OTC wholesale bullion market (Loco London), not a futures exchange. Prices are auction benchmarks (LBMA Gold Price / Silver Price). Vault data cover London commercial vaults; gold totals include the Bank of England. Clearing data are daily-average unallocated/physical transfers among LPMCL clearers.",
            },
            "comex": {
                "name": "COMEX (CME Group)",
                "zh": "紐約商品交易所",
                "role": "US futures and options exchange. Gold (GC, 100 toz) and silver (SI, 5,000 toz), plus a Gold Enhanced Delivery (4GC) contract. Inventories are licensed-depository stocks split into registered (deliverable against futures), pledged, and eligible.",
            },
            "shfe": {
                "name": "Shanghai Futures Exchange (SHFE)",
                "zh": "上海期貨交易所",
                "role": "Mainland futures exchange listing gold (AU) and silver (AG) futures and options. Weekly warehouse reports show on-warrant stocks in kilograms.",
            },
            "sge": {
                "name": "Shanghai Gold Exchange (SGE)",
                "zh": "上海黃金交易所",
                "role": "Mainland physical gold (and silver) exchange. Publishes Shanghai Gold and Silver Benchmark Prices. This dashboard uses the WGC redistribution of the SGE gold AM/PM benchmark (CNY per gram). Inventory and volume tables were not obtained as static files.",
            },
            "hkex": {
                "name": "Hong Kong Exchanges and Clearing (HKEX)",
                "zh": "香港交易所",
                "role": "Lists USD Gold, CNH Gold, USD Silver and CNH Silver futures, physically delivered in Hong Kong. A usable public volume, open interest or inventory series was not present in the downloaded HTML.",
            },
            "cgse": {
                "name": "Chinese Gold & Silver Exchange Society (CGSE)",
                "zh": "金銀業貿易場",
                "role": "Hong Kong’s traditional physical bullion market (tael gold, HKD). The public site did not expose a downloadable price or inventory series without login.",
            },
        },
        "gaps": gaps,
        "sources": SOURCES,
    }

    # write json
    out_json = OUT / "data.json"
    out_json.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print("wrote", out_json, "bytes", out_json.stat().st_size)

    # helper CSVs
    write_csv("lbma_vaults.csv",
              [(r["month"], r["gold_toz"], r["silver_toz"], r["gold_tonnes"], r["silver_tonnes"]) for r in lbma_vaults],
              ["month", "gold_toz", "silver_toz", "gold_tonnes", "silver_tonnes"])
    write_csv("lbma_clearing.csv",
              [(r["month"], r["gold_moz"], r["gold_value_usdbn"], r["gold_transfers"], r["silver_moz"], r["silver_value_usdbn"], r["silver_transfers"]) for r in lbma_clearing],
              ["month", "gold_moz", "gold_value_usdbn", "gold_transfers", "silver_moz", "silver_value_usdbn", "silver_transfers"])
    write_csv("shfe_weekly_stocks.csv",
              [(r["week"], r.get("gold_kg"), r.get("silver_kg")) for r in shfe],
              ["week", "gold_kg", "silver_kg"])
    write_csv("comex_gold_stocks_snapshots.csv",
              [(r["report_date"], r["activity_date"], r["totals_toz"]["registered"], r["totals_toz"]["pledged"], r["totals_toz"]["eligible"], r["totals_toz"]["combined"]) for r in comex_g],
              ["report_date", "activity_date", "registered_toz", "pledged_toz", "eligible_toz", "combined_toz"])
    write_csv("comex_silver_stocks_snapshots.csv",
              [(r["report_date"], r["activity_date"], r["totals_toz"]["registered"], r["totals_toz"]["pledged"], r["totals_toz"]["eligible"], r["totals_toz"]["combined"]) for r in comex_s],
              ["report_date", "activity_date", "registered_toz", "pledged_toz", "eligible_toz", "combined_toz"])

    # SOURCES.md
    lines = [
        "# Sources — Gold & Silver Exchanges Dashboard",
        "",
        f"Compiled: {compiled.strftime('%Y-%m-%d %H:%M HKT')} (Asia/Hong_Kong, UTC+8).",
        "Every figure on the dashboard comes from a file fetched on this date. Nothing is invented.",
        "",
    ]
    for i, s in enumerate(SOURCES, 1):
        lines.append(f"## {i}. {s.get('name','')}")
        for k in ("url", "url_silver", "page", "archive", "accessed", "series", "notes"):
            if s.get(k):
                lines.append(f"- **{k}:** {s[k]}")
        lines.append("")
    lines += [
        "## Official URLs the user can drop in later",
        "",
        "If CME is reachable from a browser, save these into `gsx-data/raw/` and rebuild:",
        "",
        "- https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls",
        "- https://www.cmegroup.com/delivery_reports/Silver_stocks.xls",
        "- https://www.cmegroup.com/solutions/clearing/operations-and-deliveries/nymex-delivery-notices.html",
        "- https://www.cmegroup.com/market-data/volume-open-interest.html",
        "",
        "LBMA monthly updates (usually published on the fifth business day):",
        "",
        "- https://www.lbma.org.uk/prices-and-data/london-vault-data",
        "- https://www.lbma.org.uk/prices-and-data/clearing-data",
        "",
        "SHFE weekly stocks (Friday dates):",
        "",
        "- https://www.shfe.com.cn/data/tradedata/future/stockdata/weeklystock_YYYYMMDD/EN/all.html",
        "",
        "## Unit conventions",
        "",
        f"- 1 troy ounce = {G_PER_TOZ} grams.",
        f"- 1 kilogram = {TOZ_PER_KG:.8f} troy ounces.",
        f"- 1 metric tonne = {TOZ_PER_TONNE:.8f} troy ounces.",
        "- COMEX reports stocks in troy ounces.",
        "- LBMA vault files are in thousand troy ounces.",
        "- SHFE warehouse stocks are in kilograms (on warrant).",
        "- SGE gold benchmarks in the WGC feed are in CNY per gram.",
        "- Do not add inventories across venues.",
        "",
    ]
    (OUT / "SOURCES.md").write_text("\n".join(lines))
    print("wrote SOURCES.md")
    print("LBMA vault months", len(lbma_vaults), "last", lbma_last)
    print("SHFE weeks", len(shfe), "last", shfe_last["week"] if shfe_last else None, "gold_kg", shfe_last.get("gold_kg") if shfe_last else None, "silver_kg", shfe_last.get("silver_kg") if shfe_last else None)
    print("COMEX gold snaps", len(comex_g), "last", comex_g_last["report_date"] if comex_g_last else None)
    print("COMEX silver snaps", len(comex_s), "last", comex_s_last["report_date"] if comex_s_last else None if comex_s_last else None)
    print("CFTC gold", len(cot_g), "last", cot_g[-1]["date"] if cot_g else None)
    print("Prices LBMA PM", latest_lbma, "GC", latest_gcf["close"] if latest_gcf else None, "SI", latest_sif["close"] if latest_sif else None)


if __name__ == "__main__":
    raise SystemExit("Use scripts/update.py")
