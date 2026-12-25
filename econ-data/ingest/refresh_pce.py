"""
Incremental PCE refresh (the "Run ETL" button for PCE).

BEA NIPA monthly tables 2.8.5 (dollars, measure 'D') and 2.8.4 (price index,
measure 'P'). The BEA API only serves whole series (Year=ALL), so we fetch the
same payload as the full loader but UPSERT instead of truncating, and report
the diff. The `pce.line` dimension is static; we leave it untouched.

    python refresh_pce.py
"""
import os, sys, tempfile, subprocess
import _etl as E
import load_pce as P   # reuse BEA fetch + obs_rows + key handling


def main():
    try:
        spend = P.fetch("T20805")
        price = P.fetch("T20804")
    except Exception as ex:
        code = getattr(ex, "code", None)
        if code == 503:
            print("BEA API is temporarily unavailable (503) — try again shortly.")
        else:
            print(f"BEA fetch failed: {ex}")
        sys.exit(1)
    obs = P.obs_rows(spend, "D") + P.obs_rows(price, "P")   # (line, measure, year, period, value)
    print(f"BEA: {len(spend)} spend + {len(price)} price rows → {len(obs)} observations")

    tmp = tempfile.mkdtemp(prefix="pce_etl_")
    path = os.path.join(tmp, "stage.tsv").replace(os.sep, "/")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for rec in obs:
            f.write("\t".join(E._cell(v) for v in rec) + "\n")

    stage = "pce.obs_stage"
    E.psql(f"DROP TABLE IF EXISTS {stage}; CREATE TABLE {stage} (LIKE pce.observation INCLUDING DEFAULTS);")
    cp = subprocess.run([E.PSQL, "-U", E.USER, "-h", E.HOST, "-p", E.PORT, "-d", E.DB,
                         "-c", f"\\copy {stage} (line_number,measure,year,period,value) "
                               f"FROM '{path}' WITH (FORMAT text, NULL '\\N')"],
                        capture_output=True, text=True)
    if cp.returncode:
        E.psql(f"DROP TABLE IF EXISTS {stage};")
        raise E.EtlError("stage copy failed: " + (cp.stderr.strip() or cp.stdout.strip()))

    tgt = "pce.observation"
    # new months judged on the headline dollar line (line 1, measure D)
    added_rows = E.psql_scalar(
        f"SELECT COALESCE(string_agg(DISTINCT s.year||'-'||lpad(substring(s.period from 2),2,'0'), ','),'') "
        f"FROM {stage} s LEFT JOIN {tgt} t USING (line_number,measure,year,period) "
        f"WHERE t.line_number IS NULL AND s.line_number=1 AND s.measure='D' AND s.period BETWEEN 'M01' AND 'M12'")
    updated = E.psql_scalar(
        f"SELECT count(*) FROM {stage} s JOIN {tgt} t USING (line_number,measure,year,period) "
        f"WHERE t.value IS DISTINCT FROM s.value")

    up = E.psql(f"INSERT INTO {tgt} (line_number,measure,year,period,value) "
                f"SELECT line_number,measure,year,period,value FROM {stage} "
                f"ON CONFLICT (line_number,measure,year,period) DO UPDATE SET value=EXCLUDED.value;")
    E.psql(f"DROP TABLE IF EXISTS {stage};")
    if up.returncode:
        raise E.EtlError("upsert failed: " + (up.stderr.strip() or up.stdout.strip()))

    added = sorted([a for a in added_rows.split(",") if a], key=E.ord_ym) if added_rows else []
    E.finish("pce", {"added": added, "updated": int(updated or 0),
                     "latest": added[-1] if added else None})


if __name__ == "__main__":
    main()
