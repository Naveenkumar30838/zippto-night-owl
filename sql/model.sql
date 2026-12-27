-- Input tables are loaded in build.py. All downstream timestamps are local IST.
CREATE TABLE normalized AS
SELECT r.* EXCLUDE (city), r.city AS spelling, s.city, s.night_enabled,
       ends_with(created_at, 'Z') AS utc_stamp,
       CAST(rtrim(created_at, 'Z') AS TIMESTAMP) AS wall_clock,
       wall_clock + IF(utc_stamp, INTERVAL '330 minutes', INTERVAL '0 minutes') AS ist
FROM raw_orders r LEFT JOIN stores s USING (store_id);

-- First keep the FULL event ID. An order and its -R adjustment are distinct.
-- Fail the build if normalized payloads conflict (see build.py).
CREATE TABLE events AS
SELECT DISTINCT * EXCLUDE (spelling, created_at, source_system, utc_stamp, wall_clock)
FROM normalized;

CREATE TABLE refunds AS
SELECT regexp_replace(order_id, '-R$', '') AS order_id, -sum(gmv) AS refund
FROM events WHERE status = 'REFUNDED' AND NOT is_test GROUP BY 1;

CREATE TABLE delivered AS
SELECT e.order_id, e.customer_id, e.city, e.store_id, e.rider_id, e.ist,
       e.ist::DATE AS dt, hour(e.ist) AS hr,
       1 + (dt - DATE '2026-08-03') // 7 AS wk,
       IF(hr < 4, 'Night', 'Day') AS band, a.experiment_group AS arm,
       e.gmv, coalesce(f.refund, 0) AS refund, e.discount, e.delivery_fee,
       (delivered_minutes <= promised_minutes)::INT AS on_time,
       c.gross_margin_on_goods * (e.gmv - e.discount) + e.delivery_fee AS revenue,
       h.rider_cost_per_order AS rider, c.packaging_cost_per_order AS pack,
       revenue - rider - pack AS variable_cm
FROM events e
LEFT JOIN refunds f USING (order_id)
LEFT JOIN assignment a USING (customer_id)
LEFT JOIN hourly h ON h.hour = hour(e.ist)
CROSS JOIN costs c
WHERE NOT e.is_test AND e.status = 'DELIVERED';

CREATE VIEW launched AS
SELECT * FROM delivered WHERE ist >= TIMESTAMP '2026-09-28 00:00:00';

-- Calendar ends at the end of week 16, even if the last refund posts later.
CREATE TABLE store_nights AS
WITH calendar AS (
  SELECT store_id, city, d::DATE AS dt, night_store_cost_per_store_per_night_inr AS fixed
  FROM stores CROSS JOIN costs CROSS JOIN
       generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL '1 day') AS t(d)
  WHERE night_enabled
)
SELECT c.*, count(l.order_id) AS volume
FROM calendar c LEFT JOIN launched l
  ON c.store_id = l.store_id AND c.dt = l.dt AND l.band = 'Night'
GROUP BY ALL;

-- Separate monetary ledger. Empty store-nights contribute cost and zero volume.
CREATE VIEW ledger AS
SELECT city, band, 1 AS orders, gmv, discount, delivery_fee, revenue, rider, pack,
       0 AS fixed, variable_cm AS cm FROM launched
UNION ALL
SELECT city, 'Night', 0, 0, 0, 0, 0, 0, 0, fixed, -fixed FROM store_nights;

CREATE TABLE economics AS
SELECT coalesce(city, 'All') AS city, band, sum(orders)::INT AS orders,
       sum(gmv)/sum(orders) AS aov, sum(discount)/sum(orders) AS discount,
       sum(delivery_fee)/sum(orders) AS fee, sum(revenue)/sum(orders) AS revenue,
       sum(rider)/sum(orders) AS rider, sum(pack)/sum(orders) AS pack,
       sum(fixed)/sum(orders) AS rent, sum(cm)/sum(orders) AS cm_order,
       sum(cm) AS total_cm
FROM ledger GROUP BY GROUPING SETS ((city, band), (band));

-- Per-order allocation is for slice reporting only. Full portfolio accounts use the ledger.
CREATE TABLE detail AS
WITH weekly AS (
  SELECT city, 9 + (dt - DATE '2026-09-28') // 7 AS wk,
         sum(IF(volume = 0, fixed, 0)) / nullif(sum(volume), 0) AS idle_share
  FROM store_nights GROUP BY ALL
)
SELECT l.*, coalesce(s.fixed / nullif(s.volume, 0), 0)
       + coalesce(w.idle_share, 0) AS allocated,
       l.variable_cm - allocated AS cm
FROM launched l LEFT JOIN store_nights s
  ON l.band = 'Night' AND l.store_id = s.store_id AND l.dt = s.dt
LEFT JOIN weekly w ON l.band = 'Night' AND l.city = w.city AND l.wk = w.wk;

-- Assignment is the denominator, including customers with no rows in delivered.
CREATE TABLE users AS
SELECT a.customer_id, a.experiment_group AS arm, c.city,
       (a.assigned_at - c.signup_date) AS tenure,
       count(d.order_id) FILTER (wk < 9) AS pre,
       coalesce(sum(gmv) FILTER (wk < 9), 0) AS pre_gmv,
       count(d.order_id) FILTER (wk >= 9 AND band = 'Day') AS days,
       coalesce(sum(variable_cm) FILTER (wk >= 9 AND band = 'Day'), 0) AS day_cm,
       count(d.order_id) FILTER (wk >= 9 AND band = 'Night') AS nights,
       coalesce(sum(gmv) FILTER (wk >= 9 AND band = 'Night'), 0) AS spend,
       coalesce(sum(variable_cm) FILTER (wk >= 9 AND band = 'Night'), 0) AS vcm
FROM assignment a JOIN customers c USING (customer_id)
LEFT JOIN delivered d USING (customer_id)
GROUP BY ALL;
