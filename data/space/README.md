# Space Economy (`/space`)

**The question:** when does orbit become routine infrastructure?

Five tabs. Data at `/api/space/<launches|cost|satellites|industry|ukhk>`. `/api/space/answer` is the routine-infrastructure checklist shown at the top of Launches. `/api/space/layout` (not a tab) shows what the server gets back from each live source (status, type, length, the first 1,200 characters). Read it with Actions → show-json.

## Sources and cadence

| Tab | What | Source | Automated? | Cadence |
|---|---|---|---|---|
| Launches | Orbital and deep-space launch attempts, 1957 on: date, provider (agency code), success | Jonathan McDowell's GCAT `tsv/launch/launch.tsv` (Launch_Code starting `O` or `D`; second letter `S` = success) | yes | GCAT updates about weekly |
| Launches | Provider names and countries | GCAT `tsv/tables/orgs.tsv` (Code → ShortName, StateCode) | yes (fallback names for 10 big providers in `space.py` if it fails) | rarely changes |
| Launches | Payload launch mass to orbit per year, Starlink split | GCAT `tsv/cat/satcat.tsv` (Type starting `P`, Mass, LDate) | yes | weekly |
| Cost to orbit | Cost per kg to LEO by rocket, by first flight | CSIS Aerospace Security estimates (2021 USD), list prices | hand-entered: `cost.csv` (`date,series,value,country,kind,price_musd,leo_kg,source,note`; `kind` is `flown` or `target`) | as published |
| Starlink & satellites | Active payloads by operator, owner and launch year | CelesTrak `pub/satcat.csv` (OPS_STATUS_CODE in `+ P B S X`, OBJECT_TYPE `PAY`, no DECAY_DATE) | yes | daily |
| Starlink & satellites | Starlink subscribers | SpaceX / Starlink announcements | hand-entered: `starlink.csv` | as announced |
| Industry | Global space economy (Space Foundation), government space budgets (OECD), UK space sector income (UK Space Agency), WEF/McKinsey 2035 projection | as cited per row | hand-entered: `economy.csv` | yearly |
| Industry | RKLB, ASTS, IRDM, PL (stocks), UFO and SPY (ETFs), daily closes since 2021 | Nasdaq quote API | yes | daily |
| UK, HK & China | UK launch attempts, spaceport licences, Hong Kong and China milestones | UK Space Agency, CAA, CNSA, CMSA, companies | hand-entered: `milestones.csv` (`date,place,kind,event,outcome,site,source,note`) | as they happen |
| UK, HK & China | China's launches per year by provider; commercial = not CASC | GCAT launch list | yes | weekly |

FRED, Yahoo and Stooq are not used: from Railway they time out, return 429 or are blocked.

**Checked on the server.** `/api/space/layout` from Railway on 2026-10-26: GCAT `launch.tsv` (13.8 MB, launch code column `LaunchCode`), `orgs.tsv` (0.7 MB) and `satcat.tsv` (19.3 MB), CelesTrak `satcat.csv` (6.8 MB) and the Nasdaq API (stocks and ETF) all answered 200 with the layouts the parsers expect, and every tab drew from live data in the live-check run. Later that day CelesTrak answered 403 to a repeat download (it blocks clients that fetch the same file again within a few hours), so GCAT and CelesTrak files are downloaded at most once every 20 hours: a younger disk snapshot is used as it is, even after a redeploy, and `/layout` no longer probes CelesTrak. The parsers look columns up by name, ignoring case, and read only the columns they use. If a tab says "not available", open `/api/space/layout` and compare the header line with `parse_tsv` / `parse_celestrak` in `app/topics/space.py`.

## Hand-entered rows: `checked` or `verify`

**`milestones.csv` was checked on 9 Nov 2026.** Each row cites a page that was opened and states the date (Wikipedia, SpaceNews, gov.uk); its note says `checked 2026-11-09`. That check corrected four dates (the Falcon 9 landing, the SaxaVord licence, the HK payload specialist month) and two descriptions (Mengtian completing Tiangong, the Golden Bauhinia launch). It also added 2025–26 milestones. The last `verify` row, PolyU's sampling system on Chang'e 6, was cleared on 13 Nov 2026 from PolyU's own media release (7 Jun 2024): its date moved from the 25 Jun return to 3 Jun, when the system collected and sealed the samples. Rows added later should cite their page and say `checked <date>`.

**`cost.csv`: the eight CSIS per-kg rows were checked on 3 Dec 2026** against the CSIS dataset (2021 USD; the CSIS page only draws it as a chart, so the values were read from its Our World in Data export). Four were wrong: Space Shuttle 65,400 (was 54,500), Ariane 5 10,200 (was 9,100), Atlas V 8,100 (was 13,000), Delta IV Heavy 11,600 (was 14,000); Electron 23,100 (was 23,000) now cites CSIS too. The price and capacity columns of Falcon 9, Falcon Heavy and Electron are list figures, not re-checked. Ariane 6 and the Starship goal are not in the CSIS set; they were checked on 4 Dec 2026. Ariane 6 is now 9,300 (was 8,000): the €82.07m ESA paid for the Sentinel-1D launch on an Ariane 62 (Nov 2025, ESA's contract disclosure, about $96m) over the 10.3 t to LEO on ESA's Ariane 6 page, a nominal price. The Starship goal stands at $100/kg: Musk's "less than $10 million" a launch (Feb 2022) for over 100 t; its 2030 date only places the point. `cost.csv` has no `verify` rows left.

**`starlink.csv`: all ten rows were checked on 3 Dec 2026** against the dated Starlink, SpaceX or Musk post each cites (via the news report that quotes it, or the 2024 progress report). Every value stood; seven dates moved to the day of the post: 69,420 to 25 Jun 2021 (simultaneously active users, not subscribers), 2M to 23 Sep 2023, 3M to 20 May 2024, 4M to 26 Sep 2024, 6M to 10 Jun 2025, 7M to 27 Aug 2025 and 8M to 5 Nov 2025. The Feb 2022 250k figure is user terminals, per Musk's post. Milestones after 8M are not entered yet.

**`economy.csv`: the eleven Space Foundation global totals (2014–2024) were checked on 4 Dec 2026** against the Space Foundation release for each year's Space Report. Each year now shows the latest total the Space Foundation published, so the line is one vintage: four years were later revised and changed here, 2014 to 329 (first 330), 2019 to 428 (first 423.8), 2021 to 505 (first 469) and 2022 to 531 (first 546). The other seven stand as entered. 2020 and 2023 have no restated total, though the next year's growth rate implies about 430 and 569. No release mentions a 2017 method change, so that note was dropped. Each note gives the first figure and its release.

**`economy.csv`: the UK Space Agency income rows were checked on 4 Dec 2026** against the Size and Health reports on gov.uk. The four entered values were each edition's headline in its own year's prices (2016/17 £14.8bn, 2018/19 £16.4bn, 2020/21 £17.5bn, 2021/22 £18.9bn), all correct as headlines but on four different price bases, so the line overstated growth. They now come from one table, the Size and Health 2024 report (published 16 Jul 2025), in constant 2022/23 prices: 18.7, 19.9, 20.6, 20.4, and the new 2022/23 point 18.6 (down 8.9% in real terms, including a £418m reassessment of space-related revenue). The series name says `2022/23 prices`. Each note gives the old headline.

**`economy.csv`: the last two rows were checked on 5 Dec 2026.** The OECD government budget point is now 75 (was 103): The Space Economy in Figures (Dec 2023, p.15) says OECD government space budgets reached an estimated USD 75 billion in 2022, 0.1% of OECD GDP; it gives no worldwide total, so the series now says `OECD countries`. The WEF/McKinsey 2035 projection stands at $1.8 trillion (WEF release, 8 Apr 2024), up from $630 billion in 2023 on a wider definition than the Space Foundation total, so it is shown as a lone point. `economy.csv` has no `verify` rows left.

Add a row to `milestones.csv` with `kind=launch`, `place=UK` and `site=SaxaVord` (or another UK site) when a UK vertical launch happens: the UK checklist row and the "days since" reading follow from it.

## The routine-infrastructure checklist

| Sign | Threshold | From |
|---|---|---|
| A launch a day worldwide | 365+ orbital attempts in the last 12 months | GCAT |
| Cheap access | cheapest flown cost under $1,000/kg | `cost.csv` |
| More than one supplier | the biggest provider besides SpaceX flies 52+ a year | GCAT |
| A fleet people rely on | 10,000+ active satellites | CelesTrak |
| Mass-market service | 10 million+ Starlink subscribers | `starlink.csv` |
| UK launch from home | at least one successful orbital launch from UK soil | `milestones.csv` |

## READINGS: what +1 and −1 mean

+1 means faster growth or cheaper access, −1 the opposite, 0 neither. Each reading is computed from the cached tab data only.

| Tab | Key | Reading | +1 | −1 |
|---|---|---|---|---|
| launches | `orbital_12m` | orbital launch attempts, last 12 months | up more than 5% on the 12 months before | down more than 5% |
| launches | `china_12m` | China's launches, last 12 months | up more than 5% | down more than 5% |
| launches | `non_spacex_12m` | launches by everyone but SpaceX, last 12 months | up more than 5% | down more than 5% |
| launches | `mass` | payload tonnes to orbit, last full year | up more than 10% on the year before | down more than 5% |
| launches | `routine` | checklist signs met | more than half met | never |
| cost | `cost_frontier` | cheapest flown $/kg among rockets first flown in the last 10 years | 20% cheaper than the best older rocket | more than 5% dearer |
| cost | `cost_10y` | change in the cheapest flown $/kg over 10 years | at least 25% cheaper | dearer |
| satellites | `active` | active satellites (value); lean from those launched in the last 12 months vs the 12 before | 5% more | 5% fewer |
| satellites | `starlink_share` | Starlink share of active satellites | below half | never (concentration is not a lean against growth) |
| satellites | `starlink_subs` | Starlink subscribers | up more than 50% on a year earlier (interpolated) | under 20% |
| industry | `economy` | global space economy, latest year | up more than 5% | shrank |
| industry | `stocks_vs_spy` | equal-weight 1-year return of RKLB, ASTS, IRDM, PL minus SPY's | beat by 5 points | lagged by 5 |
| industry | `ufo_200d` | UFO ETF vs its 200-day average | more than 2% above | more than 2% below |
| ukhk | `uk_last_attempt` | days since the last UK orbital attempt | an attempt in the last year | never |
| ukhk | `china_commercial` | China's non-CASC launches, last full year | up more than 10% | down more than 5% |

## SIGNALS: the approved watch points

`SIGNALS()` in `app/topics/space.py` returns the five signals the owner approved on 3 Nov 2026 (`data/signals/watchlist.json`), read from the cached tab data only. A row is left out while its tab has nothing cached.

| Key | Value | Crossed when |
|---|---|---|
| `launches_12m` | orbital launch attempts in the last 12 months (GCAT); the note gives China's | world above 300, or China above 100 |
| `cost_per_kg` | cheapest flown cost per kg to LEO (`cost.csv`, flown rows only) | below $1,000 |
| `starlink_subs` | Starlink subscribers, millions (`starlink.csv`) | 10m or more |
| `active_sats` | active satellites (CelesTrak) | 15,000 or more |
| `uk_launch` | successful orbital launches from UK soil (`milestones.csv`, kind `launch` at a UK site) | the first success |

## Notes on the data

- **Country is the provider's**, from GCAT's organisation state code: Rocket Lab's New Zealand launches count for the US, Arianespace's Kourou launches for Europe. Europe is France, Germany, Italy and the ESA/EU codes.
- **Commercial China** is every Chinese provider whose name is not CASC, CALT, SAST or the PLA; GCAT's codes for the state firms may need adding to that list.
- **Active satellites counted by launch date** is a lower bound on the fleet at each past date, as satellites since retired are not counted.
- **Cost per kg** mixes CSIS's inflation-adjusted estimates with nominal list prices; it shows the order of magnitude, not a price index.
- **No Hong Kong or China space stocks** are on the Nasdaq API.

## Requests for shared code

- `PROBE_URLS` in `app/topics/__init__.py` could add `https://planet4589.org/space/gcat/tsv/launch/launch.tsv` and `https://celestrak.org/pub/satcat.csv`, so `/api/probe` checks them with the other sources. `/api/space/layout` covers it for now.
