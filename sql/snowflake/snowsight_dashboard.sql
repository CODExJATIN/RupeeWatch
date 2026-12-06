-- Snowsight dashboard "Rupee Watch": one query per tile.
-- In Snowsight: Projects -> Dashboards -> + Dashboard, then for each block below:
--   + New Tile -> From SQL Worksheet -> paste the block -> Run -> Chart -> set the chart as noted.
-- Every tile needs the role that owns FINANCE and a warehouse, so each block starts with them.
-- Higher USD->INR = weaker rupee.

-- Tile 1: Rupee today (Chart: Scorecard on USD_INR; or leave as a table)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT obs_date, usd_inr, usd_inr_1d_change_pct, vs_30d_avg_pct, rupee_vs_30d_avg, us_10y_yield, repo_rate
FROM FINANCE.GOLD.INR_DAILY
ORDER BY obs_date DESC
LIMIT 1;

-- Tile 2: USD->INR, last 5 years (Chart: Line; X = OBS_DATE, Y = USD_INR and USD_INR_30D_AVG)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT obs_date, usd_inr, usd_inr_30d_avg
FROM FINANCE.GOLD.INR_DAILY
WHERE obs_date >= DATEADD(year, -5, CURRENT_DATE())
ORDER BY obs_date;

-- Tile 3: US 10Y yield vs USD->INR (Chart: Line; X = OBS_DATE, Y = USD_INR and US_10Y_YIELD,
--         then in the chart settings put US_10Y_YIELD on the right axis)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT obs_date, usd_inr, us_10y_yield
FROM FINANCE.GOLD.DAILY_WIDE
WHERE usd_inr IS NOT NULL AND us_10y_yield IS NOT NULL
  AND obs_date >= DATEADD(year, -5, CURRENT_DATE())
ORDER BY obs_date;

-- Tile 4: Do US rates and the rupee move together? (Results: table)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT period, days_compared, correlation_levels, correlation_daily_changes, interpretation
FROM FINANCE.GOLD.RATES_VS_RUPEE
ORDER BY sort_order;

-- Tile 5: Rupee reaction to RBI decisions (Chart: Bar; X = DECISION_DATE, Y = USD_INR_CHANGE_PCT,
--         Series/colour = DECISION)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT decision_date, decision, change_pct_points, usd_inr_change_pct, rupee_reaction
FROM FINANCE.GOLD.RBI_DECISION_IMPACT
WHERE decision_date >= '2019-01-01'
ORDER BY decision_date;

-- Tile 6: Monthly summary, last 12 months (Results: table)
USE ROLE FINPIPE_ROLE; USE WAREHOUSE COMPUTE_WH;
SELECT TO_CHAR(month, 'Mon YYYY') AS month_label, trading_days, usd_inr_avg, usd_inr_high, usd_inr_low,
       usd_inr_daily_volatility_pct, eur_inr_avg, us_10y_yield_avg, repo_rate_month_end
FROM FINANCE.GOLD.MONTHLY_SUMMARY
ORDER BY month DESC
LIMIT 12;
