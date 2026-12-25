"""
Incremental CPI refresh (the "Run ETL" button for CPI).

Fetches BLS CPI current data (survey "cu", area 0000 = US city average),
upserts only rows for known series since the target year, and emits an
ETL_RESULT diff. No TRUNCATE — history is left intact.

    python refresh_cpi.py            # catch-up: current-year data only
    python refresh_cpi.py --since 2023   # deeper re-pull (revisions)
"""
import _etl as E

BASE = "cu"
AREA = "0000"                       # US city average
CURRENT_FALLBACK = "cu.data.0.Current"


def main():
    since = E.parse_since(E.datetime.now().year)
    keep = E.known_series("cpi")
    print(f"known cpi series: {len(keep)} · since={since}")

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
    diff = E.upsert_observations("cpi", obs)

    # Refresh consensus/surprise ONLY when a new CPI month actually landed (that
    # is the only time it changes), and only the recent window — a full 2015→now
    # backfill is ~70s, the current-year window is ~3s. Best-effort; never blocks.
    if diff.get("added"):
        try:
            import os, sys, subprocess
            subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "load_releases.py"),
                            str(E.datetime.now().year)],
                           capture_output=True, text=True, timeout=60)
        except Exception as ex:
            print(f"  releases refresh skipped: {ex}")

    E.finish("cpi", diff)


if __name__ == "__main__":
    main()
