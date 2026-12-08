-- U.S. Retail & E-Commerce Revenue Forecasting (Census MRTS via FRED)
-- Compatible with SQLite 3 and PostgreSQL (standard ANSI SQL window functions).

DROP VIEW IF EXISTS v_category_yoy;
DROP VIEW IF EXISTS v_annual_ecommerce_share;
DROP VIEW IF EXISTS v_seasonal_index;

CREATE VIEW v_category_yoy AS
WITH ordered AS (
  SELECT
    series_id,
    naics_code,
    category_name,
    month,
    CAST(SUBSTR(month, 1, 4) AS INTEGER) AS year,
    CAST(SUBSTR(month, 6, 2) AS INTEGER) AS cal_month,
    sales_usd_m,
    LAG(sales_usd_m, 12) OVER (PARTITION BY series_id ORDER BY month) AS prior_year_sales_usd_m
  FROM monthly_retail_sales
)
SELECT
  series_id,
  naics_code,
  category_name,
  month,
  year,
  cal_month,
  sales_usd_m,
  prior_year_sales_usd_m,
  CASE
    WHEN prior_year_sales_usd_m > 0
      THEN (sales_usd_m - prior_year_sales_usd_m) / prior_year_sales_usd_m
    ELSE NULL
  END AS yoy_pct
FROM ordered;

CREATE VIEW v_annual_ecommerce_share AS
WITH complete_years AS (
  SELECT CAST(SUBSTR(month, 1, 4) AS INTEGER) AS year
  FROM monthly_retail_sales
  WHERE series_id = 'MRTSSM44000USN'
  GROUP BY CAST(SUBSTR(month, 1, 4) AS INTEGER)
  HAVING COUNT(*) = 12
),
annual_totals AS (
  SELECT
    CAST(SUBSTR(m.month, 1, 4) AS INTEGER) AS year,
    SUM(CASE WHEN m.series_id = 'MRTSSM44000USN' THEN m.sales_usd_m ELSE 0 END) AS retail_ex_food_usd_m,
    SUM(CASE WHEN m.series_id = 'MRTSSM4541USN' THEN m.sales_usd_m ELSE 0 END) AS ecommerce_usd_m,
    SUM(CASE WHEN m.series_id = 'MRTSSM44X72USN' THEN m.sales_usd_m ELSE 0 END) AS retail_and_food_usd_m
  FROM monthly_retail_sales m
  INNER JOIN complete_years cy ON CAST(SUBSTR(m.month, 1, 4) AS INTEGER) = cy.year
  GROUP BY CAST(SUBSTR(m.month, 1, 4) AS INTEGER)
)
SELECT
  year,
  retail_ex_food_usd_m,
  ecommerce_usd_m,
  retail_and_food_usd_m,
  ecommerce_usd_m / retail_ex_food_usd_m AS ecommerce_share_of_retail
FROM annual_totals
ORDER BY year;

CREATE VIEW v_seasonal_index AS
WITH recent AS (
  SELECT
    series_id,
    category_name,
    CAST(SUBSTR(month, 6, 2) AS INTEGER) AS cal_month,
    sales_usd_m
  FROM monthly_retail_sales
  WHERE month >= '2021-10' AND month <= '2026-09'
),
series_avg AS (
  SELECT series_id, AVG(sales_usd_m) AS overall_mean
  FROM recent
  GROUP BY series_id
)
SELECT
  r.series_id,
  r.category_name,
  r.cal_month,
  COUNT(*) AS n_years,
  AVG(r.sales_usd_m) AS mean_sales_usd_m,
  AVG(r.sales_usd_m) / s.overall_mean AS seasonal_index
FROM recent r
INNER JOIN series_avg s ON r.series_id = s.series_id
GROUP BY r.series_id, r.category_name, r.cal_month, s.overall_mean
ORDER BY r.series_id, r.cal_month;
