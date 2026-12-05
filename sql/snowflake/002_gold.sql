CREATE SCHEMA IF NOT EXISTS FINANCE.GOLD;

CREATE OR REPLACE VIEW FINANCE.GOLD.DAILY_WIDE AS
SELECT
  obs_date,
  MAX(IFF(series_id = 'DEXINUS', value, NULL)) AS usd_inr,
  MAX(IFF(series_id = 'EURINR', value, NULL)) AS eur_inr,
  MAX(IFF(series_id = 'DGS10', value, NULL)) AS us_10y_yield
FROM FINANCE.CLEAN.MARKET_OBSERVATIONS
WHERE series_id IN ('DEXINUS', 'EURINR', 'DGS10')
GROUP BY obs_date;

CREATE OR REPLACE VIEW FINANCE.GOLD.REPO_RATE_PERIODS AS
SELECT
  obs_date AS effective_from,
  LEAD(obs_date) OVER (ORDER BY obs_date) AS effective_to,
  value AS repo_rate,
  value - LAG(value) OVER (ORDER BY obs_date) AS change_pct_points
FROM FINANCE.CLEAN.MARKET_OBSERVATIONS
WHERE series_id = 'REPO_RATE';

CREATE OR REPLACE VIEW FINANCE.GOLD.INR_DAILY AS
SELECT
  obs_date,
  usd_inr,
  usd_inr_1d_change_pct,
  usd_inr_30d_avg,
  ROUND(100 * (usd_inr / usd_inr_30d_avg - 1), 3) AS vs_30d_avg_pct,
  CASE
    WHEN usd_inr > usd_inr_30d_avg THEN 'weaker than 30d avg'
    WHEN usd_inr < usd_inr_30d_avg THEN 'stronger than 30d avg'
    ELSE 'at 30d avg'
  END AS rupee_vs_30d_avg,
  eur_inr,
  us_10y_yield,
  repo_rate
FROM (
  SELECT
    d.obs_date,
    d.usd_inr,
    ROUND(100 * (d.usd_inr / LAG(d.usd_inr) OVER (ORDER BY d.obs_date) - 1), 3) AS usd_inr_1d_change_pct,
    ROUND(AVG(d.usd_inr) OVER (ORDER BY d.obs_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW), 4) AS usd_inr_30d_avg,
    d.eur_inr,
    d.us_10y_yield,
    r.repo_rate
  FROM FINANCE.GOLD.DAILY_WIDE d
  LEFT JOIN FINANCE.GOLD.REPO_RATE_PERIODS r
    ON d.obs_date >= r.effective_from
   AND (r.effective_to IS NULL OR d.obs_date < r.effective_to)
  WHERE d.usd_inr IS NOT NULL
) t;

CREATE OR REPLACE VIEW FINANCE.GOLD.MONTHLY_SUMMARY AS
SELECT
  DATE_TRUNC('month', obs_date) AS month,
  COUNT(*) AS trading_days,
  ROUND(AVG(usd_inr), 4) AS usd_inr_avg,
  MAX(usd_inr) AS usd_inr_high,
  MIN(usd_inr) AS usd_inr_low,
  ROUND(STDDEV(usd_inr_1d_change_pct), 3) AS usd_inr_daily_volatility_pct,
  ROUND(AVG(eur_inr), 4) AS eur_inr_avg,
  ROUND(AVG(us_10y_yield), 3) AS us_10y_yield_avg,
  MAX_BY(repo_rate, obs_date) AS repo_rate_month_end
FROM FINANCE.GOLD.INR_DAILY
GROUP BY DATE_TRUNC('month', obs_date);

CREATE OR REPLACE VIEW FINANCE.GOLD.RATES_VS_RUPEE AS
WITH x AS (
  SELECT
    obs_date,
    usd_inr,
    us_10y_yield,
    usd_inr - LAG(usd_inr) OVER (ORDER BY obs_date) AS d_usd_inr,
    us_10y_yield - LAG(us_10y_yield) OVER (ORDER BY obs_date) AS d_yield
  FROM FINANCE.GOLD.DAILY_WIDE
  WHERE usd_inr IS NOT NULL AND us_10y_yield IS NOT NULL
),
m AS (SELECT MAX(obs_date) AS max_date FROM x),
p AS (
  SELECT 1 AS sort_order, '30 days' AS period, 30 AS days
  UNION ALL SELECT 2, '90 days', 90
  UNION ALL SELECT 3, '1 year', 365
  UNION ALL SELECT 4, '5 years', 1826
)
SELECT
  p.sort_order,
  p.period,
  COUNT(*) AS days_compared,
  ROUND(CORR(x.us_10y_yield, x.usd_inr), 3) AS correlation_levels,
  ROUND(CORR(x.d_yield, x.d_usd_inr), 3) AS correlation_daily_changes,
  CASE
    WHEN CORR(x.us_10y_yield, x.usd_inr) >= 0.5 THEN 'strong: rupee weakened as US yields rose'
    WHEN CORR(x.us_10y_yield, x.usd_inr) >= 0.2 THEN 'mild: rupee tended to weaken as US yields rose'
    WHEN CORR(x.us_10y_yield, x.usd_inr) > -0.2 THEN 'no clear relationship'
    ELSE 'inverse: rupee strengthened as US yields rose'
  END AS interpretation
FROM p
CROSS JOIN m
JOIN x ON x.obs_date > DATEADD(day, -p.days, m.max_date)
GROUP BY p.sort_order, p.period;

CREATE OR REPLACE VIEW FINANCE.GOLD.RBI_DECISION_IMPACT AS
SELECT
  decision_date,
  new_repo_rate,
  change_pct_points,
  CASE WHEN change_pct_points > 0 THEN 'hike' ELSE 'cut' END AS decision,
  usd_inr_avg_7d_before,
  usd_inr_avg_7d_after,
  ROUND(100 * (usd_inr_avg_7d_after / usd_inr_avg_7d_before - 1), 3) AS usd_inr_change_pct,
  CASE
    WHEN usd_inr_avg_7d_after > usd_inr_avg_7d_before THEN 'rupee weakened'
    WHEN usd_inr_avg_7d_after < usd_inr_avg_7d_before THEN 'rupee strengthened'
    ELSE 'no change'
  END AS rupee_reaction
FROM (
  SELECT
    r.effective_from AS decision_date,
    r.repo_rate AS new_repo_rate,
    r.change_pct_points,
    ROUND(AVG(IFF(d.obs_date < r.effective_from, d.usd_inr, NULL)), 4) AS usd_inr_avg_7d_before,
    ROUND(AVG(IFF(d.obs_date > r.effective_from, d.usd_inr, NULL)), 4) AS usd_inr_avg_7d_after
  FROM FINANCE.GOLD.REPO_RATE_PERIODS r
  JOIN FINANCE.GOLD.DAILY_WIDE d
    ON d.obs_date BETWEEN DATEADD(day, -7, r.effective_from) AND DATEADD(day, 7, r.effective_from)
   AND d.usd_inr IS NOT NULL
  WHERE r.change_pct_points <> 0
  GROUP BY r.effective_from, r.repo_rate, r.change_pct_points
) t;
