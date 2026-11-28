"""CME COMEX gold (GC) / silver (SI) margin-requirement history.

The history lives in data/history/margins/margins.json (a hand-verifiable list of
change events, each with its CME advisory number and URL). The daily update tries
to pick up NEW CME performance-bond advisories (chadv26-NNN.pdf), reading the
"COMEX 100 GOLD FUTURES (GC)" and "COMEX 5000 SILVER FUTURES (SI)" non-HRP month-1
rows. cmegroup.com blocks many datacentre IPs (HTTP 403); if CME cannot be read, or the
Internet Archive copy is missing, nothing is changed and the last data is kept.
If that happens, add the change to margins.json by hand (same fields as existing rows).
"""
from __future__ import annotations

import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

PDF_URL = "https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/{y}/{m:02d}/chadv{yy:02d}-{n}.pdf"
IA_URL = "https://web.archive.org/web/2id_/" + PDF_URL
HRP_FACTOR = 1.10
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}

ROW = re.compile(
    r"\b(GC|SI)\b[\s|]*Non-HRP[\s|]*(?:Mnth|Month|Mth)s?\s?1\b[\s|]*(Increase|Decrease)[\s|]*USD[\s|]*"
    r"([\d.]+)%[\s|]*([\d.]+)%[\s|]*([\d.]+)%[\s|]*([\d.]+)%", re.I)
DATE_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})", re.I)


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path: Path, doc: dict) -> None:
    Path(path).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def pdf_to_text(content: bytes) -> str:
    try:
        from pypdf import PdfReader  # pip install pypdf
        r = PdfReader(io.BytesIO(content))
        return "\n".join((p.extract_text() or "") for p in r.pages)
    except Exception:
        pass
    try:
        import subprocess, tempfile
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(content); f.flush()
            return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return ""


def parse_notice_text(text: str):
    """-> (effective_date_iso|None, {'gold': (cur,new,hrp)|None, 'silver': ...})"""
    head = text.split("As per the normal review")[0] if "As per the normal review" in text else text[:3000]
    dates = []
    for m in DATE_RE.finditer(head):
        try:
            dates.append(date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))))
        except Exception:
            pass
    eff = max(dates).isoformat() if dates else None
    out = {"gold": None, "silver": None}
    flat = re.sub(r"\s+", " ", text)
    for m in ROW.finditer(flat):
        metal = "gold" if m.group(1).upper() == "GC" else "silver"
        if out[metal] is None:
            cur, new = float(m.group(3)), float(m.group(5))
            out[metal] = (cur, new)
    return eff, out


def _fetch_notice(session, n: int, today: date, log):
    """Return ('ok', bytes) / ('missing', None) / ('blocked', None)."""
    saw_block = False
    months = []
    d = today
    for _ in range(2):  # current + previous month folder
        months.append((d.year, d.month))
        d = (d.replace(day=1) - timedelta(days=1))
    for (y, mth) in months:
        for tmpl in (PDF_URL, IA_URL):
            url = tmpl.format(y=y, m=mth, yy=y % 100, n=n)
            try:
                r = session.get(url, timeout=(8, 15), allow_redirects=True)
            except Exception as e:  # network failure
                log(f"    margins: {url} -> {e}")
                saw_block = True
                continue
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                return "ok", r.content, PDF_URL.format(y=y, m=mth, yy=y % 100, n=n)
            if r.status_code in (401, 403, 429):
                saw_block = True
    return ("blocked" if saw_block else "missing"), None, None


def fetch_new_events(session, doc: dict, today: date, log=print, window: int = 14):
    """Scan chadv{yy}-N for N > last_notice_checked. Returns (new_events_by_metal, newest_n, status, note)."""
    last = int(doc["meta"].get("last_notice_checked") or 0)
    found, newest = {"gold": [], "silver": []}, last
    blocked = missing = 0
    for n in range(last + 1, last + 1 + window):
        st, content, url = _fetch_notice(session, n, today, log)
        if st == "blocked":
            blocked += 1
            if newest == last:  # first probe blocked: do not hammer a blocked host
                return found, last, "kept", "CME / Internet Archive unreachable (blocked); kept last margin data"
            break
        if st == "missing":
            missing += 1
            continue
        newest = max(newest, n)
        text = pdf_to_text(content)
        eff, rows = parse_notice_text(text)
        if not eff or not any(rows.values()):
            continue  # notice without gold/silver outright rows
        for metal, row in rows.items():
            if row is None:
                continue
            cur, new = row
            hist = doc[metal]
            if hist and abs(hist[-1]["to_pct"] - new) < 1e-9 and hist[-1]["effective_after_close"] >= eff:
                continue
            if any(e["effective_after_close"] == eff for e in hist):
                continue
            ev = {"effective_after_close": eff, "from_pct": cur, "to_pct": new,
                  "hrp_pct": round(new * HRP_FACTOR, 2), "notice": f"{today.year % 100:02d}-{n}",
                  "source_type": "cme_notice", "url": url or "",
                  "note": "Picked up automatically by scripts/update.py from the CME advisory PDF."}
            if hist and abs(hist[-1]["to_pct"] - cur) > 1e-9:
                ev["note"] += f" Warning: notice 'current' rate {cur}% differs from last recorded {hist[-1]['to_pct']}% (a change may have been missed)."
            found[metal].append(ev)
    status = "ok" if (newest > last or not blocked) else "kept"
    return found, newest, status, (None if status == "ok" else "partial fetch")


def merge(doc: dict, found: dict, newest: int) -> bool:
    changed = False
    for metal in ("gold", "silver"):
        for ev in found.get(metal, []):
            if not any(e["effective_after_close"] == ev["effective_after_close"] for e in doc[metal]):
                doc[metal].append(ev); changed = True
        doc[metal].sort(key=lambda e: e["effective_after_close"])
    if newest != doc["meta"].get("last_notice_checked"):
        doc["meta"]["last_notice_checked"] = newest; changed = True
    return changed


def to_payload(doc: dict, last_price_date: str | None = None) -> dict:
    def steps(evs):
        return [[e["effective_after_close"], e["to_pct"]] for e in evs]
    meta = doc["meta"]
    events = []
    for metal in ("gold", "silver"):
        for e in doc[metal]:
            events.append({"metal": metal, "date": e["effective_after_close"], "from": e.get("from_pct"),
                           "to": e["to_pct"], "hrp": e.get("hrp_pct"), "notice": e["notice"],
                           "url": e.get("url"), "type": e.get("source_type"), "note": e.get("note")})
    events.sort(key=lambda x: (x["date"], x["metal"]), reverse=True)
    latest = {m: (doc[m][-1] if doc[m] else None) for m in ("gold", "silver")}
    return {
        "contracts": meta["contracts"],
        "hrp_factor": meta.get("hrp_factor", HRP_FACTOR),
        "start": meta.get("pct_regime_start"),
        "steps": {"gold": steps(doc["gold"]), "silver": steps(doc["silver"])},
        "events": events,
        "latest": {m: ({"date": v["effective_after_close"], "pct": v["to_pct"], "hrp": v.get("hrp_pct"),
                        "from": v.get("from_pct"), "notice": v["notice"], "type": v.get("source_type")} if v else None)
                   for m, v in latest.items()},
    }
