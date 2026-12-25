"""
Incremental PPI refresh (the "Run ETL" button for PPI).

BLS Producer Price Index (survey "wp"), US-level (no area dimension). Upserts
only rows for known series since the target year, emits an ETL_RESULT diff.
No TRUNCATE.

    python refresh_ppi.py            # catch-up: current-year data only
    python refresh_ppi.py --since 2023
"""
import _etl as E

BASE = "wp"
CURRENT_FALLBACK = "wp.data.0.Current"


def main():
    since = E.parse_since(E.datetime.now().year)
    keep = E.known_series("ppi")
    print(f"known ppi series: {len(keep)} · since={since}")

    files = E.data_files(BASE, since, CURRENT_FALLBACK)
    print(f"data files: {files}")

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
        print(f"  {df}: +{n} candidate rows")

    print(f"staged {len(obs)} rows")
    diff = E.upsert_observations("ppi", obs)
    E.finish("ppi", diff)


if __name__ == "__main__":
    main()
