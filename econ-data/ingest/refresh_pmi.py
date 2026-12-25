"""
Incremental 'Run ETL' refresh for the PMI (regional Fed) surveys.

The source files are whole-history but tiny (<1000 rows each), so refresh just
re-fetches every enabled survey, upserts (no TRUNCATE), diffs new survey-months
and revised values against the live table, and emits ETL_RESULT for /api/etl.

Reuses the parsers + registry in load_pmi.py, so a survey added there is picked
up here for free.
"""
import os, json, tempfile, subprocess
import _env  # noqa: F401 -- loads PGPASSWORD from ingest/.env
import load_pmi as L

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_SQL = os.path.join(HERE, "..", "db", "09_pmi_schema.sql")


def psql_scalar(sql):
    r = subprocess.run([L.PSQL, "-U", L.USER, "-h", L.HOST, "-p", L.PORT, "-d", L.DB,
                        "-t", "-A", "-c", sql], capture_output=True, text=True)
    return r.stdout.strip()


def emit(d):
    print("ETL_RESULT=" + json.dumps(d))


def main():
    # 1) gather fresh observations from every enabled survey
    obs, survey_rows = [], []
    for code, s in L.SURVEYS.items():
        if not s.get("enabled"):
            continue
        survey_rows.append((code, s["name"], s["region"], s["headline_ind"],
                            s["source_url"], s.get("sa", True), s["sort"]))
        for ind, horizon, year, period, val in s["parse"]():
            obs.append((code, ind, horizon, year, period, val))

    # 2) ensure schema + dimensions exist (idempotent; FK-safe for observations)
    if subprocess.run([L.PSQL, "-U", L.USER, "-h", L.HOST, "-p", L.PORT, "-d", L.DB,
                       "-f", SCHEMA_SQL], capture_output=True, text=True).returncode:
        emit({"survey": "pmi", "changed": False, "ok": False,
              "message": "schema apply failed"}); return

    tmp = tempfile.mkdtemp(prefix="pmi_etl_")
    ip = os.path.join(tmp, "ind.tsv")
    L.write_tsv(ip, [(c, lbl, srt, ip2, gu) for (c, lbl, srt, ip2, gu) in L.INDICATORS])
    sp = os.path.join(tmp, "survey.tsv"); L.write_tsv(sp, survey_rows)
    L.psql(["-c", "DROP TABLE IF EXISTS pmi.ind_stage; "
            "CREATE TABLE pmi.ind_stage (LIKE pmi.indicator INCLUDING DEFAULTS); "
            "DROP TABLE IF EXISTS pmi.survey_stage; "
            "CREATE TABLE pmi.survey_stage (LIKE pmi.survey INCLUDING DEFAULTS);"])
    L.copy("pmi.ind_stage", "indicator_code,label,sort,is_price,good_up", ip)
    L.copy("pmi.survey_stage", "survey_code,name,region,headline_ind,source_url,sa,sort", sp)
    L.psql(["-c",
        "INSERT INTO pmi.indicator SELECT * FROM pmi.ind_stage ON CONFLICT (indicator_code) DO UPDATE "
        "SET label=EXCLUDED.label, sort=EXCLUDED.sort, is_price=EXCLUDED.is_price, good_up=EXCLUDED.good_up; "
        "INSERT INTO pmi.survey SELECT * FROM pmi.survey_stage ON CONFLICT (survey_code) DO UPDATE "
        "SET name=EXCLUDED.name, region=EXCLUDED.region, headline_ind=EXCLUDED.headline_ind, "
        "source_url=EXCLUDED.source_url, sa=EXCLUDED.sa, sort=EXCLUDED.sort; "
        "DROP TABLE pmi.ind_stage; DROP TABLE pmi.survey_stage;"])

    # 3) stage observations, diff vs live, upsert
    op = os.path.join(tmp, "obs.tsv"); L.write_tsv(op, obs)
    L.psql(["-c", "DROP TABLE IF EXISTS pmi.obs_stage; "
            "CREATE TABLE pmi.obs_stage (LIKE pmi.observation INCLUDING DEFAULTS);"])
    L.copy("pmi.obs_stage", "survey_code,indicator_code,horizon,year,period,value", op)

    added = psql_scalar(
        "SELECT COALESCE(string_agg(x, ','),'') FROM ("
        "  SELECT DISTINCT s.survey_code||' '||s.year||'-'||lpad(substring(s.period from 2),2,'0') x"
        "  FROM pmi.obs_stage s WHERE NOT EXISTS ("
        "    SELECT 1 FROM pmi.observation o WHERE o.survey_code=s.survey_code"
        "      AND o.year=s.year AND o.period=s.period AND o.horizon=s.horizon)) q")
    updated = psql_scalar(
        "SELECT count(*) FROM pmi.obs_stage s JOIN pmi.observation o USING "
        "(survey_code,indicator_code,horizon,year,period) WHERE o.value IS DISTINCT FROM s.value")

    up = L.psql(["-c",
        "INSERT INTO pmi.observation (survey_code,indicator_code,horizon,year,period,value) "
        "SELECT survey_code,indicator_code,horizon,year,period,value FROM pmi.obs_stage "
        "ON CONFLICT (survey_code,indicator_code,horizon,year,period) DO UPDATE SET value=EXCLUDED.value; "
        "DROP TABLE pmi.obs_stage;"])
    if up.returncode:
        emit({"survey": "pmi", "changed": False, "ok": False,
              "message": "upsert failed: " + (up.stderr.strip()[:200])}); return

    added_list = [a for a in added.split(",") if a]
    updated = int(updated or 0)
    changed = bool(added_list) or updated > 0
    if added_list:
        msg = f"Added {len(added_list)} survey-month(s): {', '.join(sorted(added_list)[-3:])}"
        if updated:
            msg += f" · {updated} value{'s' if updated != 1 else ''} revised"
    elif updated:
        msg = f"No new month — {updated} value{'s' if updated != 1 else ''} revised"
    else:
        msg = "No changes — already up to date"
    emit({"survey": "pmi", "changed": changed, "added": sorted(added_list),
          "updated": updated, "message": msg})


if __name__ == "__main__":
    main()
