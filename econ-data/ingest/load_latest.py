"""
Fast incremental CES load — the "Run ETL" button for NFP/CES.

Upserts only RECENT months for the series the NFP dashboard uses (headline,
private, earnings/hours, and the per-supersector employment series behind the
sector breakdown). Seconds, not the 12-min full reload. Existing history +
deep-industry detail are left intact; run load_ces.py for a full refresh.

Upsert is idempotent and emits an ETL_RESULT diff the /api/etl endpoint reads.

    python load_latest.py            # catch-up from 2024 (covers revisions)
    python load_latest.py --since 2022
"""
import re
import _etl as E

BASE = "ce"


def main():
    since = E.parse_since(2024)       # default window covers BLS annual revisions
    keep = E.known_series("ces")
    print(f"known ces series: {len(keep)} · since={since}")

    # curated file set: every per-supersector EMPLOYMENT file (ce.data.NNa.*) +
    # total-private hours & earnings (05b). Covers hero cards + sector breakdown.
    html = E.listing(BASE)
    datafiles = sorted(set(re.findall(r'(ce\.data\.\d+a\.[^"<> ]+)', html)))
    datafiles = [d for d in datafiles if not d.endswith(".Current")]
    datafiles += ["ce.data.05b.TotalPrivate.AllEmployeeHoursAndEarnings"]
    print(f"curated files: {len(datafiles)}")

    obs, seen = [], set()
    for df in datafiles:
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
    diff = E.upsert_observations("ces", obs)
    E.finish("ces", diff)


if __name__ == "__main__":
    main()
