# Zippto Night Owl — Data Analyst (Gen AI), Round 2

A reproducible Python + SQL analysis of the Zippto Night Owl dataset, with an interactive Streamlit dashboard ready to deploy.

## Main deliverables
- `analysis.py` — timestamp normalization, deduplication, city cleanup, test-order exclusion, refund linkage, unit economics, experiment analysis and outputs.
- `answers.sql` — DuckDB SQL for all 12 business questions.
- `dashboard.py` — Streamlit dashboard with city, hour-band, week and experiment-group filters; KPIs, trends, economics and order drill-down.
- `report.pdf` — 12-question answer table, data-quality audit, unit economics, experiment readout, CFO memo and AI judgment.
- `outputs/` — compact dashboard dataset, data-quality audit, city/hour economics, answers, full assigned-user experiment summary and experiment statistics.
- `validate.py` — repeatable checks for source-data assumptions, output counts, cost allocation, experiment denominators and treatment implementation.
- `run_sql.py` — executes the 12 DuckDB business queries and prints their results.
- `make_report.py` — regenerates the PDF report from the analysis outputs.

## Reproduce the analysis locally
1. Download the dataset ZIP from the brief:
   `https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip`
2. Extract these files into `data/`: `orders.csv`, `customers.csv`, `stores.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, and `cost_sheet.json`.
3. Install dependencies: `pip install -r requirements.txt`.
4. Run: `python analysis.py --data data --out outputs`.
5. Run validation: `python validate.py --data data --out outputs`.
6. Regenerate the PDF: `python make_report.py`.
7. Run the SQL answers: `python run_sql.py`.
8. Run the dashboard: `streamlit run dashboard.py`.

The raw source data is not committed to this repository. The cleaned, compressed since-launch data used by the dashboard is included in `outputs/cleaned_delivered_since_launch.csv.gz`.

## SQL
Run `python run_sql.py` from the repository root. It executes every statement in `answers.sql` and prints the result of each business query. Run `analysis.py` first so the cleaned views and cost ledger exist. `raw_orders` is read as text so the UTC suffix check is robust to timestamp type inference.

## Definitions and cleaning decisions
- Night = local IST hour 00, 01, 02 or 03.
- Launch begins 28 September 2026, 00:00 IST.
- Timestamps ending in `Z` are UTC and converted to IST (+05:30); naive timestamps are treated as IST.
- Duplicate event rows are de-duplicated on `(order_id, status)`, preferring the app row over the legacy POS row. The 3,702 removed rows include 1,133 exact full-row duplicates; the remaining duplicate-key records differ only in source/time/city representation, not in substantive order fields.
- City spellings are normalized to Bengaluru, Mumbai, Gurugram and Hyderabad.
- Test rows are excluded. Refund rows are retained separately and linked to the delivered parent order by removing the `-R` suffix.
- Net GMV = GMV − linked refunded GMV.
- Contribution net revenue follows `cost_sheet.json`: 22% × (GMV − discount) + delivery fee. Refunds are reported separately for the refund-rate question, not deducted a second time from this supplied formula.
- Rider cost is joined by IST order hour; packaging is ₹7/order.
- Night store overhead is ₹2,300 per night-enabled store per calendar night. The store-night ledger includes every eligible store-night, including zero-order nights. Fixed cost is allocated to orders within each store-night for filtered dashboard views.

## Key results
- Clean delivered orders: **316,981**
- Since-launch delivered orders: **173,726**
- Night orders: **29,343 (16.89%)**
- Night / day AOV: **₹475.08 / ₹575.30**
- Night / day on-time: **80.31% / 66.58%**
- Fully loaded night / day contribution margin per order: **-₹21.52 / ₹97.17**
- Worst city night margin: **Hyderabad (-₹52.14/order)**
- Night repeat rate: **85.72%**
- Duplicate rows removed: **3,702**
- Raw UTC timestamp rows: **102,224**
- Experiment night orders per assigned user (all 42,000 assigned users, including zero-order users): **control 0.6501; free delivery 0.7467; +14.85% lift**
- Free-delivery effect on night variable contribution per assigned user: **-₹12.48** (95% CI -₹14.16 to -₹10.80). Fully loaded allocated contribution difference: **-₹19.17** (95% CI -₹20.50 to -₹17.84).

## Experiment interpretation
The frequency lift is statistically significant (absolute difference 0.0966 night orders per assigned user; 95% CI 0.0670–0.1262; Welch p = 1.66e-10). The free-delivery treatment was implemented on all treatment night orders (₹0 fee); all control night orders retained a positive delivery fee. Night conversion and night AOV are not statistically different. Variable contribution per assigned user is lower in free delivery by ₹12.48 (95% CI -₹14.16 to -₹10.80). Weekly frequency lift fades from 36.6% in week 1 to approximately zero in week 8. Delivered-order incidence is used as a conversion proxy because impression/exposure events are not supplied. The assignment file has a date but no time-of-day; the experiment analysis assumes assignment was effective from launch start, so within-day ordering on 28 Sep cannot be verified. Secondary outcome p-values are exploratory and are not adjusted for multiple comparisons.

## Dashboard margin definition
The dashboard uses each order's allocated share of its store-night fixed cost, so filtered city/week/experiment views show a fully loaded margin per order rather than variable contribution alone.


## Bonus Features

### 1. Four-week Night Demand Forecast
- Uses the latest eight weeks of observed night-order data.
- Fits a simple linear trend.
- Estimates night orders for the next four weeks.
- Intended as a directional forecast, not a guaranteed prediction.

### 2. Ask the Data
- Interactive question input inside the Streamlit dashboard.
- Answers supported questions about night margins, repeat rate,
  order share, refunds, total orders and experiment lift.
- Uses project analysis outputs and calculated metrics.
- Implemented as a transparent rule-based assistant, not a
  generative AI chatbot.

### Limitations
The forecast does not model seasonality, promotions or external
market conditions. The question assistant supports a limited set
of predefined question types.


### 3. Historical Forecast Backtesting

- Evaluates the linear-trend forecast using historical weekly night orders.
- Uses at least four earlier weeks to predict each subsequent week.
- Compares predicted night orders against actual historical orders.
- Reports Mean Absolute Error (MAE) and Mean Absolute Percentage Error (MAPE).
- Displays predicted versus actual order counts.

**Limitation:** Historical backtesting does not validate future forecasts.
The four-week future forecast must be compared with actual orders
after those weeks have occurred. The backtest also uses a small
historical sample, so accuracy estimates may be unstable.
