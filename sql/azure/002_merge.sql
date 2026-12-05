MERGE core.market_observations AS t
USING stg.market_observations AS s
  ON t.source = s.source AND t.series_id = s.series_id AND t.obs_date = s.obs_date
WHEN MATCHED AND t.value <> s.value THEN
  UPDATE SET value = s.value, updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED BY TARGET THEN
  INSERT (source, series_id, obs_date, value) VALUES (s.source, s.series_id, s.obs_date, s.value);
