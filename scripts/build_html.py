#!/usr/bin/env python3
"""Assemble a standalone index.html with embedded data (works on file:// and GitHub Pages)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(data: dict | None = None) -> str:
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    body = (ROOT / "web" / "body.html").read_text(encoding="utf-8")
    i18n = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    if data is None:
        data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"""<!DOCTYPE html>
<html lang="zh-HK">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>黃金白銀交易所觀察 — 上海、香港、LBMA、COMEX</title>
<meta name="description" content="Gold and silver inventories, futures, options and price drivers across SHFE, SGE, HKEX, CGSE, LBMA and COMEX.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&family=Noto+Sans+TC:wght@400;500;600;700&display=swap">
<style>
{css}
</style>
</head>
<body>
{body}
<script>
const EMBEDDED_DATA = {payload};
let DATA = EMBEDDED_DATA;
{i18n}
{app}
(function boot(){{
  function start(){{
    if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }}
  if(location.protocol==='file:'){{ start(); return; }}
  fetch('data.json', {{cache:'no-store'}}).then(function(r){{
    if(!r.ok) throw new Error('no data.json');
    return r.json();
  }}).then(function(d){{
    if(d && d.meta) DATA = d;
  }}).catch(function(){{}}).finally(start);
}})();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--output", type=Path, default=ROOT / "index.html")
    args = ap.parse_args()
    html = build()
    args.output.write_text(html, encoding="utf-8")
    print("wrote", args.output, "bytes", args.output.stat().st_size)


if __name__ == "__main__":
    main()
