# Gold & Silver Exchanges Dashboard

中文 / English

**倉庫 / Repository:** [github.com/tonyrangerhk-rgb/goldsilver_exchanges](https://github.com/tonyrangerhk-rgb/goldsilver_exchanges)

**網頁 / GitHub Pages:** [https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/](https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/)

一份免費、可本機開啟亦可放上 GitHub Pages 的黃金白銀市場結構儀表板，涵蓋上海（上期所 SHFE、上海黃金交易所 SGE）、香港（港交所 HKEX、金銀業貿易場 CGSE）、LBMA（倫敦金銀批發市場，唔係期貨交易所）同 COMEX（紐約商品交易所）。頁面預設中文（香港用語），可用右上角掣切換 English；選擇會記喺瀏覽器。

A free, offline-friendly gold and silver market-structure dashboard covering Shanghai (SHFE, SGE), Hong Kong (HKEX, CGSE), LBMA (London’s OTC wholesale bullion market — not a futures exchange) and COMEX. The UI defaults to Traditional Chinese (Hong Kong) and can be switched to English; the choice is remembered locally.

每個數字都來自已下載嘅公開檔案，唔會估數。唔同市場嘅庫存定義唔同，**唔可以加埋當全球存貨**。

Every figure comes from a public file that was actually downloaded. Inventories use different definitions and **must not be added into a global stock**.

## 每日更新會唔會消耗對話機械人額度？ / Will daily updates use bot quota?

**唔會。** 推上 GitHub 之後，每日更新係由 **GitHub Actions** 喺香港時間約 09:30（01:30 UTC）自動跑 `scripts/update.py`：下載公開數據、如有變更就提交並推送。過程唔經聊天機械人，亦唔會消耗對話或機械人額度。你亦可以喺 Actions 頁手動按 “Run workflow”。

**No.** After you push this repository to GitHub, the daily refresh is performed by **GitHub Actions** at about 09:30 Hong Kong time (01:30 UTC). It runs `scripts/update.py`, and commits and pushes only if the data changed. That job does not go through the chat bot and does not use conversation or bot quota. You can also run it by hand from the Actions tab.

## 發布到 GitHub Pages / Publishing

`index.html` 放在倉庫根目錄。首次推送之後，請到倉庫 **Settings → Pages**：Source 選 **Deploy from a branch**，Branch 選 `main`，資料夾選 `/ (root)`，儲存。幾分鐘後就可以打開 [https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/](https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/)。同時確認 Actions 已開啟，先至每日工作流程可以寫入新數據。

`index.html` sits at the repository root. After the first push, open **Settings → Pages**, set Source to **Deploy from a branch**, branch `main`, folder `/ (root)`, and save. The site will be at [https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/](https://tonyrangerhk-rgb.github.io/goldsilver_exchanges/). Leave Actions enabled so the daily workflow can commit updates.

## 本機使用 / Local use

打開 `index.html` 即可（資料已嵌在檔案裡，`file://` 也可用）。如果用網頁伺服器或 GitHub Pages 打開，頁面亦會嘗試讀取同資料夾的 `data.json`。

Open `index.html` (data is embedded, so `file://` works). On GitHub Pages or any web server the page will also try to load `data.json` from the same folder.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/update.py          # fetch + rebuild if anything changed
python scripts/build_html.py      # rebuild the page from the current data.json
```

If a source fails, the previous values for that series are kept. The script never wipes the dataset. Daily COMEX snapshots are archived under `data/history/comex/`. The live CME site often returns HTTP 403 from datacentres; the updater tries it first, then falls back to the Internet Archive.

## 主要來源 / Main sources

Automatically refreshed when the daily job can download them:

- World Gold Council (LBMA Gold Price, SGE gold benchmark)
- Yahoo Finance chart API (COMEX GC=F / SI=F, a volume proxy)
- US Treasury (10-year nominal and TIPS yields; breakeven is constructed from those two)
- New York Fed EFFR, EIA WTI, Fed H.10 dollar and CNY, BLS CPI
- LBMA vault and clearing workbooks (when a newer monthly file is published)
- SHFE weekly warehouse reports
- COMEX Daily Metal Stocks (live CME or Internet Archive; history accumulates)
- CFTC Commitments of Traders (futures-only)
- CME COMEX gold / silver margin requirements (% of contract value, from CME clearing advisories, from 2026-01-13): history in `data/history/margins/margins.json`; `scripts/margins.py` looks for new advisories daily but CME often blocks scripts, in which case the last data is kept and new changes are added to that file by hand
- Implied gold / silver lease rate: calculated from COMEX contract-month calendar spreads (Yahoo chart API) minus EFFR; a proxy, **not** the Bloomberg .SILVER G / .GOLD G index. See `scripts/lease.py`; daily values accumulate in `data/history/lease/lease_points.json`

Left as labelled gaps (no reliable free automatic series in this pipeline): the official lease-rate indices (Bloomberg .SILVER G / .GOLD G, LBMA GOFO/SIFO), official CME volume/delivery-notice files, a free official daily LBMA Silver Price history, SGE inventory and volume, HKEX and CGSE time series, options volume and put/call, and SHFE futures volume/open interest.

This page is not investment advice.
