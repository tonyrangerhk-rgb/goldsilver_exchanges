# Sources — Gold & Silver Exchanges Dashboard

Compiled: 2026-11-24 13:42 HKT (Asia/Hong_Kong, UTC+8).
Every figure on the dashboard comes from a file fetched on this date. Nothing is invented.

## 1. World Gold Council / LBMA gold prices and SGE benchmark
- **url:** https://fsapi.gold.org/api/goldprice/v13/chart/main?period=10y
- **page:** https://www.gold.org/goldhub/data/gold-prices
- **accessed:** 2026-11-24
- **series:** LBMA Gold Price AM/PM in USD, GBP, EUR; SGE AM/PM in CNY per gram; 10-year and 3-year windows, as-of 2026-11-23
- **notes:** WGC redistributes the LBMA Gold Price (administered auction, formerly the London PM fix). SGE series are the Shanghai Gold Exchange AM/PM benchmarks in Chinese yuan per gram, not USD/oz. The 10-year 'main' feed is a lower-frequency sample (about 40 observations per year) starting 2016-11-23; the 3-year feed is denser. Daily COMEX futures (below) are used where a full daily path is needed. Licensed full daily LBMA history was not available as a free download.

## 2. Yahoo Finance chart API — COMEX front-month gold and silver futures
- **url:** https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1d&range=10y
- **url_silver:** https://query1.finance.yahoo.com/v8/finance/chart/SI=F?interval=1d&range=10y
- **accessed:** 2026-11-24
- **series:** GC=F and SI=F daily OHLC and volume, plus last trade at fetch time
- **notes:** These are COMEX futures, not the LBMA Gold or Silver Price. GC=F was quoted as 'Gold Dec 26' and SI=F as 'Silver Dec 26' at fetch time. The 24 Nov 2026 print is an in-progress session last trade (fetched about 13:23 HKT), not the official daily settlement. Volume on that date is therefore a partial session. Used for daily silver (no free LBMA silver history was obtained), COMEX volume, and a long daily gold path to sit beside macro drivers.

## 3. US Treasury 10-year CMT (source of FRED DGS10)
- **url:** https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve
- **accessed:** 2026-11-24
- **series:** Daily Treasury par yield curve, 10 Yr column, 2020–2026
- **notes:** FRED fredgraph.csv timed out from this environment; official Treasury CSV used instead. This is the underlying series for FRED DGS10.

## 4. US Treasury 10-year real yield / TIPS (source of FRED DFII10)
- **url:** https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve
- **accessed:** 2026-11-24
- **series:** Daily Treasury real yield curve, 10 YR column, 2020–2026
- **notes:** Official Treasury CSV used because FRED downloads were unreachable. This is the underlying series for FRED DFII10. The 10-year real yield is typically the most closely watched macro driver for gold.

## 5. 10-year breakeven inflation (constructed)
- **url:** https://home.treasury.gov/resource-center/data-chart-center/interest-rates/
- **accessed:** 2026-11-24
- **series:** Treasury 10-year CMT minus Treasury 10-year real yield, daily
- **notes:** Constructed from the two official Treasury curves above. This is the same concept as FRED T10YIE but is not the FRED series file (which could not be downloaded).

## 6. NY Fed Effective Federal Funds Rate (EFFR)
- **url:** https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate=2018-01-01&endDate=2026-11-24
- **accessed:** 2026-11-24
- **series:** EFFR percentRate, daily
- **notes:** Used instead of FRED DFF (Board effective federal funds rate). EFFR is the official New York Fed volume-weighted median; it tracks DFF very closely but is not the same series identifier.

## 7. EIA Cushing WTI spot (source of FRED DCOILWTICO)
- **url:** https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls
- **accessed:** 2026-11-24
- **series:** Cushing, OK WTI Spot Price FOB, dollars per barrel, daily
- **notes:** Official EIA Excel file. This is the source series for FRED DCOILWTICO.

## 8. Fed H.10 Nominal Broad Dollar Index (goods and services)
- **url:** https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip
- **accessed:** 2026-11-24
- **series:** JRXWTFB_N.B, daily, Index Jan 2006=100 (FRED DTWEXBGS equivalent)
- **notes:** This is the Federal Reserve Board Nominal Broad Dollar Index (goods and services), not the ICE U.S. Dollar Index (DXY). The XML unit tag still says 1997 in places, but the series begins at 101.4 on 2006-01-02 and the 2026-11-13 value of 122.6503 matches FRED DTWEXBGS (Index Jan 2006=100). Holiday sentinels of -9999 were dropped.

## 9. Fed H.10 China / Yuan Renminbi (CNY per USD)
- **url:** https://www.federalreserve.gov/releases/h10/data/FRB_h10_xml.zip
- **accessed:** 2026-11-24
- **series:** RXI_N.B.CH, daily, currency units per US dollar
- **notes:** Used only to express the SGE gold benchmark (CNY/gram) in USD per troy ounce. Rate is CNY per USD.

## 10. BLS CPI-U seasonally adjusted (CUSR0000SA0, FRED CPIAUCSL equivalent)
- **url:** https://api.bls.gov/publicAPI/v2/timeseries/data/CUSR0000SA0?startyear=2018&endyear=2026
- **accessed:** 2026-11-24
- **series:** Monthly SA CPI-U index, Jan 2018–Oct 2026
- **notes:** Official BLS Public API. CUSR0000SA0 is the same concept as FRED CPIAUCSL. Year-over-year change is computed from this official index, not downloaded as a separate series.

## 11. LBMA London Vault Holdings (monthly)
- **url:** https://cdn.lbma.org.uk/downloads/LBMA-London-Vault-Holdings-Data-October-2026.xlsx
- **page:** https://www.lbma.org.uk/prices-and-data/london-vault-data
- **accessed:** 2026-11-24
- **series:** Month-end gold and silver holdings, thousand troy ounces, Jul 2016–Oct 2026
- **notes:** Gold includes commercial vaults inside the M25 and Bank of England gold. Silver is commercial vaults only (BoE does not hold silver). Published about one month in arrears. November 2026 file was not yet available (CDN 403). Figures are not COMEX or SHFE inventories and must not be added together.

## 12. LBMA Clearing Data (monthly daily averages)
- **url:** https://cdn.lbma.org.uk/downloads/LBMA-Clearing-Data-September-2026.xlsx
- **page:** https://www.lbma.org.uk/prices-and-data/clearing-data
- **accessed:** 2026-11-24
- **series:** Daily-average ounces, US$ value and number of transfers, gold and silver, Oct 1996–Sep 2026
- **notes:** OTC wholesale clearing among LPMCL members — not futures volume and not physical 'deliveries' in the COMEX/SHFE sense. Includes book transfers, physical shipments by clearers, and transfers over BoE accounts. Excludes allocations against unallocated accounts. October and November 2026 files were not yet published (CDN 403). Implied average prices are value ÷ ounces, computed from the official columns, and are a monthly average — not the LBMA Gold/Silver Price.

## 13. SHFE weekly warehouse stocks (AU / AG)
- **url:** https://www.shfe.com.cn/reports/tradedata/dailyandweeklydata/?query_params=weeklystock
- **accessed:** 2026-11-24
- **series:** On-warrant stocks, kilograms, weekly Fridays 2026 (available weeks)
- **notes:** Gold is published as a single on-warrant total (no warehouse breakdown in the English weekly report). Silver is listed by warehouse (Shanghai and Guangdong in recent weeks). Units are kilograms. These are SHFE futures delivery warehouse warrants, not SGE inventory and not London or COMEX stocks. Some holiday weeks return 404 and are omitted.

## 14. COMEX Daily Metal Stocks (Gold / Silver) via Internet Archive
- **url:** https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls
- **url_silver:** https://www.cmegroup.com/delivery_reports/Silver_stocks.xls
- **archive:** https://web.archive.org/web/*/https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls
- **accessed:** 2026-11-24
- **series:** Registered, pledged, eligible and combined stocks by depository, troy ounces
- **notes:** cmegroup.com returned HTTP 403 to this environment. Files were retrieved from Internet Archive snapshots of the official CME daily Excel reports. Report Date and Activity Date are those printed on each file. Combined total includes registered, pledged and eligible stocks for both the standard Gold (GC) contract and the Gold Enhanced Delivery (4GC) contract where that note appears. Registered metal is eligible and in position for delivery against futures; eligible metal is in a licensed depository but not registered for delivery. These figures are not London vault holdings or SHFE warrants. CME does not publish a long official history; the time series here is only the archived snapshots we could fetch. To refresh, drop a newly downloaded official .xls into gsx-data/raw/.

## 15. CFTC Disaggregated Commitments of Traders, COMEX gold
- **url:** https://publicreporting.cftc.gov/resource/72hh-3qpy.json
- **page:** https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm
- **accessed:** 2026-11-24
- **series:** Futures-only, contract market code 088691, weekly
- **notes:** Positioning (open interest by trader category), not volume and not deliveries. Managed money is typically hedge funds / CTAs; producer/merchant is typically commercials hedging physical exposure. Figures are number of futures contracts (COMEX gold is 100 troy oz; silver is 5,000 troy oz).

## 16. CFTC Disaggregated Commitments of Traders, COMEX silver
- **url:** https://publicreporting.cftc.gov/resource/72hh-3qpy.json
- **page:** https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm
- **accessed:** 2026-11-24
- **series:** Futures-only, contract market code 084691, weekly
- **notes:** Positioning (open interest by trader category), not volume and not deliveries. Managed money is typically hedge funds / CTAs; producer/merchant is typically commercials hedging physical exposure. Figures are number of futures contracts (COMEX gold is 100 troy oz; silver is 5,000 troy oz).

## Official URLs the user can drop in later

If CME is reachable from a browser, save these into `gsx-data/raw/` and rebuild:

- https://www.cmegroup.com/delivery_reports/Gold_Stocks.xls
- https://www.cmegroup.com/delivery_reports/Silver_stocks.xls
- https://www.cmegroup.com/solutions/clearing/operations-and-deliveries/nymex-delivery-notices.html
- https://www.cmegroup.com/market-data/volume-open-interest.html

LBMA monthly updates (usually published on the fifth business day):

- https://www.lbma.org.uk/prices-and-data/london-vault-data
- https://www.lbma.org.uk/prices-and-data/clearing-data

SHFE weekly stocks (Friday dates):

- https://www.shfe.com.cn/data/tradedata/future/stockdata/weeklystock_YYYYMMDD/EN/all.html

## Unit conventions

- 1 troy ounce = 31.1034768 grams.
- 1 kilogram = 32.15074657 troy ounces.
- 1 metric tonne = 32150.74656863 troy ounces.
- COMEX reports stocks in troy ounces.
- LBMA vault files are in thousand troy ounces.
- SHFE warehouse stocks are in kilograms (on warrant).
- SGE gold benchmarks in the WGC feed are in CNY per gram.
- Do not add inventories across venues.

## Implied gold and silver lease rate (calculated — not an official index)
- **url:** https://query1.finance.yahoo.com/v8/finance/chart/SIZ26.CMX (and the other listed COMEX contract months: silver SI H/K/N/U/Z, gold GC G/J/M/Q/V/Z)
- **accessed:** daily by `scripts/update.py` (`scripts/lease.py`)
- **series:** daily closes of consecutive COMEX contract months, combined with the NY Fed EFFR (source 6)
- **method:** implied lease (% per year) = EFFR − ((far ÷ near)^(365 ÷ days between expiries) − 1) × 100, using the two nearest contract months whose first-notice date is still ahead, and only on days when the near contract is ≤ 200 days from expiry. First-notice and last-trade dates are approximated from the calendar (last business day of the prior month; third-last business day of the delivery month).
- **history:** past days are kept in `data/history/lease/lease_points.json` and never rewritten (only the latest three dates may be revised), because Yahoo only serves some contract months after they expire. The series rolls to the next pair (for example silver Z26/H27 → H27/K27) after first notice, so it can step at each roll.
- **notes:** This is a **proxy**. It is not Bloomberg's .SILVER G / .GOLD G index, not LBMA GOFO (discontinued 30 Jan 2015) or SIFO (2012), and not Monetary Metals' rate; none of those has a free machine-readable feed (Monetary Metals publishes chart images only). Level and moves can differ from the quoted index, and the latest day is revised if the session has not closed. EFFR stands in for true borrowing cost; storage and margin are ignored.

## CME COMEX gold (GC) and silver (SI) margin requirements — `data/history/margins/margins.json`
- **url:** https://www.cmegroup.com/notices/clearing/ — CME Clearing advisories "Performance Bond Requirements" (PDF pattern `https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2026/MM/chadv26-NNN.pdf`)
- **compiled:** 2026-11-28 from the advisory PDFs below (read with the web fetch tool; cmegroup.com returns HTTP 403 to scripted requests from this box)
- **series:** initial margin = maintenance margin, **% of contract value**, COMEX 100 oz Gold (GC) and COMEX 5,000 oz Silver (SI), outright, month 1, **non-HRP** accounts. HRP (heightened risk profile) accounts pay 110% of the non-HRP rate (shown as `hrp_pct`).
- **coverage:** 2026-01-13 → 2026-11-24. CME began setting gold/silver margins as % of notional on 2026-01-13 (advisory 26-019); before that margins were fixed USD amounts (on 2026-01-12: GC USD 24,000, SI USD 32,500 non-HRP) and are not charted.
- **dates:** each date is the day the advisory says the rate takes effect "after the close of business"; the new rate applies from the next trading session.
- **gold changes (8):** 13 Jan 5% (26-019) · 30 Jan 6% (26-038) · 2 Feb 8% (26-041) · 6 Feb 9% (26-057) · 6 Mar 7% (26-095) · 24 Apr 6% (26-157) · 29 May 5% (26-198) · 24 Nov 6% (26-389*)
- **silver changes (9):** 13 Jan 9% (26-019) · 28 Jan 11% (26-035) · 2 Feb 15% (26-041) · 6 Feb 18% (26-057) · 6 Mar 14% (26-095) · 24 Apr 11% (26-157) · 29 May 10% (26-198) · 9 Oct 8% (26-336) · 24 Nov 9% (26-389*)
- **\*26-389 (issued 2026-11-23, effective after the 2026-11-24 close):** the CME page https://www.cmegroup.com/notices/clearing/2026/11/26-389.html confirms the advisory and effective date, but its PDF could not be retrieved. The 5%→6% (gold) and 8%→9% (silver) values are from news citing the notice (Goldreporter, Invezz, Kettner Edelmetalle, Aktiencheck, Finin2min); HRP 6.6% / 9.9% from Finin2min. A widely shared X post quoting silver "8%→9.9%" mixes the standard rate (9%) with the HRP rate (9.9%).
- **other advisories checked, no gold/silver change:** 26-209, 26-223, 26-266, 26-271, 26-303, 26-326, 26-372.
- **implied USD per contract (chart 2):** margin % × contract size × the day's COMEX front-month close (source 2). Calculated, not published by CME.
- **automatic update:** `scripts/margins.py` (called from `scripts/update.py`) scans for new `chadv26-NNN.pdf` advisories after `last_notice_checked` (CME first, then Internet Archive) and reads the GC/SI "Non-HRP Mnth1" row. If CME blocks the request, the last data is kept (status `kept` in `fetch_status`) and the change must be added to `margins.json` by hand.

## Monthly global vault stock table (pmbug-style) — `scripts/vaults.py`, `data/history/vault/`, `data/history/sge/`
Built daily by `scripts/update.py` (`fetch_vaults()` then `vaults.build_payload()` in `pack_slim`) into `data.json → vault_stock`. All figures in metric tonnes (1 t = 32,150.7466 troy oz).

**Months shown:** "this month" = the latest LBMA vault-holdings month (source 11); "last month" = the month before. A month's value for each series is the **last reading inside that month**. For "this month" only, if a series has no reading inside the month, the first reading within 12 days after month-end is used and flagged `approx` (shown with "≈"). Once a month is more than 7 days past its end, each series' value is frozen in `data/history/vault/monthly.json` and never rewritten.

**Series and sources**
- **LBMA (London vaults):** LBMA London Vault Holdings month-end figure (source 11). Gold includes gold held by the Bank of England for central banks (not split out in the file).
- **ETF bar lists (fine troy oz per vault, as at the date on page 1):** J.P. Morgan "Bullion Weightlist" PDFs at `https://emea-markets.jpmorgan.com/metalicsWebAppJanus/publicUnauthenticated/` —
  `BONY_SLV.pdf` (iShares Silver Trust, London + New York), `SSLNBARLIST.pdf` (iShares Physical Silver ETC, London), `SPDR_GOLD_TRUST_JPM_BARLIST.pdf` (SPDR Gold Shares JPM account, London + New York), `BONY_IAU.pdf` (iShares Gold Trust, London + New York), `SGLNBARLIST.pdf` (iShares Physical Gold ETC, London); and GLD's HSBC account `https://api.spdrgoldshares.com/api/v1/barlist?underlying=gld` (PDF; London). The vault totals and fine ounces are read from page 1. Bar lists only show the current day, so each new date is appended to `data/history/vault/snapshots.json` (`{series: {date: toz}}`) and existing dates are never overwritten. History therefore starts 2026-12-09/10; Oct 2026 ETF cells are "—", and Nov 2026 uses the 9–10 Dec readings (approx).
- **ETFs (LBMA vaults)** = SLV London + SSLN (silver); GLD JPM London + GLD HSBC London + IAU London + SGLN (gold). This is a **lower bound**: other London-vaulted products (abrdn, WisdomTree, Invesco, Xtrackers, Amundi, etc.) had no reachable machine-readable file.
- **LBMA free float / LBMA ex-ETFs** = LBMA − ETFs (an upper bound, since ETFs are under-counted; for gold it also contains central-bank gold).
- **COMEX** = registered + eligible from CME Daily Metal Stocks (source 14), using the **activity date** (not the report date); last activity date in the month.
- **SLV New York / GLD + IAU New York** = New York vault totals from the same bar lists. **COMEX − SLV** and **COMEX − GLD/IAU NY** subtract them from COMEX (assumes these bars sit in COMEX-approved vaults and are counted as eligible — the same assumption as pmbug's COMEX−SLV row; not officially confirmed, especially for gold).
- **SHFE** = weekly warehouse warrants (source 13), kilograms ÷ 1,000.
- **SGE (silver only)** = Shanghai Gold Exchange weekly market report (行情周報) at `https://www.sge.com.cn/sjzx/hqzb`; each report page links a PDF whose table 「上海黄金交易所指定仓库库存周报」 gives silver 上周库存 / 本周增减 / 本周库存 in kilograms. The week-end date comes from 「YYYY年第N期」 plus 「M月D日-M月D日」; the previous week's stock is stored under the date 7 days earlier. Stored in `data/history/sge/sge_silver_weekly.json`; processed report IDs are remembered so later runs only download new reports (the SGE site is slow and is retried 3 times). The report has no gold warehouse figure.
- **SHFE + SGE** = sum of the two silver rows (their own week-end dates).

**Rows not shown ("—")**
- **PSLV / PHYS (Sprott):** sprott.com returns HTTP 403 (Cloudflare challenge) to scripts; no archived copy. Metal is at the Royal Canadian Mint anyway.
- **MCX (India):** mcxindia.com returns HTTP 403; no free vault-stock file found.
- **SGE gold:** not in the weekly report.

**Known differences from pmbug's table (Nov 2026 silver):** LBMA matches (27,992 t). COMEX: we use 27 Nov activity (9,984.5 t) because the 30 Nov activity report (published 1 Dec) is not in our COMEX history; pmbug shows 9,936.7 t. ETFs: we count SLV + SSLN only (≈15,188 t) vs pmbug's ≈22,268 t from all London ETFs, so our free float is much higher (≈12,804 t vs 5,724 t). SHFE + SGE: 1,987.4 t (week to 27 Nov) vs pmbug 1,999.4 t (Oct: 2,225.15 vs 2,225.12). PSLV and MCX are not available.
