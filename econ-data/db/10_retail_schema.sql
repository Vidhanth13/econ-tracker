-- ============================================================================
-- econ_data :: retail schema  (US Census Monthly Retail Trade / MARTS)
-- ----------------------------------------------------------------------------
-- Retail sales = the hard read on consumer demand (~70% of GDP runs through the
-- consumer). Source: Census Bureau's single keyless history workbook
--   https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx
-- one sheet per year (1992->), each with a NOT ADJUSTED block and an ADJUSTED
-- (seasonally adjusted) block; rows are categories (NAICS code + name) plus the
-- headline aggregates, columns are the months. Values are $ millions.
--
-- Convention (matches the rest of the suite): SA for MoM & levels, NSA for YoY.
-- Headline = 'Retail and food services sales, total'. The ex-auto / ex-gas
-- aggregates are the cuts traders watch to strip the volatile bits.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS retail;

-- --- Category dimension ------------------------------------------------------
CREATE TABLE IF NOT EXISTS retail.category (
    category_code text PRIMARY KEY,           -- NAICS (e.g. '441') or a synthetic total code (e.g. 'TOTAL')
    name          text NOT NULL,
    naics         text,                         -- raw NAICS string; NULL for the headline aggregates
    is_total      boolean NOT NULL DEFAULT false,  -- a headline aggregate, not a single NAICS line
    display_level int  NOT NULL DEFAULT 0,      -- indentation depth (0 = top)
    sort          int  NOT NULL DEFAULT 0       -- source row order
);

-- --- Observations ------------------------------------------------------------
-- seasonal 'S' = seasonally adjusted | 'N' = not adjusted. value in $ millions.
CREATE TABLE IF NOT EXISTS retail.observation (
    category_code text    NOT NULL REFERENCES retail.category(category_code),
    seasonal      char(1) NOT NULL,            -- 'S' | 'N'
    year          int     NOT NULL,
    period        text    NOT NULL,            -- M01..M12
    value         numeric,                      -- sales, $ millions
    PRIMARY KEY (category_code, seasonal, year, period)
);
CREATE INDEX IF NOT EXISTS ix_retail_obs_period ON retail.observation(year, period);
CREATE INDEX IF NOT EXISTS ix_retail_obs_sel    ON retail.observation(category_code, seasonal);

-- --- Report view: MoM / YoY % ------------------------------------------------
-- Retail is a dollar level, so changes are percentages (like PCE), per
-- (category, seasonal) by month ordinal.
CREATE OR REPLACE VIEW retail.v_report AS
WITH obs AS (
    SELECT o.category_code, o.seasonal, o.year, o.period, o.value,
           ((o.year * 12) + CAST(substring(o.period from 2) AS int)) AS ord
    FROM retail.observation o
)
SELECT
    o.category_code, o.seasonal, o.year, o.period, o.value, o.ord,
    round((o.value / NULLIF(pm.value, 0) - 1) * 100, 2) AS mom_pct,
    round((o.value / NULLIF(py.value, 0) - 1) * 100, 2) AS yoy_pct
FROM obs o
LEFT JOIN obs pm ON pm.category_code = o.category_code AND pm.seasonal = o.seasonal AND pm.ord = o.ord - 1
LEFT JOIN obs py ON py.category_code = o.category_code AND py.seasonal = o.seasonal AND py.ord = o.ord - 12;

COMMENT ON SCHEMA retail IS 'US Census Monthly Retail Trade (mrtssales92-present.xlsx, keyless). category + observation(seasonal S/N); v_report = MoM/YoY %. $ millions, 1992->. Headline = Retail and food services total; SA for MoM, NSA for YoY.';
