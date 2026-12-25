"""
Incremental JOLTS refresh (the "Run ETL" button for JOLTS).

BLS Job Openings and Labor Turnover Survey (survey "jt"). JOLTS publishes no
".Current" file, so catch-up fetches the history files and keeps only rows for
known series since the target year. Upsert, no TRUNCATE.

    python refresh_jolts.py           # catch-up (recent years)
    python refresh_jolts.py --since 2022
"""
import _etl as E

BASE = "jt"


def main():
    # JOLTS releases lag ~2 months; pull a 2-year window by default so a new
    # print and any revisions land even early in a calendar year.
    since = E.parse_since(E.datetime.now().year - 1)
    keep = E.known_series("jolts")
    print(f"known jolts series: {len(keep)} · since={since}")

    files = E.data_files(BASE, since)
    print(f"data files: {len(files)}")

    obs, seen = [], set()
    for df in files:
        n = 0
        try:
            text = E.fetch(f"https://download.bls.gov/pub/time.series/{BASE}/{df}")
        except Exception as ex:
            print(f"  {df}: fetch error {ex}")
            continue
        for r in E.rows_tsv(text):
            sid = r["series_id"].strip()
            if sid not in keep:
                continue
            yr = r["year"].strip()
            if not yr.isdigit() or int(yr) < since:
                continue
            key = (sid, yr, r["period"].strip())
            if key in seen:
                continue
            seen.add(key)
            val = r["value"].strip()
            obs.append((sid, int(yr), r["period"].strip(),
                        None if val in ("", "-") else val, r.get("footnote_codes") or None))
            n += 1
        print(f"  {df}: +{n}")

    print(f"staged {len(obs)} rows")
    diff = E.upsert_observations("jolts", obs)
    E.finish("jolts", diff)


if __name__ == "__main__":
    main()
