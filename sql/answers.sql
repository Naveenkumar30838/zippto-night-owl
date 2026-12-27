-- Q01 | Delivered orders after cleaning, all 16 weeks
SELECT count(*) AS orders FROM delivered;

-- Q02 | Net GMV by city, ranked
SELECT rank() OVER (ORDER BY sum(gmv - refund) DESC) AS rank,
       city, sum(gmv - refund) AS net_gmv
FROM launched GROUP BY city ORDER BY rank;

-- Q03 | Night share of delivered orders
SELECT 100.0 * count(*) FILTER (band = 'Night') / count(*) AS pct
FROM launched;

-- Q04 | Average order value
SELECT band, avg(gmv) AS aov
FROM launched GROUP BY band ORDER BY band DESC;

-- Q05 | Delivered within the promise
SELECT band, 100 * avg(on_time) AS pct
FROM launched GROUP BY band ORDER BY band DESC;

-- Q06 | Contribution per order including the full store calendar
SELECT band, sum(cm) / sum(orders) AS cm_order
FROM ledger GROUP BY band ORDER BY band DESC;

-- Q07 | Lowest night contribution per order
SELECT city, sum(cm) / sum(orders) AS cm_order
FROM ledger WHERE band = 'Night'
GROUP BY city ORDER BY cm_order LIMIT 1;

-- Q08 | Share of night buyers with two or more night orders
SELECT 100.0 * count(*) FILTER (nights >= 2) / count(*) AS pct
FROM users WHERE nights > 0;

-- Q09 | Refunded value as a share of GMV
SELECT band, 100 * sum(refund) / sum(gmv) AS pct
FROM launched GROUP BY band ORDER BY band DESC;

-- Q10 | Extra rows removed across all event IDs
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows
FROM raw_orders;

-- Q11 | Raw rows stamped in UTC
SELECT count(*) AS utc_rows FROM raw_orders
WHERE ends_with(created_at, 'Z');

-- Q12 | Night orders per assigned user and relative lift
WITH rates AS (
  SELECT avg(nights) FILTER (arm = 'free_delivery') AS free_rate,
         avg(nights) FILTER (arm = 'control') AS control_rate
  FROM users
)
SELECT *, 100 * (free_rate / control_rate - 1) AS lift_pct FROM rates;
