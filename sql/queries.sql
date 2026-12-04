-- Every query starts with "-- name: <query_name>". helpers.py runs them by name.
-- Postgres (Neon). helpers.py sets the search_path to this project's schema, so use bare table names.

-- name: orders_by_day
WITH daily AS (
  SELECT order_date, COUNT(*) AS orders, ROUND(SUM(amount)::numeric, 2) AS revenue
  FROM orders
  GROUP BY order_date
)
SELECT order_date, orders, revenue,
       SUM(revenue) OVER (ORDER BY order_date) AS running_revenue
FROM daily
ORDER BY order_date;
