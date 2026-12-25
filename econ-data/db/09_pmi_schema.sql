-- ============================================================================
-- econ_data :: PMI schema  (Regional Fed manufacturing surveys)
-- ----------------------------------------------------------------------------
-- The free, DB-ingestible stand-in for a national PMI. ISM / S&P Global PMI are
-- licensed (ISM was pulled from FRED in 2016) and have no free deep-history feed,
-- so the national headline prints live only in the calendar (TradingView). This
-- schema holds the *regional Fed manufacturing surveys*, which ARE free, official
-- and deep, and carry the Prices Paid / Prices Received sub-indices that front-run
-- CPI/PPI -- the reason PMI matters for trading in the first place.
--
-- Each survey is a diffusion index: (% reporting increase) - (% reporting decrease),
-- centred on 0 (positive = expansion). This is NOT the ISM 50-centred scale.
--
-- Surveys ingested (reachable, free, primary-source):
--   phi  Philadelphia Fed (MBOS)          Third District (PA/NJ/DE)   1968->
--   ny   New York Fed (Empire State)      New York State              2001->
--   rich Richmond Fed (Fifth District)    5th District (VA/NC/SC/...) 1993->
--   dal  Dallas Fed (TMOS)                Texas                       2004->
-- (Kansas City Fed is geo-blocked from this host, same as FRED -> deferred.)
--
-- Values are seasonally adjusted (the headline-quoted series).
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS pmi;

-- --- Survey dimension (which regional Fed bank) -----------------------------
CREATE TABLE IF NOT EXISTS pmi.survey (
    survey_code  text PRIMARY KEY,                    -- phi | ny | rich | dal
    name         text NOT NULL,                       -- 'Philadelphia Fed (MBOS)'
    region       text NOT NULL,                        -- 'Third District (PA/NJ/DE)'
    headline_ind text NOT NULL DEFAULT 'gen_activity', -- which indicator is the headline
    source_url   text,
    sa           boolean NOT NULL DEFAULT true,         -- diffusion values seasonally adjusted
    sort         int  NOT NULL DEFAULT 0
);

-- --- Indicator dimension (canonical, shared across surveys) -----------------
-- Not every survey publishes every indicator; observations only exist where the
-- source provides them.
CREATE TABLE IF NOT EXISTS pmi.indicator (
    indicator_code text PRIMARY KEY,         -- gen_activity | new_orders | prices_paid ...
    label          text NOT NULL,
    sort           int  NOT NULL DEFAULT 0,
    is_price       boolean NOT NULL DEFAULT false, -- prices paid/received -> the CPI/PPI tie
    good_up        boolean NOT NULL DEFAULT true    -- a rising index reads as expansion/positive
);

-- --- Observations ------------------------------------------------------------
-- horizon 'C' = current month; 'F' = firms' expectations six months ahead.
CREATE TABLE IF NOT EXISTS pmi.observation (
    survey_code    text    NOT NULL REFERENCES pmi.survey(survey_code),
    indicator_code text    NOT NULL REFERENCES pmi.indicator(indicator_code),
    horizon        char(1) NOT NULL DEFAULT 'C',  -- 'C' current | 'F' future (6-mo ahead)
    year           int     NOT NULL,
    period         text    NOT NULL,              -- M01..M12
    value          numeric,
    PRIMARY KEY (survey_code, indicator_code, horizon, year, period)
);
CREATE INDEX IF NOT EXISTS ix_pmi_obs_period ON pmi.observation(year, period);
CREATE INDEX IF NOT EXISTS ix_pmi_obs_sel    ON pmi.observation(survey_code, indicator_code, horizon);

-- --- Report view: point-change momentum -------------------------------------
-- Diffusion indexes are already net balances (can be negative), so MoM/YoY are
-- expressed as *point* changes, not percentages.
CREATE OR REPLACE VIEW pmi.v_report AS
WITH obs AS (
    SELECT o.survey_code, o.indicator_code, o.horizon, o.year, o.period, o.value,
           ((o.year * 12) + CAST(substring(o.period from 2) AS int)) AS ord
    FROM pmi.observation o
)
SELECT
    o.survey_code, o.indicator_code, o.horizon, o.year, o.period, o.value, o.ord,
    round(o.value - pm.value, 1) AS mom_chg,
    round(o.value - py.value, 1) AS yoy_chg
FROM obs o
LEFT JOIN obs pm ON pm.survey_code = o.survey_code AND pm.indicator_code = o.indicator_code
                AND pm.horizon = o.horizon AND pm.ord = o.ord - 1
LEFT JOIN obs py ON py.survey_code = o.survey_code AND py.indicator_code = o.indicator_code
                AND py.horizon = o.horizon AND py.ord = o.ord - 12;

COMMENT ON SCHEMA pmi IS 'Regional Fed manufacturing surveys (Philly/NY/Richmond/Dallas diffusion indexes). Free primary-source stand-in for national ISM/S&P PMI. survey + indicator dims + observation(horizon C/F); v_report = point-change momentum. SA. Prices Paid/Received are the CPI/PPI leading tie.';
