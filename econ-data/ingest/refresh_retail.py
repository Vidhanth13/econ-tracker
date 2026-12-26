"""
Incremental 'Run ETL' refresh for US Census retail sales.

The source is a single whole-history workbook, so refresh re-fetches it, upserts
(no TRUNCATE), diffs new months and revised values against the live table, and
emits ETL_RESULT for /api/etl. Reuses the parser in load_retail.py.
"""
import os, json, tempfile, subprocess
import _env  # noqa: F401 -- loads PGPASSWORD from ingest/.env
import load_retail as L

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_SQL = os.path.join(HERE, "..", "db", "10_retail_schema.sql")


def psql_scalar(sql):
    r = subprocess.run([L.PSQL, "-U", L.USER, "-h", L.HOST, "-p", L.PORT, "-d", L.DB,
                        "-t", "-A", "-c", sql], capture_output=True, text=True)
    return r.stdout.strip()


def emit(d):
    print("ETL_RESULT=" + json.dumps(d))


def main():
    cats, obs = L.parse()

    if subprocess.run([L.PSQL, "-U", L.USER, "-h", L.HOST, "-p", L.PORT, "-d", L.DB,
                       "-f", SCHEMA_SQL], capture_output=True, text=True).returncode:
        emit({"survey": "retail", "changed": False, "ok": False, "message": "schema apply failed"}); return

    tmp = tempfile.mkdtemp(prefix="retail_etl_")
    cat_rows = [(code, name, naics, is_total, lvl, srt)
                for code, (name, naics, is_total, lvl, srt) in cats.items()]
    cp = os.path.join(tmp, "cat.tsv"); L.write_tsv(cp, cat_rows)
    op = os.path.join(tmp, "obs.tsv"); L.write_tsv(op, obs)

    # upsert category dim via stage
    L.psql(["-c", "DROP TABLE IF EXISTS retail.cat_stage; "
            "CREATE TABLE retail.cat_stage (LIKE retail.category INCLUDING DEFAULTS);"])
    L.copy("retail.cat_stage", "category_code,name,naics,is_total,display_level,sort", cp)
    L.psql(["-c",
        "INSERT INTO retail.category SELECT * FROM retail.cat_stage ON CONFLICT (category_code) DO UPDATE "
        "SET name=EXCLUDED.name, naics=EXCLUDED.naics, is_total=EXCLUDED.is_total, "
        "display_level=EXCLUDED.display_level, sort=EXCLUDED.sort; DROP TABLE retail.cat_stage;"])

    # stage observations, diff, upsert
    L.psql(["-c", "DROP TABLE IF EXISTS retail.obs_stage; "
            "CREATE TABLE retail.obs_stage (LIKE retail.observation INCLUDING DEFAULTS);"])
    L.copy("retail.obs_stage", "category_code,seasonal,year,period,value", op)

    added = psql_scalar(
        "SELECT COALESCE(string_agg(x, ','),'') FROM ("
        "  SELECT DISTINCT s.year||'-'||lpad(substring(s.period from 2),2,'0') x"
        "  FROM retail.obs_stage s WHERE NOT EXISTS ("
        "    SELECT 1 FROM retail.observation o WHERE o.category_code=s.category_code"
        "      AND o.seasonal=s.seasonal AND o.year=s.year AND o.period=s.period)) q")
    updated = psql_scalar(
        "SELECT count(*) FROM retail.obs_stage s JOIN retail.observation o USING "
        "(category_code,seasonal,year,period) WHERE o.value IS DISTINCT FROM s.value")

    up = L.psql(["-c",
        "INSERT INTO retail.observation (category_code,seasonal,year,period,value) "
        "SELECT category_code,seasonal,year,period,value FROM retail.obs_stage "
        "ON CONFLICT (category_code,seasonal,year,period) DO UPDATE SET value=EXCLUDED.value; "
        "DROP TABLE retail.obs_stage;"])
    if up.returncode:
        emit({"survey": "retail", "changed": False, "ok": False,
              "message": "upsert failed: " + up.stderr.strip()[:200]}); return

    added_list = sorted(a for a in added.split(",") if a)
    updated = int(updated or 0)
    changed = bool(added_list) or updated > 0
    MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    def lbl(ym):
        y, m = ym.split("-"); return f"{MONTHS[int(m)]} {y}"
    if added_list:
        msg = f"Added {lbl(added_list[-1])}"
        if len(added_list) > 1:
            msg += f" (+{len(added_list)} months)"
        if updated:
            msg += f" · {updated} value{'s' if updated != 1 else ''} revised"
    elif updated:
        msg = f"No new month — {updated} value{'s' if updated != 1 else ''} revised"
    else:
        msg = "No changes — already up to date"
    emit({"survey": "retail", "changed": changed, "added": added_list, "updated": updated, "message": msg})


if __name__ == "__main__":
    main()
