# Zippto Night Owl

[Open the live Streamlit dashboard](https://zippto-night-owl-naveen.streamlit.app/)

**Keep the ₹25 delivery fee. Test a smaller overnight footprint.** Across 29,343 night deliveries in four cities, Zippto lost ₹631,513 in contribution. Customers ordered more often with free delivery, but the additional volume did not cover the lost fees.

[Read the nine-page report and CFO memo](output/pdf/night-owl.pdf) · [Check all 12 answers with SQL](results/answers.md) · [Open the data model](sql/model.sql) · [Review the experiment](analysis.py)

| Launch window · 28 Sep to 22 Nov 2026 | Night | Day |
|---|---:|---:|
| Delivered orders | 29,343 | 144,383 |
| GMV | ₹13,940,154.26 | ₹83,063,651.18 |
| Average order | ₹475.08 | ₹575.30 |
| On time | 80.31% | 66.58% |
| Contribution per order | −₹21.52 | ₹97.17 |
| Refunds as % of GMV | 2.72% | 1.81% |

## Decision

A night delivery contributes ₹48.71 before fixed costs. Each enabled store needs 47.2 orders a night at the current mix and averages 32.7. Hyderabad has the largest loss per delivery, while Gurugram has the largest total loss.

- **Bengaluru** is close to break-even today. At the control group's paid-fee economics, the projected eight-week contribution is +₹75,430.
- **Mumbai** is borderline under the same projection. Test a smaller night footprint and track service quality.
- **Gurugram and Hyderabad** account for 83.8% of the loss. Hold expansion and test whether consolidating stores preserves demand.

The [city scenario](results/full_fee.csv) scales control variable contribution per assigned user to the city's entire assignment base and deducts all scheduled nights. Ranges use the standard error of the control mean multiplied by city population. They exclude changes in capacity, congestion or customer mix. The fee experiment cannot establish the causal effect of opening at night.

## Run the dashboard

The dashboard reads checked-in results and needs no credentials, raw CSVs, external APIs or database server. Python 3.12 or 3.14 is recommended. From the repository root, in a virtual environment, run

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Use **Overview** to filter by city, hour band, week and assignment. A city selection reveals individual stores. Choose a store in the drill-down, split it by hour or date, and download the table. The cards describe the four top filters. Store selection affects the drill-down only. Repeat uses customers with at least two deliveries divided by buyers in the same slice. Week filters recalculate repeat from scratch.

**Unit economics** traces the cost build and includes a volume simulator. **Fee experiment** shows the intent-to-treat comparison and day spillover. **Outlook** explains the four-week forecast. **Ask the data** parses a limited set of local queries such as “night AOV by city”, “Mumbai break-even”, “night lift” or “Q12”. Each query starts from the full launch window, independent of Overview. **SQL & audit** exposes the answer queries. **CFO memo** summarizes the decision on page 1 of the downloadable report.

[Streamlit Community Cloud deployment](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) uses the repository's `main` branch, `app.py` and `requirements.txt`.

## Reproduce from the challenge files

Obtain the original Zippto Night Owl v1.1 files from the India AI Open brief. Put the seven data files directly in `data/` or pass the extracted folder path to both build and verify. The raw folder is ignored. SHA-256 fingerprints are in [inputs.json](results/inputs.json). This is a fixed-period case study. Narrative text refers to this release.

```sh
python -m pip install -r requirements-build.txt
python build.py data
python report.py
python verify.py data
python test_dashboard.py
```

The PDF is already included. Regenerating it uses Segoe UI and Consolas on Windows, or DejaVu Sans, Sans Bold and Sans Mono in the Linux DejaVu directory or `FONT_DIR`. The build reads `orders.csv`, `customers.csv`, `riders.csv`, `stores.csv`, `experiment_assignment.csv`, `cost_sheet.json` and `cost_rider_by_hour.csv`. It runs [model.sql](sql/model.sql) then [answers.sql](sql/answers.sql) in DuckDB. [build.py](build.py) defines the typed input tables, validates them and writes the [machine-readable answer table](results/answers.json). The dashboard extract replaces customer IDs with surrogate numbers and excludes source IDs for orders and riders, precise timestamps and customer records. It retains order amounts, store, day and hour for analysis.

## What to audit

| Area | Implementation and evidence |
|---|---|
| Cleaning | [Counts](results/quality.json), [duplicate breakdown](results/duplicates.csv), [spellings](results/spellings.csv), [checks](results/checks.csv) and report p. 2 |
| Cost build | [City × band](results/economics.csv), [store-night calendar](results/calendar.csv) and report pp. 3, 6 |
| All 12 questions | [Answer table with SQL](results/answers.md), [CSV](results/answers.csv) and report pp. 7–8 |
| Randomization | [Arms](results/arms.csv), [balance](results/balance.csv), [adjustment](results/adjusted.csv), [effects](results/effects.csv) and report p. 4 |
| Novelty and spillover | [Weekly estimates](results/weekly.csv), [paired contrast](results/novelty.csv), [day cohorts](results/daytime.csv), [day gap](results/day_gap.csv) and report p. 5 |
| Forecast | [Predictions](results/forecast.csv), [rolling errors](results/backtest.csv) and report p. 6 |
| Review | [Independent raw-file verification](verify.py), [dashboard tests](test_dashboard.py), CFO memo p. 1 and AI judgment p. 9 |

### Cleaning and accounting choices

1. Convert only Z-stamped events to India time before applying midnight inclusive to 04:00 exclusive. Store ID resolves city. Normalized copies must agree on the remaining event fields. Keep one full event ID, including the refund suffix. Remove 3,702 extra events, of which 3,579 are purchase rows and 123 are refund rows.
2. Exclude tests and cancellations. Strip the trailing `-R` from refunds only. Attribute refunds to their delivered parent even across date boundaries. Net GMV is gross GMV less the positive refund magnitude. Gross AOV uses delivered GMV. On time includes equality to the promise.
3. Follow the supplied revenue formula exactly. Contribution before store cost is `0.22 × (GMV − discount) + fee − hourly rider rate − 7`. The report also models reversal of goods margin on refunds as a sensitivity.
4. Cross all enabled stores with all 56 night dates. Add one separate ₹2,300 debit per store-night with zero volume to the ledger. For drill-down, divide each charge among that store-night's orders before filtering. This release has zero empty store-nights. The synthetic test also checks the fallback allocation of idle costs over night orders in the same city-week. Portfolio SQL always includes every charge.
5. Keep all 42,000 assignments. The free group placed 0.746706 night orders per assigned user versus 0.650129 in control, a 14.8550% lift. Night contribution fell ₹12.48 per assigned user. Equal fixed cost per assignee cancels in the policy contrast. The per-order comparison uses actual store-night cost shares and is descriptive.

### Uncertainty and AI use

The experiment uses customer-level variance, delta-method ratios, a log relative-lift interval and a within-customer late-versus-early contrast. The regression sensitivity controls for tenure, city and prior orders and spend. See report pp. 4, 5 and 9 for assumptions. The forecast compares four simple methods over four successive one-week tests. Its stress range is a planning aid.

Codex assisted with profiling, code, analysis, tests, visuals and writing. An early raw-ID comparison found no refund links. Reviewing example IDs exposed the suffix. The corrected matching logic is checked against all 10,005 unique refunds and a separate pandas reconstruction.

### Verification coverage

- The raw-file checker compares all 12 SQL results with an independent pandas reconstruction and checks that the answers and executed SQL appear on PDF pages 7–8.
- The dashboard has 405 filter combinations including all-city, all-hour, all-week and pooled assignment options. The tests check 12 metrics for each selection, including the 128 combinations with every filter specified.
- The experiment checks independently reconstruct nine outcomes, eight weekly estimates and three early/late contrasts. Ratio standard errors use a covariance calculation as a second check. The four forecasting baselines are checked with lagged rolling means.
- The UI suite exercises seven pages, seven drill-down dimensions, 12 trend choices, all weeks, invalid store resets, calculator extremes and 45 assistant checks. The assistant supports a limited vocabulary. Check its displayed scope for each question.
- Rebuilding uses a temporary directory and replaces finished files individually. Low-memory machines can run the build, verification and UI tests one after another. The deployed app only reads the precomputed results.
