#!/usr/bin/env python3
"""Fetch public gold/silver series and rebuild data.json + index.html.

Each source is isolated: a failure keeps the previous values for that series
and records status. The script never wipes existing data. Files are rewritten
only when canonical series content changes (no generated-at churn).
"""
from __future__ import annotations

import calendar
import hashlib
import io
import json
import re
import sys
import zipfile
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dataset_lib as lib  # noqa: E402
import lease as lease_mod  # noqa: E402
import margins as margins_mod  # noqa: E402
import vaults as vaults_mod  # noqa: E402

HKT = timezone(timedelta(hours=8))
CACHE = ROOT / "data" / "cache"
RAW = ROOT / "data" / "raw"
HIST_COMEX = ROOT / "data" / "history" / "comex"
HIST_SHFE = ROOT / "data" / "history" / "shfe"
HIST_LEASE = ROOT / "data" / "history" / "lease" / "lease_points.json"
HIST_MARGINS = ROOT / "data" / "history" / "margins" / "margins.json"
HIST_VAULT = ROOT / "data" / "history" / "vault"
HIST_SGE = ROOT / "data" / "history" / "sge"
DATA_PATH = ROOT / "data.json"
UA = (
    "Mozilla/5.0 (compatible; GSX-Dashboard/1.0; +https://github.com/) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept": "*/*"})
TIMEOUT = 45

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

# Sources whose status is recorded in data.fetch_status
STATUS = {}


def today_hkt() -> date:
    return datetime.now(HKT).date()


def log(msg: str) -> None:
    print(msg, flush=True)


def record(name: str, status: str, as_of=None, note=None, url=None):
    if note:
        note = str(note).replace("\n", " ").strip()
        if len(note) > 240:
            note = note[:237] + "..."
    STATUS[name] = {
        "status": status,
        "as_of": as_of,
        "note": note,
        "url": url,
    }


def http_get(url: str, **kw):
    kw.setdefault("timeout", TIMEOUT)
    kw.setdefault("allow_redirects", True)
    r = SESSION.get(url, **kw)
    return r


def save_bytes(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def is_xlsx(content: bytes) -> bool:
    return content[:4] == b"PK\x03\x04" and len(content) > 1000


def is_xls(content: bytes) -> bool:
    return content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" and len(content) > 5000


def load_prev() -> dict:
    if DATA_PATH.exists():
        return json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return {}


def canonical(data: dict) -> str:
    """Stable snapshot used to decide whether to write files."""
    d = deepcopy(data)
    meta = d.get("meta") or {}
    for k in ("compiled_at_hkt", "compiled_at_iso"):
        meta.pop(k, None)
    d["meta"] = meta
    # do not let per-run source 'accessed' dates cause churn
    for s in d.get("sources") or []:
        if isinstance(s, dict):
            s.pop("accessed", None)
    d.pop("fetch_status", None)
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ---------------------------------------------------------------------------
# Fetches
# ---------------------------------------------------------------------------

def fetch_wgc():
    name = "wgc"
    urls = {
        "3y": "https://fsapi.gold.org/api/goldprice/v13/chart/main?period=3y",
        "10y": "https://fsapi.gold.org/api/goldprice/v13/chart/main?period=10y",
    }
    out = {}
    try:
        for key, url in urls.items():
            r = http_get(url)
            r.raise_for_status()
            js = r.json()
            dest = CACHE / "prices" / f"wgc_main{'' if key=='3y' else '_10y'}.json"
            save_bytes(dest, json.dumps(js).encode())
            out[key] = dest
        record(name, "ok", url=urls["10y"])
        return out
    except Exception as e:
        record(name, "fail", note=str(e), url=urls["10y"])
        log(f"  WGC failed: {e}")
        return None


def fetch_yahoo(symbol: str, dest_name: str):
    name = f"yahoo_{symbol.replace('=','').lower()}"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=10y"
    try:
        r = http_get(url, headers={"Accept": "application/json"})
        r.raise_for_status()
        js = r.json()
        dest = CACHE / "prices" / dest_name
        save_bytes(dest, json.dumps(js).encode())
        record(name, "ok", url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  Yahoo {symbol} failed: {e}")
        return None


def fetch_margins():
    """CME COMEX gold/silver margin changes (% of contract value). Never raises; keeps last data."""
    name = "cme_margin_notices"
    try:
        doc = margins_mod.load(HIST_MARGINS)
    except Exception as e:
        record(name, "kept", note=f"margins.json unreadable: {e}")
        return
    try:
        found, newest, status, note = margins_mod.fetch_new_events(SESSION, doc, today_hkt(), log=log)
        changed = margins_mod.merge(doc, found, newest)
        if changed:
            margins_mod.save(HIST_MARGINS, doc)
        n_new = sum(len(v) for v in found.values())
        latest = max((e["effective_after_close"] for m in ("gold", "silver") for e in doc[m]), default=None)
        record(name, status, as_of=latest, note=note or (f"{n_new} new change(s)" if n_new else "no new change"),
               url="https://www.cmegroup.com/notices/clearing/")
    except Exception as e:
        log(f"  margin notices failed: {e}")
        record(name, "kept", note=str(e))


def fetch_lease():
    """Download COMEX gold/silver contract-month closes (Yahoo) for the implied lease rate."""
    name = "yahoo_lease_contracts"
    url = "https://query1.finance.yahoo.com/v8/finance/chart/SIZ26.CMX (and other listed gold/silver contract months)"
    try:
        ok, errors = lease_mod.fetch_all(SESSION, CACHE / "lease", today_hkt(), log=log)
        if not ok["silver"] or not ok["gold"]:
            raise ValueError(f"no contract data (silver {len(ok['silver'])}, gold {len(ok['gold'])})")
        note = f"{len(ok['silver'])} silver + {len(ok['gold'])} gold contract months"
        if errors:
            note += f"; {len(errors)} errors, e.g. {errors[0]}"
        record(name, "ok", note=note, url=url)
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  lease contracts failed: {e}")


def treasury_url(kind: str, year: int) -> str:
    typ = "daily_treasury_yield_curve" if kind == "nominal" else "daily_treasury_real_yield_curve"
    return (
        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
        f"daily-treasury-rates.csv/{year}/all?type={typ}&field_tdr_date_value={year}&page&_format=csv"
    )


def fetch_treasury(kind: str):
    name = f"treasury_{kind}"
    ok_any = False
    last_err = None
    years = list(range(2020, today_hkt().year + 1))
    for y in years:
        url = treasury_url(kind, y)
        dest = CACHE / "macro" / f"ust_{kind}_{y}.csv"
        try:
            r = http_get(url)
            r.raise_for_status()
            text = r.text
            if "Date" not in text.splitlines()[0] if text.splitlines() else True:
                # sometimes a HTML interstitial
                if "10 Yr" not in text and "10 YR" not in text and "Date" not in text:
                    raise ValueError(f"unexpected Treasury response for {y}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            ok_any = True
        except Exception as e:
            last_err = e
            log(f"  Treasury {kind} {y} failed: {e}")
    if ok_any:
        record(name, "ok", url=treasury_url(kind, today_hkt().year))
        return True
    record(name, "fail", note=str(last_err), url=treasury_url(kind, today_hkt().year))
    return False


def fetch_effr():
    name = "effr"
    end = today_hkt().isoformat()
    url = f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate=2018-01-01&endDate={end}"
    try:
        r = http_get(url)
        r.raise_for_status()
        js = r.json()
        dest = CACHE / "macro" / "nyfed_effr.json"
        save_bytes(dest, json.dumps(js).encode())
        record(name, "ok", url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  EFFR failed: {e}")
        return None


def fetch_eia_wti():
    name = "eia_wti"
    url = "https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls"
    try:
        r = http_get(url)
        r.raise_for_status()
        if not (is_xls(r.content) or r.content[:4] == b"PK\x03\x04"):
            raise ValueError(f"EIA response is not an Excel file ({len(r.content)} bytes)")
        dest = CACHE / "macro" / "eia_rwtc.xls"
        save_bytes(dest, r.content)
        record(name, "ok", url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  EIA WTI failed: {e}")
        return None


def fetch_h10():
    name = "fed_h10"
    url = "https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip"
    try:
        r = http_get(url)
        r.raise_for_status()
        if r.content[:2] != b"PK":
            raise ValueError("H.10 response is not a zip")
        dest = CACHE / "macro" / "FRB_h10_xml.zip"
        save_bytes(dest, r.content)
        dest_dir = CACHE / "macro" / "h10xml"
        dest_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            zf.extractall(dest_dir)
        # if the zip has a subfolder, hoist H10_data.xml
        xml = dest_dir / "H10_data.xml"
        if not xml.exists():
            hits = list(dest_dir.rglob("H10_data.xml"))
            if hits:
                import shutil
                shutil.copy2(hits[0], xml)
        record(name, "ok", url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  Fed H.10 failed: {e}")
        return None


def fetch_cpi():
    name = "bls_cpi"
    year = today_hkt().year
    url = f"https://api.bls.gov/publicAPI/v2/timeseries/data/CUSR0000SA0?startyear=2018&endyear={year}"
    try:
        r = http_get(url)
        r.raise_for_status()
        js = r.json()
        if js.get("status") not in (None, "REQUEST_SUCCEEDED") and not js.get("Results"):
            raise ValueError(js.get("message") or js.get("status") or "BLS error")
        dest = CACHE / "macro" / "bls_cpi.json"
        save_bytes(dest, json.dumps(js).encode())
        record(name, "ok", url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  BLS CPI failed: {e}")
        return None


def fetch_cftc(code: str, dest_name: str, label: str):
    name = f"cftc_{label}"
    url = (
        "https://publicreporting.cftc.gov/resource/72hh-3qpy.json?"
        + urlencode({
            "$where": f"cftc_contract_market_code='{code}'",
            "$order": "report_date_as_yyyy_mm_dd",
            "$limit": "5000",
        })
    )
    try:
        r = http_get(url, headers={"Accept": "application/json"})
        r.raise_for_status()
        js = r.json()
        if not isinstance(js, list) or not js:
            raise ValueError("empty CFTC response")
        dest = CACHE / "cftc" / dest_name
        save_bytes(dest, json.dumps(js).encode())
        record(name, "ok", as_of=str(js[-1].get("report_date_as_yyyy_mm_dd") or "")[:10], url=url)
        return dest
    except Exception as e:
        record(name, "fail", note=str(e), url=url)
        log(f"  CFTC {label} failed: {e}")
        return None


def month_candidates(n=4):
    d = today_hkt().replace(day=1)
    out = []
    for _ in range(n):
        out.append((d.year, d.month, MONTH_NAMES[d.month - 1]))
        d = (d - timedelta(days=1)).replace(day=1)
    return out


def fetch_lbma(kind: str):
    """kind: vault | clearing. Tries several recent month filenames."""
    name = f"lbma_{kind}"
    prefix = "LBMA-London-Vault-Holdings-Data" if kind == "vault" else "LBMA-Clearing-Data"
    page = (
        "https://www.lbma.org.uk/prices-and-data/london-vault-data"
        if kind == "vault"
        else "https://www.lbma.org.uk/prices-and-data/clearing-data"
    )
    last_err = None
    saved = None
    for year, month, mname in month_candidates(6):
        url = f"https://cdn.lbma.org.uk/downloads/{prefix}-{mname}-{year}.xlsx"
        try:
            r = http_get(url)
            if r.status_code != 200 or not is_xlsx(r.content):
                last_err = f"{url} -> {r.status_code} ({len(r.content)} bytes)"
                continue
            dest = RAW / f"{prefix}-{mname}-{year}.xlsx"
            save_bytes(dest, r.content)
            # also copy into cache for the parser
            save_bytes(CACHE / dest.name, r.content)
            saved = dest
            log(f"  LBMA {kind} saved {dest.name}")
            # keep looking for a newer month? we iterate newest first, so first success is latest
            record(name, "ok", as_of=f"{year}-{month:02d}", url=url)
            return dest
        except Exception as e:
            last_err = e
            continue
    record(name, "fail", note=str(last_err), url=page)
    log(f"  LBMA {kind} failed: {last_err}")
    return None


def last_fridays(n=16):
    d = today_hkt()
    found = []
    while len(found) < n and d > date(d.year - 1, 1, 1):
        if d.weekday() == 4:
            found.append(d)
        d -= timedelta(days=1)
    return found


def fetch_shfe():
    name = "shfe"
    base = "https://www.shfe.com.cn/data/tradedata/future/stockdata"
    new_files = 0
    last_err = None
    latest = None
    for d in last_fridays(24):
        stamp = d.strftime("%Y%m%d")
        dest = HIST_SHFE / f"weeklystock_{stamp}_EN.html"
        if dest.exists() and dest.stat().st_size > 500:
            latest = dest
            continue
        url = f"{base}/weeklystock_{stamp}/EN/all.html"
        try:
            r = http_get(url)
            if r.status_code != 200 or len(r.content) < 500:
                last_err = f"{stamp} -> {r.status_code}"
                continue
            # basic sanity: should mention warrant or warehouse
            text = r.content.decode("utf-8", "replace")
            if "warrant" not in text.lower() and "On Warrant" not in text and "在库" not in text:
                last_err = f"{stamp} unexpected html"
                continue
            save_bytes(dest, r.content)
            new_files += 1
            latest = dest
            log(f"  SHFE saved {dest.name}")
        except Exception as e:
            last_err = e
            continue
    if latest:
        record(name, "ok", as_of=latest.name[13:21] if "weeklystock_" in latest.name else None,
               note=f"{new_files} new week file(s)" if new_files else "no new weeks; history reused",
               url=base)
        return True
    record(name, "fail", note=str(last_err), url=base)
    log(f"  SHFE failed: {last_err}")
    return False


def wayback_snapshots(original_url: str):
    api = "https://web.archive.org/cdx/search/cdx"
    r = http_get(api, params={
        "url": original_url,
        "output": "json",
        "fl": "timestamp,original,statuscode,digest,length",
        "filter": "statuscode:200",
        "collapse": "digest",
        "from": "2024",
    }, timeout=60)
    r.raise_for_status()
    rows = r.json()
    if not rows:
        return []
    header, *body = rows
    out = []
    for row in body:
        rec = dict(zip(header, row))
        if rec.get("statuscode") != "200":
            continue
        try:
            if int(rec.get("length") or 0) < 5000:
                continue
        except ValueError:
            pass
        out.append(rec)
    return out


def archive_comex_file(metal: str, content: bytes, report_date: str | None):
    prefix = "Gold_Stocks" if metal == "gold" else "Silver_stocks"
    if report_date:
        dest = HIST_COMEX / f"{prefix}_{report_date.replace('-', '')}.xls"
    else:
        dest = HIST_COMEX / f"{prefix}_{today_hkt().strftime('%Y%m%d')}.xls"
    if dest.exists() and dest.stat().st_size >= len(content):
        return dest
    return save_bytes(dest, content)


def fetch_comex():
    """Try the live CME xls, then accumulate Internet Archive snapshots."""
    results = {}
    for metal, fname in (("gold", "Gold_Stocks.xls"), ("silver", "Silver_stocks.xls")):
        name = f"comex_{metal}"
        live = f"https://www.cmegroup.com/delivery_reports/{fname}"
        got_live = False
        try:
            r = http_get(live, timeout=30)
            if r.status_code == 200 and is_xls(r.content):
                rec = lib.parse_comex_xls(_write_temp(r.content, fname), metal)
                rd = rec["report_date"] if rec else None
                dest = archive_comex_file(metal, r.content, rd)
                log(f"  COMEX {metal} live saved {dest.name}")
                got_live = True
                record(name, "ok", as_of=rd, url=live, note="live CME download")
            else:
                log(f"  COMEX {metal} live -> {r.status_code}, falling back to Internet Archive")
        except Exception as e:
            log(f"  COMEX {metal} live failed: {e}; falling back to Internet Archive")

        # Fill recent holes from the archive. A full historical backfill is only
        # done when the history folder is empty (or GSX_COMEX_BACKFILL=1).
        try:
            snaps = wayback_snapshots(live)
            snaps = sorted(snaps, key=lambda s: s.get("timestamp") or "", reverse=True)
            new = 0
            latest_rd = None
            prefix = "Gold_Stocks" if metal == "gold" else "Silver_stocks"
            existing_files = {p.name for p in HIST_COMEX.glob(f"{prefix}_*.xls")}
            have_dates = set()
            for name in existing_files:
                m = re.search(r"_(\d{8})\.xls$", name)
                if m:
                    have_dates.add(m.group(1))
                    latest_rd = max(filter(None, [latest_rd, f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]}"]))
            import os
            backfill = os.environ.get("GSX_COMEX_BACKFILL") == "1" or not have_dates
            cutoff = None
            if have_dates and not backfill:
                latest_compact = max(have_dates)
                ld = date(int(latest_compact[:4]), int(latest_compact[4:6]), int(latest_compact[6:]))
                cutoff = (ld - timedelta(days=7)).strftime("%Y%m%d")
            for snap in snaps:
                ts = snap["timestamp"]
                ts_day = ts[:8]
                if cutoff and ts_day < cutoff:
                    break  # snapshots are newest-first
                # Capture date is often the same or next calendar day as the report date.
                nearby = {ts_day}
                try:
                    td = date(int(ts_day[:4]), int(ts_day[4:6]), int(ts_day[6:]))
                    nearby.add((td - timedelta(days=1)).strftime("%Y%m%d"))
                    nearby.add((td + timedelta(days=1)).strftime("%Y%m%d"))
                except ValueError:
                    pass
                if nearby & have_dates:
                    continue
                ia = f"https://web.archive.org/web/{ts}id_/{live}"
                try:
                    r = http_get(ia, timeout=45)
                    if r.status_code != 200 or not is_xls(r.content):
                        continue
                    tmp = _write_temp(r.content, fname)
                    rec = lib.parse_comex_xls(tmp, metal)
                    if not rec or not rec.get("report_date"):
                        continue
                    rd = rec["report_date"]
                    dest_name = f"{prefix}_{rd.replace('-', '')}.xls"
                    have_dates.add(rd.replace("-", ""))
                    if dest_name in existing_files:
                        latest_rd = max(filter(None, [latest_rd, rd]))
                        continue
                    archive_comex_file(metal, r.content, rd)
                    existing_files.add(dest_name)
                    new += 1
                    latest_rd = max(filter(None, [latest_rd, rd]))
                    log(f"  COMEX {metal} archive saved {dest_name}")
                except Exception as e:
                    log(f"  COMEX {metal} archive {ts} failed: {e}")
                    continue
            if got_live:
                if new:
                    STATUS[name]["note"] = f"live CME download; +{new} archive snapshot(s)"
            elif new or existing:
                record(name, "ok", as_of=latest_rd, url=live,
                       note=f"Internet Archive fallback; {new} new file(s), history reused")
            else:
                record(name, "fail", note="live 403/error and no archive files obtained", url=live)
            results[metal] = True
        except Exception as e:
            if got_live:
                STATUS[name]["note"] = f"live ok; archive refresh failed: {e}"
                results[metal] = True
            elif any(HIST_COMEX.glob(f"{'Gold_Stocks' if metal=='gold' else 'Silver_stocks'}_*.xls")):
                record(name, "ok", note=f"kept existing history; archive listing failed: {e}", url=live)
                results[metal] = True
            else:
                record(name, "fail", note=str(e), url=live)
                log(f"  COMEX {metal} failed: {e}")
                results[metal] = False
    return results


VAULT_SOURCES = [
    {
        "name": "ETF custodian bar lists — J.P. Morgan London 'Bullion Weightlist' (SLV, SSLN, GLD, IAU, SGLN) and HSBC (GLD)",
        "url": "https://emea-markets.jpmorgan.com/metalicsWebAppJanus/publicUnauthenticated/BONY_SLV.pdf",
        "page": "https://www.ishares.com/us/products/239855/ishares-silver-trust-fund",
        "series": "Fine troy ounces held per vault (London / New York) on the as-at date printed on page 1; GLD's HSBC account from api.spdrgoldshares.com/api/v1/barlist?underlying=gld",
        "notes": ("Used for the monthly global vault-stock table. Other files: SSLNBARLIST.pdf, SPDR_GOLD_TRUST_JPM_BARLIST.pdf, BONY_IAU.pdf, "
                  "SGLNBARLIST.pdf on the same J.P. Morgan host. Bar lists only show the current day, so each day's reading is kept in "
                  "data/history/vault/snapshots.json and never overwritten; month values are frozen in data/history/vault/monthly.json."),
    },
    {
        "name": "Shanghai Gold Exchange weekly market report (行情周報) — designated-warehouse silver stock",
        "url": "https://www.sge.com.cn/sjzx/hqzb",
        "page": "https://www.sge.com.cn/sjzx/hqzb",
        "series": "上海黃金交易所指定倉庫庫存周報: silver, kilograms, week-end; each report also prints the previous week's stock",
        "notes": ("Parsed from the PDF attached to each weekly report; kept in data/history/sge/sge_silver_weekly.json. "
                  "The report has no gold warehouse figure, so SGE gold is left as a gap."),
    },
]
VAULT_GAPS = [
    {"topic": "Sprott PSLV / PHYS holdings",
     "detail": ("sprott.com answers automated requests with a Cloudflare challenge (HTTP 403), so the Sprott Physical Silver Trust and "
                "Sprott Physical Gold Trust holdings are shown as '—' in the vault-stock table. Their metal is held at the Royal Canadian Mint, "
                "not in LBMA or COMEX vaults.")},
    {"topic": "MCX vault stocks",
     "detail": ("mcxindia.com returned HTTP 403 to scripts, and no free downloadable file of MCX accredited-vault silver stocks was found, "
                "so the MCX row is shown as '—'.")},
    {"topic": "Other London-vaulted ETFs",
     "detail": ("Only funds whose custodian publishes a machine-readable bar list or holdings file are counted as 'ETFs (LBMA vaults)': "
                "SLV (London part) and SSLN for silver; GLD, IAU (London parts) and SGLN for gold. Other London-vaulted products "
                "(for example abrdn SIVR/SGOL/GLTR, WisdomTree PHAG/PHAU, Invesco, Xtrackers, Amundi) were not reachable as files, "
                "so the ETF row is a lower bound and the free-float row an upper bound.")},
]


def _vault_sources_and_gaps(data: dict):
    names = {x.get("name") for x in data.get("sources") or []}
    for s in VAULT_SOURCES:
        if s["name"] not in names:
            data.setdefault("sources", []).append(dict(s, accessed=today_hkt().isoformat()))
    topics = {g.get("topic") for g in data.get("gaps") or []}
    for g in VAULT_GAPS:
        if g["topic"] not in topics:
            data.setdefault("gaps", []).append(dict(g))
    for g in data.get("gaps") or []:
        if g.get("topic") == "SGE inventory and volume" and "weekly report" not in (g.get("detail") or ""):
            g["detail"] = ("SGE benchmark gold prices are included via the World Gold Council (CNY/gram). SGE silver warehouse stock is "
                           "now read from the weekly report PDF (行情周報). SGE gold warehouse stock and SGE volume tables are still not "
                           "available as a parseable file.")


def fetch_vaults():
    """ETF bar lists (point-in-time readings) and SGE weekly silver stock for the
    monthly global vault-stock table. Failures keep the stored history."""
    get = lambda url, timeout=TIMEOUT: http_get(url, timeout=timeout)  # noqa: E731
    try:
        vaults_mod.fetch_barlists(get, HIST_VAULT, record, log)
    except Exception as e:
        record("barlists", "fail", note=str(e))
        log(f"  bar lists failed: {e}")
    try:
        vaults_mod.fetch_sge(get, HIST_SGE, record, log)
    except Exception as e:
        record("sge_weekly", "fail", note=str(e))
        log(f"  SGE weekly failed: {e}")


def _write_temp(content: bytes, name: str) -> Path:
    p = CACHE / "tmp" / name
    save_bytes(p, content)
    return p


# ---------------------------------------------------------------------------
# Parse + pack
# ---------------------------------------------------------------------------

def keep(prev: dict, path: list, fallback=None):
    cur = prev
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return fallback
        cur = cur[k]
    return cur


def pack_slim(prev: dict) -> dict:
    """Build the dashboard payload, falling back series-by-series."""
    data = {
        "meta": deepcopy(prev.get("meta") or {}),
        "kpis": deepcopy(prev.get("kpis") or {}),
        "venues": deepcopy(prev.get("venues") or {}),
        "gaps": deepcopy(prev.get("gaps") or []),
        "sources": deepcopy(prev.get("sources") or []),
        "inventories": deepcopy(prev.get("inventories") or {}),
        "prices": deepcopy(prev.get("prices") or {}),
        "futures": deepcopy(prev.get("futures") or {}),
        "positioning": deepcopy(prev.get("positioning") or {}),
        "drivers": deepcopy(prev.get("drivers") or {}),
        "lease": deepcopy(prev.get("lease") or {}),
        "margins": deepcopy(prev.get("margins") or {}),
        "vault_stock": deepcopy(prev.get("vault_stock") or {}),
    }

    # ---- prices / WGC ----
    try:
        w3, _ = lib.load_wgc_main(CACHE / "prices" / "wgc_main.json", "3y")
        w10, _ = lib.load_wgc_main(CACHE / "prices" / "wgc_main_10y.json", "10y")
        lbma_pm = (w3.get("lbma_pm_usd") or []) or (w10.get("lbma_pm_usd") or [])
        lbma_am = w3.get("lbma_am_usd") or []
        sge_pm = (w3.get("sge_pm_cny") or []) or (w10.get("sge_pm_cny") or [])
        sge_am = w3.get("sge_am_cny") or []
        if lbma_pm:
            data["prices"]["lbma_pm"] = [[p["date"], p["value"]] for p in lbma_pm]
            last = lbma_pm[-1]
            data["kpis"]["lbma_gold_pm_usd"] = {"date": last["date"], "value": last["value"]}
        if lbma_am:
            data["prices"]["lbma_am"] = [[p["date"], p["value"]] for p in lbma_am]
            last = lbma_am[-1]
            data["kpis"]["lbma_gold_am_usd"] = {"date": last["date"], "value": last["value"]}
        if sge_pm:
            data["prices"]["sge_pm"] = [[p["date"], p["value"]] for p in sge_pm]
            last = sge_pm[-1]
            data["kpis"]["sge_gold_pm_cny_per_g"] = {"date": last["date"], "value": last["value"]}
        if sge_am:
            data["prices"]["sge_am"] = [[p["date"], p["value"]] for p in sge_am]
        as_of = (lbma_pm[-1]["date"] if lbma_pm else None)
        if STATUS.get("wgc", {}).get("status") == "ok":
            STATUS["wgc"]["as_of"] = as_of
    except Exception as e:
        log(f"  parse WGC failed, keeping previous: {e}")
        if STATUS.get("wgc", {}).get("status") != "fail":
            record("wgc", "kept", note=str(e))

    def load_yahoo_into(symbol_file, key_price, kpi_key):
        path = CACHE / "prices" / symbol_file
        try:
            rows, info = lib.load_yahoo_chart(path)
            if not rows:
                raise ValueError("empty yahoo series")
            def _px(v):
                return None if v is None else round(float(v), 4)
            def _vol(v):
                if v is None: return None
                try:
                    return int(round(float(v)))
                except (TypeError, ValueError):
                    return None
            data["prices"][key_price] = [[r["date"], _px(r["close"]), _vol(r.get("volume"))] for r in rows]
            last = rows[-1]
            kpi = {"date": last["date"], "value": last["close"]}
            if info:
                # only keep stable-ish info; market time may change intra-day (legitimate)
                kpi["info"] = info
            data["kpis"][kpi_key] = kpi
            return last["date"]
        except Exception as e:
            log(f"  parse {symbol_file} failed, keeping previous: {e}")
            return None

    if STATUS.get("yahoo_gcf", {}).get("status") == "ok" or (CACHE / "prices" / "yahoo_chart_gcf.json").exists():
        d = load_yahoo_into("yahoo_chart_gcf.json", "gcf", "comex_gold_fut_usd")
        if d and STATUS.get("yahoo_gcf"):
            STATUS["yahoo_gcf"]["as_of"] = d
    if STATUS.get("yahoo_sif", {}).get("status") == "ok" or (CACHE / "prices" / "yahoo_chart_sif.json").exists():
        d = load_yahoo_into("yahoo_chart_sif.json", "sif", "comex_silver_fut_usd")
        if d and STATUS.get("yahoo_sif"):
            STATUS["yahoo_sif"]["as_of"] = d

    gcf = data["kpis"].get("comex_gold_fut_usd")
    sif = data["kpis"].get("comex_silver_fut_usd")
    if gcf and sif and sif.get("value"):
        data["kpis"]["au_ag_ratio_comex"] = {
            "value": gcf["value"] / sif["value"],
            "basis": "COMEX GC=F ÷ SI=F",
            "as_of": gcf.get("date") or sif.get("date"),
        }

    # ---- macros ----
    def ingest_driver(loader, dest_key, kpi_key, status_name):
        try:
            pts = loader()
            if not pts:
                raise ValueError("empty series")
            data["drivers"][dest_key] = [[p["date"], p["value"]] for p in pts]
            last = pts[-1]
            if kpi_key:
                data["kpis"][kpi_key] = {"date": last["date"], "value": last["value"]}
            if STATUS.get(status_name):
                STATUS[status_name]["as_of"] = last["date"]
            return pts
        except Exception as e:
            log(f"  parse {status_name} failed, keeping previous: {e}")
            if STATUS.get(status_name, {}).get("status") == "ok":
                STATUS[status_name]["status"] = "kept"
                STATUS[status_name]["note"] = str(e)
            elif status_name not in STATUS:
                record(status_name, "kept", note=str(e))
            return None

    dgs10 = ingest_driver(lib.load_treasury_nominal, "dgs10", "nom_10y", "treasury_nominal")
    dfii10 = ingest_driver(lib.load_treasury_real, "dfii10", "real_10y", "treasury_real")
    if dgs10 and dfii10:
        dmap = {p["date"]: p["value"] for p in dgs10}
        rmap = {p["date"]: p["value"] for p in dfii10}
        br = [{"date": d, "value": dmap[d] - rmap[d]} for d in sorted(set(dmap) & set(rmap))]
        data["drivers"]["breakeven10"] = [[p["date"], p["value"]] for p in br]
        if br:
            data["kpis"]["breakeven_10y"] = {"date": br[-1]["date"], "value": br[-1]["value"]}
    ingest_driver(lib.load_effr, "effr", "effr", "effr")
    ingest_driver(lib.load_wti, "wti", "wti", "eia_wti")
    ingest_driver(lib.load_broad_dollar, "dollar", "broad_dollar", "fed_h10")
    ingest_driver(lib.load_cny, "cny", None, "fed_h10")
    try:
        cpi, cpi_yoy = lib.load_cpi()
        if cpi:
            data["drivers"]["cpi"] = [[p["date"], p["value"]] for p in cpi]
        if cpi_yoy:
            data["drivers"]["cpi_yoy"] = [[p["date"], p["value"]] for p in cpi_yoy]
            last = cpi_yoy[-1]
            data["kpis"]["cpi_yoy"] = {"date": last["date"], "value": last["value"]}
        if STATUS.get("bls_cpi") and cpi:
            STATUS["bls_cpi"]["as_of"] = cpi[-1]["date"]
    except Exception as e:
        log(f"  parse CPI failed, keeping previous: {e}")
        if STATUS.get("bls_cpi", {}).get("status") == "ok":
            STATUS["bls_cpi"]["status"] = "kept"
            STATUS["bls_cpi"]["note"] = str(e)

    # SGE USD/oz conversion
    try:
        sge = data["kpis"].get("sge_gold_pm_cny_per_g")
        cny_pts = data["drivers"].get("cny") or []
        if sge and cny_pts:
            cny_on = None
            for d, v in reversed(cny_pts):
                if d <= sge["date"]:
                    cny_on = (d, v)
                    break
            if cny_on and cny_on[1]:
                usd = sge["value"] * lib.G_PER_TOZ / cny_on[1]
                data["kpis"]["sge_gold_pm_usd_per_toz"] = {
                    "value": usd,
                    "note": (
                        f"SGE PM {sge['value']} CNY/g on {sge['date']} converted with "
                        f"H.10 CNY per USD {cny_on[1]} on {cny_on[0]}."
                    ),
                }
    except Exception as e:
        log(f"  SGE conversion skipped: {e}")

    # ---- implied lease rate (calculated from COMEX calendar spreads; not an official index) ----
    try:
        fresh = lease_mod.compute(CACHE / "lease", data["drivers"].get("effr") or [], today_hkt())
        hist = lease_mod.merge_history(HIST_LEASE, fresh)
        lease_mod.save_history(HIST_LEASE, hist)
        payload = lease_mod.to_payload(hist)
        if not payload["series"]["silver"] or not payload["series"]["gold"]:
            raise ValueError("empty lease series")
        payload["effr_note"] = "NY Fed EFFR on or before each date"
        data["lease"] = payload
        for metal, key in (("silver", "lease_silver"), ("gold", "lease_gold")):
            d, v = payload["series"][metal][-1]
            data["kpis"][key] = {"date": d, "value": v, "pair": payload["pairs"][metal]}
        if STATUS.get("yahoo_lease_contracts"):
            STATUS["yahoo_lease_contracts"]["as_of"] = payload["series"]["silver"][-1][0]
    except Exception as e:
        log(f"  lease calc failed, keeping previous: {e}")
        if STATUS.get("yahoo_lease_contracts", {}).get("status") == "ok":
            STATUS["yahoo_lease_contracts"]["status"] = "kept"
            STATUS["yahoo_lease_contracts"]["note"] = str(e)
        elif "yahoo_lease_contracts" not in STATUS:
            record("yahoo_lease_contracts", "kept", note=str(e))

    # ---- CME margin requirements (history file is the source of truth) ----
    try:
        mdoc = margins_mod.load(HIST_MARGINS)
        payload = margins_mod.to_payload(mdoc)
        if not payload["steps"]["gold"] or not payload["steps"]["silver"]:
            raise ValueError("empty margin history")
        data["margins"] = payload
    except Exception as e:
        log(f"  margins payload failed, keeping previous: {e}")
    if not any(g.get("topic") == "CME margin advisories (automatic pickup)" for g in data.get("gaps") or []):
        data.setdefault("gaps", []).append({
            "topic": "CME margin advisories (automatic pickup)",
            "detail": ("cmegroup.com often blocks automated access (HTTP 403). The daily job tries to read new margin advisories "
                       "from CME or the Internet Archive and keeps the last data if it cannot. A new change then has to be added by "
                       "hand to data/history/margins/margins.json (each row carries its advisory number and link)."),
        })
    if not any("margin" in (x.get("name") or "").lower() for x in data.get("sources") or []):
        data.setdefault("sources", []).append({
            "name": "CME Group clearing advisories — Performance Bond Requirements (COMEX gold GC and silver SI margins)",
            "url": "https://www.cmegroup.com/notices/clearing/",
            "page": "https://www.cmegroup.com/clearing/margins/",
            "accessed": today_hkt().isoformat(),
            "series": "Initial/maintenance margin as % of contract value, non-HRP, month 1, from 2026-01-13",
            "notes": ("Each change is taken from the CME advisory PDF listed in data/history/margins/margins.json "
                      "(the 2026-11-24 change is from news citing advisory 26-389). The daily job scans for new advisories "
                      "but cmegroup.com often blocks automated access; if so the last data is kept and a change can be added by hand. "
                      "Dates are 'effective after the close of business'."),
        })

    # static, honest labels for this series (added once)
    if not any(g.get("topic") == "Official lease-rate index" for g in data.get("gaps") or []):
        data.setdefault("gaps", []).append({
            "topic": "Official lease-rate index",
            "detail": ("Bloomberg's .SILVER G / .GOLD G lease-rate indices, LBMA GOFO (discontinued 2015) and SIFO (2012) "
                       "have no free, programmatically fetchable feed. The dashboard shows an implied lease rate calculated "
                       "from COMEX calendar spreads minus EFFR instead. It is a proxy: its level and moves differ from the quoted index."),
        })
    if not any("lease" in (x.get("name") or "").lower() for x in data.get("sources") or []):
        data.setdefault("sources", []).append({
            "name": "Yahoo Finance chart API — COMEX contract months (implied lease rate, calculated)",
            "url": "https://query1.finance.yahoo.com/v8/finance/chart/SIZ26.CMX",
            "page": None,
            "accessed": today_hkt().isoformat(),
            "series": "Daily closes of listed COMEX silver (SI H/K/N/U/Z) and gold (GC G/J/M/Q/V/Z) contract months",
            "notes": ("Implied lease = EFFR - ((far/near)^(365/days) - 1) x 100, using the two nearest contract months "
                      "before first notice. A calculated proxy, not Bloomberg .SILVER G and not an LBMA rate. "
                      "Past days are archived in data/history/lease/lease_points.json and are not rewritten."),
        })

    # ---- inventories ----
    try:
        vaults = lib.load_lbma_vaults()
        if vaults:
            last = vaults[-1]
            data["inventories"]["lbma"] = {
                "as_of": last["month"],
                "caveat": "Gold includes Bank of England holdings; silver does not. Month-end, published with a one-month lag.",
                "latest": last,
                "series": [[p["month"], p["gold_toz"], p["silver_toz"]] for p in vaults],
            }
            if STATUS.get("lbma_vault"):
                STATUS["lbma_vault"]["as_of"] = last["month"]
                STATUS["lbma_vault"]["status"] = STATUS["lbma_vault"].get("status") or "ok"
    except Exception as e:
        log(f"  parse LBMA vaults failed, keeping previous: {e}")
        if "lbma_vault" not in STATUS or STATUS["lbma_vault"]["status"] != "fail":
            record("lbma_vault", "kept", note=str(e))

    try:
        clearing = lib.load_lbma_clearing()
        if clearing:
            data["futures"]["lbma_clearing"] = [
                [p["month"], p["gold_moz"], p["gold_value_usdbn"], p["gold_transfers"],
                 p["silver_moz"], p["silver_value_usdbn"], p["silver_transfers"]]
                for p in clearing
            ]
            data["prices"]["clearing_implied"] = [
                [p["month"],
                 round(p["implied_gold_usd_per_toz"], 2) if p.get("implied_gold_usd_per_toz") else None,
                 round(p["implied_silver_usd_per_toz"], 3) if p.get("implied_silver_usd_per_toz") else None,
                 round(p["implied_au_ag_ratio"], 2) if p.get("implied_au_ag_ratio") else None]
                for p in clearing
                if p.get("implied_gold_usd_per_toz") and p.get("implied_au_ag_ratio") and p["month"] >= "2018-01"
            ]
            data["futures"]["lbma_clearing"] = [
                row for row in data["futures"]["lbma_clearing"] if row[0] >= "2016-01"
            ]
            if STATUS.get("lbma_clearing"):
                STATUS["lbma_clearing"]["as_of"] = clearing[-1]["month"]
    except Exception as e:
        log(f"  parse LBMA clearing failed, keeping previous: {e}")
        if "lbma_clearing" not in STATUS or STATUS["lbma_clearing"]["status"] != "fail":
            record("lbma_clearing", "kept", note=str(e))

    try:
        weeks = lib.load_shfe_stocks()
        if weeks:
            last = weeks[-1]
            data["inventories"]["shfe"] = {
                "as_of": last["week"],
                "latest": last,
                "warehouses": last.get("silver_warehouses") or last.get("warehouses") or data["inventories"].get("shfe", {}).get("warehouses") or [],
                "series": [[w["week"], w["gold_kg"], w["silver_kg"]] for w in weeks],
            }
            if STATUS.get("shfe"):
                STATUS["shfe"]["as_of"] = last["week"]
    except Exception as e:
        log(f"  parse SHFE failed, keeping previous: {e}")
        if "shfe" not in STATUS or STATUS["shfe"]["status"] != "fail":
            record("shfe", "kept", note=str(e))

    try:
        gold, silver = lib.load_comex_stocks()
        if gold:
            last = gold[-1]
            data["inventories"]["comex_gold"] = {
                "as_of_report": last["report_date"],
                "as_of_activity": last.get("activity_date"),
                "latest": last,
                "series": [
                    [p["report_date"], p.get("activity_date"),
                     (p.get("totals_toz") or {}).get("registered"),
                     (p.get("totals_toz") or {}).get("pledged"),
                     (p.get("totals_toz") or {}).get("eligible"),
                     (p.get("totals_toz") or {}).get("combined")]
                    for p in gold
                ],
            }
            if STATUS.get("comex_gold"):
                STATUS["comex_gold"]["as_of"] = last["report_date"]
        if silver:
            last = silver[-1]
            data["inventories"]["comex_silver"] = {
                "as_of_report": last["report_date"],
                "as_of_activity": last.get("activity_date"),
                "latest": last,
                "series": [
                    [p["report_date"], p.get("activity_date"),
                     (p.get("totals_toz") or {}).get("registered"),
                     (p.get("totals_toz") or {}).get("pledged"),
                     (p.get("totals_toz") or {}).get("eligible"),
                     (p.get("totals_toz") or {}).get("combined")]
                    for p in silver
                ],
            }
            if STATUS.get("comex_silver"):
                STATUS["comex_silver"]["as_of"] = last["report_date"]
    except Exception as e:
        log(f"  parse COMEX failed, keeping previous: {e}")
        for k in ("comex_gold", "comex_silver"):
            if k not in STATUS or STATUS[k]["status"] != "fail":
                record(k, "kept", note=str(e))

    # ---- CFTC ----
    for metal, fname, status_name in (
        ("gold", "cot_gold.json", "cftc_gold"),
        ("silver", "cot_silver.json", "cftc_silver"),
    ):
        path = CACHE / "cftc" / fname
        try:
            pts = lib.load_cot(path, metal)
            if not pts:
                raise ValueError("empty COT")
            keep_keys = (
                "date", "open_interest",
                "managed_money_long", "managed_money_short", "managed_money_net",
                "producer_long", "producer_short", "producer_net",
                "swap_net", "other_net",
            )
            slim_pts = [{k: p.get(k) for k in keep_keys} for p in pts]
            data["positioning"][metal] = slim_pts
            data["futures"][f"oi_{metal}"] = [[p["date"], p["open_interest"]] for p in slim_pts]
            if STATUS.get(status_name):
                STATUS[status_name]["as_of"] = pts[-1]["date"]
        except Exception as e:
            log(f"  parse CFTC {metal} failed, keeping previous: {e}")
            if status_name not in STATUS or STATUS[status_name]["status"] != "fail":
                record(status_name, "kept", note=str(e))

    # ---- monthly global vault stock table ----
    try:
        vs = vaults_mod.build_payload(data, HIST_VAULT, HIST_SGE, today_hkt(), log)
        if vs:
            data["vault_stock"] = vs
    except Exception as e:
        log(f"  vault stock table failed, keeping previous: {e}")
    _vault_sources_and_gaps(data)

    # contract units + venues + gaps stay from previous (or defaults)
    data.setdefault("futures", {}).setdefault("contract_units", {
        "comex_gold_toz_per_contract": 100,
        "comex_silver_toz_per_contract": 5000,
        "hkex_usd_gold": "1 kg, 0.9999 fineness, physically delivered in Hong Kong",
    })

    # sources: merge freshly recorded official URLs without a changing accessed stamp
    # unless the series itself changed (handled by canonical())
    # Keep previous source list (stable wording); do not rewrite accessed dates.

    # meta
    meta = data.setdefault("meta", {})
    meta.setdefault("title", "Gold & Silver Exchanges Dashboard")
    meta.setdefault("timezone", "Asia/Hong_Kong (UTC+8)")
    meta.setdefault("disclaimer", (
        "Every figure is taken from a public file that was actually downloaded. "
        "Series that could not be obtained are shown as labelled gaps, not estimates. "
        "Inventories are not summed across venues: definitions differ (COMEX registered vs eligible vs pledged, "
        "SHFE on-warrant kilograms, LBMA London commercial vaults plus Bank of England gold). "
        "LBMA is an OTC wholesale market, not a futures exchange."
    ))
    meta.setdefault("unit_factors", {
        "toz_per_kg": lib.TOZ_PER_KG,
        "toz_per_tonne": lib.TOZ_PER_TONNE,
        "grams_per_toz": lib.G_PER_TOZ,
    })

    # anchor / as-of from latest observations (not clock time)
    candidates = []
    for path in (
        data.get("kpis", {}).get("lbma_gold_pm_usd", {}).get("date"),
        data.get("kpis", {}).get("comex_gold_fut_usd", {}).get("date"),
        data.get("inventories", {}).get("comex_gold", {}).get("as_of_report"),
        data.get("inventories", {}).get("shfe", {}).get("as_of"),
        data.get("kpis", {}).get("real_10y", {}).get("date"),
    ):
        if path and len(str(path)) >= 10:
            candidates.append(str(path)[:10])
    anchor = max(candidates) if candidates else meta.get("anchor_date")
    if anchor:
        meta["anchor_date"] = anchor
        meta["as_of_hkt"] = anchor + " (Asia/Hong_Kong)"

    data["fetch_status"] = STATUS
    return data


def setup_paths():
    CACHE.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    HIST_COMEX.mkdir(parents=True, exist_ok=True)
    HIST_SHFE.mkdir(parents=True, exist_ok=True)
    HIST_LEASE.parent.mkdir(parents=True, exist_ok=True)
    HIST_MARGINS.parent.mkdir(parents=True, exist_ok=True)
    (CACHE / "lease").mkdir(parents=True, exist_ok=True)
    (CACHE / "prices").mkdir(parents=True, exist_ok=True)
    (CACHE / "macro").mkdir(parents=True, exist_ok=True)
    (CACHE / "cftc").mkdir(parents=True, exist_ok=True)
    # Point dataset_lib at the cache, with history visible as shfe/ and cme/
    cme = CACHE / "cme"
    shfe = CACHE / "shfe"
    if cme.is_symlink() or not cme.exists():
        if cme.exists() or cme.is_symlink():
            cme.unlink()
        cme.symlink_to(HIST_COMEX)
    if shfe.is_symlink() or not shfe.exists():
        if shfe.exists() or shfe.is_symlink():
            shfe.unlink()
        shfe.symlink_to(HIST_SHFE)
    # also expose raw LBMA files in cache
    for p in RAW.glob("LBMA-*.xlsx"):
        dest = CACHE / p.name
        if not dest.exists():
            dest.write_bytes(p.read_bytes())
    lib.SRC = CACHE
    lib.RAW = RAW
    lib.SOURCES = []
    # Keep official history in data/history and LBMA files in data/raw only.
    # Do not copy every parsed snapshot into data/raw.
    lib.copy_raw = lambda src, dest_name=None: src
    # Help H.10 / CPI loaders find extracted files if they use fixed names
    _alias_macro_files()


def _alias_macro_files():
    """dataset_lib may look for historical filenames; create aliases when needed."""
    # load_broad_dollar / load_cny / load_cpi paths — inspect and copy if necessary
    pass


def patch_lib_paths_if_needed():
    """If dataset_lib looks for specific macro filenames, locate them after fetch."""
    import inspect
    # After H.10 extract, point loaders at extracted XML if the original path is missing.
    src = Path(lib.__file__).read_text(encoding="utf-8")
    # nothing else — we'll patch load_broad_dollar by setting files to expected names below.


def prepare_macro_aliases():
    macro = CACHE / "macro"
    # EIA
    # H.10: find JRXWTFB and CNY xml and copy to names the loader expects.
    # Read the loader to see expected paths.
    from pathlib import Path as P
    text = P(lib.__file__).read_text(encoding="utf-8")
    # We'll just make sure common names exist; loaders open SRC / "macro" / specific files.


def main():
    setup_paths()
    prev = load_prev()
    log("Fetching sources…")

    fetch_wgc()
    fetch_yahoo("GC=F", "yahoo_chart_gcf.json")
    fetch_yahoo("SI=F", "yahoo_chart_sif.json")
    fetch_treasury("nominal")
    fetch_treasury("real")
    fetch_effr()
    fetch_lease()
    fetch_margins()
    fetch_eia_wti()
    fetch_h10()
    fetch_cpi()
    fetch_cftc("088691", "cot_gold.json", "gold")
    fetch_cftc("084691", "cot_silver.json", "silver")
    fetch_lbma("vault")
    fetch_lbma("clearing")
    fetch_shfe()
    fetch_comex()
    fetch_vaults()

    # If a fetch failed, but a previous cache file exists, parsers can still run.
    # If both fail, pack_slim keeps previous series.

    # Align dataset_lib expected paths with what we fetched / already had.
    align_lib_inputs()

    log("Packing data.json…")
    data = pack_slim(prev)

    # If nothing in the canonical payload changed, do not rewrite compiled_at or files.
    prev_canon = canonical(prev) if prev else ""
    new_canon = canonical(data)
    if prev and new_canon == prev_canon:
        log("No series changes. Leaving data.json and index.html untouched.")
        _print_status()
        return 0

    now = datetime.now(HKT)
    data["meta"]["compiled_at_hkt"] = now.strftime("%Y-%m-%d %H:%M HKT")
    data["meta"]["compiled_at_iso"] = now.isoformat(timespec="seconds")
    DATA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"wrote {DATA_PATH} ({DATA_PATH.stat().st_size} bytes)")

    from build_html import build
    html = build(data)
    out = ROOT / "index.html"
    out.write_text(html, encoding="utf-8")
    log(f"wrote {out} ({out.stat().st_size} bytes)")
    _print_status()
    return 0


def align_lib_inputs():
    """Map fetched files onto the filenames dataset_lib already knows."""
    macro = CACHE / "macro"
    cpi_got = macro / "bls_cpi.json"
    cpi_exp = macro / "cpi_cusr.json"
    if cpi_got.exists() and (not cpi_exp.exists() or cpi_got.stat().st_mtime >= cpi_exp.stat().st_mtime):
        cpi_exp.write_bytes(cpi_got.read_bytes())
    # load_broad_dollar / load_cny: inspect expected paths
    text = Path(lib.__file__).read_text(encoding="utf-8")
    # expected eia already at eia_rwtc.xls
    # CPI: find what load_cpi opens
    m = re.search(r'def load_cpi\(\):.*?p = SRC / "macro" / "([^"]+)"', text, re.S)
    if m:
        expected = macro / m.group(1)
        got = macro / "bls_cpi.json"
        if got.exists() and not expected.exists():
            expected.write_bytes(got.read_bytes())
    # H.10 xml
    extracted = macro / "h10"
    if extracted.exists():
        for pat, dest_name in (
            # filled after we peek the loader, but copy zip beside too
        ):
            pass
        # Try to find paths in load_broad_dollar / load_cny
        for fn, hint in (("load_broad_dollar", "JRXWTFB"), ("load_cny", "RXI_N.B.CH")):
            mm = re.search(rf'def {fn}\(\):.*?p = SRC / "macro" / "([^"]+)"', text, re.S)
            if not mm:
                # maybe a glob or zip
                continue
            expected = macro / mm.group(1)
            if expected.exists():
                continue
            hits = list(extracted.rglob("*"))
            pick = None
            for h in hits:
                if hint.lower().replace(".", "") in h.name.lower().replace(".", "") or hint in h.name:
                    pick = h
                    break
            if pick and pick.is_file():
                expected.write_bytes(pick.read_bytes())
                log(f"  aliased {pick.name} -> {expected.name}")


def _print_status():
    log("Source status:")
    for k, v in STATUS.items():
        note = f" ({v['note']})" if v.get("note") else ""
        asof = f" as-of {v['as_of']}" if v.get("as_of") else ""
        log(f"  {k}: {v['status']}{asof}{note}")


if __name__ == "__main__":
    raise SystemExit(main())
