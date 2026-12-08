-- Municipal Budget vs. Actuals & Variance Analysis (City of Los Angeles Controller Open Data)
-- Standard ANSI SQL (PostgreSQL & SQLite 3 compatible): CTEs, CASE classification, window functions.

DROP VIEW IF EXISTS v_fund_class_summary;
DROP VIEW IF EXISTS v_department_variance;
DROP VIEW IF EXISTS v_repeat_overruns;

CREATE VIEW v_fund_class_summary AS
WITH classified AS (
  SELECT
    fiscal_year,
    CASE
      WHEN fund_code = '100' THEN 'General Fund (Appropriated)'
      WHEN total_budget > 0 THEN 'Special & Capital Funds (Appropriated)'
      ELSE 'Proprietary / Non-Appropriated ($0 Budget)'
    END AS fund_class,
    adopted_budget,
    budget_change,
    transfer_in,
    transfer_out,
    total_budget,
    actual_expense,
    encumbrance,
    pre_encumbrance,
    total_expenditures,
    budget_uncommitted
  FROM budget_ledger
)
SELECT
  fiscal_year,
  fund_class,
  COUNT(*) AS line_count,
  SUM(adopted_budget) AS adopted_budget,
  SUM(budget_change) AS budget_change,
  SUM(transfer_in) AS transfer_in,
  SUM(transfer_out) AS transfer_out,
  SUM(total_budget) AS total_budget,
  SUM(actual_expense) AS actual_expense,
  SUM(encumbrance) AS encumbrance,
  SUM(total_expenditures) AS total_expenditures,
  SUM(actual_expense) - SUM(adopted_budget) AS var_vs_adopted,
  SUM(actual_expense) - SUM(total_budget) AS var_vs_revised
FROM classified
GROUP BY fiscal_year, fund_class;

CREATE VIEW v_department_variance AS
WITH scoped AS (
  SELECT
    fiscal_year,
    CASE
      WHEN fund_code = '100' THEN 'general_fund'
      WHEN total_budget > 0 THEN 'special_appropriated'
      ELSE 'non_appropriated'
    END AS scope_key,
    department_name,
    SUM(adopted_budget) AS adopted_budget,
    SUM(budget_change + transfer_in - transfer_out) AS midyear_net_adj,
    SUM(total_budget) AS total_budget,
    SUM(actual_expense) AS actual_expense,
    SUM(encumbrance) AS encumbrance,
    SUM(total_expenditures) AS total_expenditures,
    COUNT(*) AS account_lines
  FROM budget_ledger
  WHERE is_complete_year = 1
  GROUP BY fiscal_year, scope_key, department_name
),
scored AS (
  SELECT
    *,
    actual_expense - adopted_budget AS var_vs_adopted,
    CASE
      WHEN adopted_budget > 0 THEN (actual_expense - adopted_budget) / adopted_budget
      ELSE NULL
    END AS var_vs_adopted_pct,
    actual_expense - total_budget AS var_vs_revised,
    CASE
      WHEN total_budget > 0 THEN actual_expense / total_budget
      ELSE NULL
    END AS utilization_of_revised
  FROM scoped
  WHERE scope_key IN ('general_fund', 'special_appropriated')
)
SELECT
  *,
  RANK() OVER (PARTITION BY fiscal_year, scope_key ORDER BY var_vs_adopted DESC) AS overrun_rank,
  RANK() OVER (PARTITION BY fiscal_year, scope_key ORDER BY var_vs_adopted ASC) AS underspend_rank
FROM scored;

CREATE VIEW v_repeat_overruns AS
WITH gf_major AS (
  SELECT
    department_name,
    fiscal_year,
    adopted_budget,
    total_budget,
    actual_expense,
    var_vs_adopted,
    var_vs_adopted_pct,
    CASE WHEN var_vs_adopted > 0 THEN 1 ELSE 0 END AS is_over_adopted
  FROM v_department_variance
  WHERE scope_key = 'general_fund'
    AND adopted_budget >= 10000000
),
rolled AS (
  SELECT
    department_name,
    COUNT(*) AS years_observed,
    SUM(is_over_adopted) AS years_over_adopted,
    SUM(adopted_budget) AS cum_adopted,
    SUM(total_budget) AS cum_revised,
    SUM(actual_expense) AS cum_actual,
    SUM(var_vs_adopted) AS cum_var_vs_adopted,
    AVG(var_vs_adopted_pct) AS avg_var_pct,
    MAX(CASE WHEN fiscal_year = 2026 THEN var_vs_adopted ELSE NULL END) AS fy2026_var,
    MAX(CASE WHEN fiscal_year = 2026 THEN var_vs_adopted_pct ELSE NULL END) AS fy2026_var_pct
  FROM gf_major
  GROUP BY department_name
)
SELECT
  *,
  RANK() OVER (ORDER BY years_over_adopted DESC, cum_var_vs_adopted DESC) AS watch_rank
FROM rolled
WHERE years_observed = 5
ORDER BY watch_rank;
