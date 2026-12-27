# Twelve business questions

All amounts in INR. W09–16 unless indicated. Q10 and Q11 inspect the raw file.
Run [the model](../sql/model.sql) first via [build.py](../build.py).

| # | Question | Answer | DuckDB SQL |
|---|---|---|---|
| 01 | Delivered orders after cleaning, all 16 weeks | 316,981 | `SELECT count(*) AS orders FROM delivered;` |
| 02 | Net GMV by city, ranked | 1. Bengaluru ₹32,123,771.74 · 2. Mumbai ₹29,164,027.49 · 3. Gurugram ₹17,017,372.66 · 4. Hyderabad ₹16,815,852.52 | `SELECT rank() OVER (ORDER BY sum(gmv - refund) DESC) AS rank, city, sum(gmv - refund) AS net_gmv FROM launched GROUP BY city ORDER BY rank;` |
| 03 | Night share of delivered orders | 16.8904% | `SELECT 100.0 * count(*) FILTER (band = 'Night') / count(*) AS pct FROM launched;` |
| 04 | Average order value | Night ₹475.08   /   Day ₹575.30 | `SELECT band, avg(gmv) AS aov FROM launched GROUP BY band ORDER BY band DESC;` |
| 05 | Delivered within the promise | Night 80.3122%   /   Day 66.5840% | `SELECT band, 100 * avg(on_time) AS pct FROM launched GROUP BY band ORDER BY band DESC;` |
| 06 | Contribution per order including the full store calendar | Night ₹-21.52   /   Day ₹97.17 | `SELECT band, sum(cm) / sum(orders) AS cm_order FROM ledger GROUP BY band ORDER BY band DESC;` |
| 07 | Lowest night contribution per order | Hyderabad ₹-52.14 | `SELECT city, sum(cm) / sum(orders) AS cm_order FROM ledger WHERE band = 'Night' GROUP BY city ORDER BY cm_order LIMIT 1;` |
| 08 | Share of night buyers with two or more night orders | 85.7159% | `SELECT 100.0 * count(*) FILTER (nights >= 2) / count(*) AS pct FROM users WHERE nights > 0;` |
| 09 | Refunded value as a share of GMV | Night 2.7188%   /   Day 1.8104% | `SELECT band, 100 * sum(refund) / sum(gmv) AS pct FROM launched GROUP BY band ORDER BY band DESC;` |
| 10 | Extra rows removed across all event IDs | 3,702 | `SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows FROM raw_orders;` |
| 11 | Raw rows stamped in UTC | 102,224 | `SELECT count(*) AS utc_rows FROM raw_orders WHERE ends_with(created_at, 'Z');` |
| 12 | Night orders per assigned user and relative lift | Free 0.746706   /   Control 0.650129   /   Lift +14.8550% | `WITH rates AS ( SELECT avg(nights) FILTER (arm = 'free_delivery') AS free_rate, avg(nights) FILTER (arm = 'control') AS control_rate FROM users ) SELECT *, 100 * (free_rate / control_rate - 1) AS lift_pct FROM rates;` |
