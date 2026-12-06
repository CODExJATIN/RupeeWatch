IF SCHEMA_ID('stg') IS NULL EXEC('CREATE SCHEMA stg');
GO
IF SCHEMA_ID('core') IS NULL EXEC('CREATE SCHEMA core');
GO
IF SCHEMA_ID('ops') IS NULL EXEC('CREATE SCHEMA ops');
GO
IF OBJECT_ID('stg.market_observations') IS NULL
CREATE TABLE stg.market_observations (
  source VARCHAR(30) NOT NULL, series_id VARCHAR(40) NOT NULL,
  obs_date DATE NOT NULL, value DECIMAL(18,6) NOT NULL, run_id CHAR(36) NOT NULL);
GO
IF OBJECT_ID('core.market_observations') IS NULL
CREATE TABLE core.market_observations (
  source VARCHAR(30) NOT NULL, series_id VARCHAR(40) NOT NULL,
  obs_date DATE NOT NULL, value DECIMAL(18,6) NOT NULL,
  created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
  updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
  CONSTRAINT pk_market_obs PRIMARY KEY (source, series_id, obs_date));
GO
IF OBJECT_ID('ops.etl_run_log') IS NULL
CREATE TABLE ops.etl_run_log (
  run_id CHAR(36) PRIMARY KEY, status VARCHAR(10) NOT NULL,
  rows_read INT, rows_loaded INT, rows_rejected INT, error NVARCHAR(2000),
  started_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(), finished_at DATETIME2);
GO
IF OBJECT_ID('ops.rejected_rows') IS NULL
CREATE TABLE ops.rejected_rows (
  source VARCHAR(30), series_id VARCHAR(40), obs_date NVARCHAR(4000), value NVARCHAR(4000),
  reject_reason VARCHAR(60), run_id CHAR(36),
  rejected_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME());
GO
-- Rejected rows keep the original text (RBI note rows run to ~1,100 characters). Safe to re-run.
ALTER TABLE ops.rejected_rows ALTER COLUMN obs_date NVARCHAR(4000) NULL;
GO
ALTER TABLE ops.rejected_rows ALTER COLUMN value NVARCHAR(4000) NULL;
