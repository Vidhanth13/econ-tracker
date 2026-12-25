"""
Backfill the economic calendar with HISTORY from the TradingView calendar.

Forex Factory's public feed only serves last/this/next week, so load_calendar
can't reach older weeks. TradingView's calendar has full history with
actual/forecast/previous, and its `currency` field matches the convention
calendar.event already stores (country = 'USD'). We map and upsert so the app
can scroll back over past releases.

To avoid colliding with the live FF rolling window, we only backfill dates
older than ~8 days (FF owns the recent weeks).

    python backfill_calendar.py            # last 12 months of US history
    python backfill_calendar.py 24         # last 24 months
"""
import sys, os, json, tempfile, urllib.request, datetime as dt
import _etl as E

COUNTRIES = "US"                 # calendar app's default view is US (currency USD)
IMPACT = {1: "High", 0: "Medium", -1: "Low"}
TV = "https://economic-calendar.tradingview.com/events"


def fetch(d0, d1):
    url = f"{TV}?from={d0}T00:00:00.000Z&to={d1}T00:00:00.000Z&countries={COUNTRIES}"
    req = urllib.request.Request(url, headers={
        "Origin": "https://www.tradingview.com", "User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read()).get("result", [])


def windows(start, end, step_days=28):
    cur = start
    while cur < end:
        nxt = min(cur + dt.timedelta(days=step_days), end)
        yield cur.isoformat(), nxt.isoformat()
        cur = nxt


def main():
    months = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 12
    end = dt.date.today() - dt.timedelta(days=8)       # leave FF's rolling window alone
    start = dt.date.today() - dt.timedelta(days=months * 31)
    print(f"backfill {start} → {end} ({months} months, country {COUNTRIES})")

    seen, out = set(), []
    for d0, d1 in windows(start, end):
        try:
            evs = fetch(d0, d1)
        except Exception as e:
            print(f"  {d0}..{d1}: fetch fail {e}"); continue
        n = 0
        for e in evs:
            title = (e.get("title") or "").strip()
            cur = (e.get("currency") or "").strip()
            date = (e.get("date") or "").strip()
            if not title or not cur or not date:
                continue
            key = (cur, title, date)
            if key in seen:
                continue
            seen.add(key)
            out.append((date, cur, title, IMPACT.get(e.get("importance"), ""),
                        e.get("forecast"), e.get("previous"), e.get("actual")))
            n += 1
        print(f"  {d0}..{d1}: {len(evs)} events, +{n}")

    print(f"collected {len(out)} unique events")
    if not out:
        print('ETL_RESULT=' + json.dumps({"survey": "calendar", "changed": False, "added": [],
              "updated": 0, "latest": None, "message": "No history returned"}))
        return

    tmp = tempfile.mkdtemp(prefix="calbf_")
    path = os.path.join(tmp, "stage.tsv").replace(os.sep, "/")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for rec in out:
            f.write("\t".join(E._cell(v) for v in rec) + "\n")

    stage = "calendar.evt_bf_stage"
    E.psql(f"DROP TABLE IF EXISTS {stage}; CREATE TABLE {stage} "
           f"(event_at timestamptz, country text, title text, impact text, "
           f"forecast text, previous text, actual text);")
    import subprocess
    cp = subprocess.run([E.PSQL, "-U", E.USER, "-h", E.HOST, "-p", E.PORT, "-d", E.DB,
                         "-c", f"\\copy {stage} (event_at,country,title,impact,forecast,previous,actual) "
                               f"FROM '{path}' WITH (FORMAT text, NULL '\\N')"],
                        capture_output=True, text=True)
    if cp.returncode:
        E.psql(f"DROP TABLE IF EXISTS {stage};")
        raise E.EtlError("stage copy failed: " + (cp.stderr.strip() or cp.stdout.strip()))

    new_events = E.psql_scalar(
        f"SELECT count(*) FROM {stage} s LEFT JOIN calendar.event e USING (country,title,event_at) "
        f"WHERE e.id IS NULL")
    E.psql(f"INSERT INTO calendar.event (event_at,country,title,impact,forecast,previous,actual) "
           f"SELECT event_at,country,title,impact,NULLIF(forecast,''),NULLIF(previous,''),NULLIF(actual,'') "
           f"FROM {stage} "
           f"ON CONFLICT (country,title,event_at) DO UPDATE "
           f"SET impact=EXCLUDED.impact, forecast=EXCLUDED.forecast, "
           f"previous=EXCLUDED.previous, actual=COALESCE(EXCLUDED.actual, calendar.event.actual), "
           f"fetched_at=now();")
    E.psql(f"DROP TABLE IF EXISTS {stage};")

    added = int(new_events or 0)
    msg = f"Backfilled {added} past event{'s' if added != 1 else ''}" if added else "No new history — already backfilled"
    print('ETL_RESULT=' + json.dumps({"survey": "calendar", "changed": added > 0, "added": [],
          "updated": added, "latest": None, "message": msg}))


if __name__ == "__main__":
    main()
