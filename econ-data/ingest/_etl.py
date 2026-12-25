"""
Shared helpers for the incremental ("Run ETL") loaders.

Unlike the full-rebuild loaders (load_cpi/ppi/jolts/pce/ces.py — TRUNCATE +
re-fetch every history file), the refresh_*.py loaders upsert ONLY recent data
and emit a machine-readable diff the backend /api/etl endpoint parses:

    ETL_RESULT={"survey":"cpi","changed":true,"added":["2026-11"],
                "updated":42,"latest":"2026-11","message":"Added Nov 2026 (+42 values)"}

Design notes
------------
* BLS flat files are whole-history, but each survey publishes a small
  ".Current" data file (recent values only). We fetch that for the default
  catch-up; a `--since YYYY` older than the current year falls back to the full
  history files, filtered by year.
* Observation tables have an FK to their series dimension, so we only upsert
  rows whose series_id already exists in the DB (new categories are rare and a
  full rebuild handles them). No TRUNCATE — existing data is never at risk.
* No psycopg dependency: everything goes through psql \\copy, like the other
  loaders.
"""
import os, re, sys, json, tempfile, subprocess, urllib.request
from datetime import datetime

import _env  # noqa: F401 — populates os.environ from ingest/.env (BLS_UA, PGPASSWORD)

try:
    sys.stdout.reconfigure(encoding="utf-8")   # Windows console defaults to cp1252
except Exception:
    pass

PSQL = r"C:/PostgreSQL/bin/psql.exe"
DB, USER, HOST, PORT = "econ_data", "jarvis", "localhost", "5432"
MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# BLS 403s any request without a descriptive contact User-Agent. It is kept in
# ingest/.env (git-ignored) rather than hardcoded in source.
UA = os.environ.get("BLS_UA", "").strip()


class EtlError(Exception):
    pass


def require_ua():
    if not UA:
        raise EtlError("BLS_UA is not set in ingest/.env — BLS needs a descriptive "
                       "User-Agent with a contact or it returns 403.")


# ── HTTP ────────────────────────────────────────────────────────────────────
def fetch(url, timeout=120):
    require_ua()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")


def listing(base):
    """Directory listing for a BLS time.series survey base (e.g. 'cu')."""
    return fetch(f"https://download.bls.gov/pub/time.series/{base}/")


def data_files(base, since_year, current_only_fallback=None):
    """
    Pick which data files to fetch. Default (since_year >= current year): just
    the small ".Current" file(s) when the survey publishes one (CPI/PPI do).
    Surveys with no .Current (e.g. JOLTS), or a deeper `--since`, fall back to
    the full history files — rows are still year-filtered downstream, so the
    result is identical, just a heavier fetch.
    """
    html = listing(base)
    allfiles = sorted(set(re.findall(rf'{base}\.data\.[^\s"<>]+', html)))
    allfiles = [f for f in allfiles if not f.endswith(".txt")]
    current = [f for f in allfiles if f.lower().endswith(".current")]
    history = [f for f in allfiles if not f.lower().endswith(".current")]
    if since_year >= datetime.now().year:
        if current:
            return current
        if current_only_fallback:
            return [current_only_fallback]
        return history            # no Current file for this survey — use history
    return history                # deep refresh


def rows_tsv(text):
    """Yield dict rows from a tab-separated BLS flat file."""
    lines = text.splitlines()
    hdr = [h.strip() for h in lines[0].split("\t")]
    for ln in lines[1:]:
        if not ln.strip():
            continue
        cells = [c.strip() for c in ln.split("\t")]
        cells += [""] * (len(hdr) - len(cells))
        yield dict(zip(hdr, cells))


# ── psql ──────────────────────────────────────────────────────────────────
def psql(sql, capture=True):
    return subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB, "-c", sql],
                          capture_output=True, text=True)


def psql_scalar(sql):
    r = subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB,
                        "-t", "-A", "-c", sql], capture_output=True, text=True)
    return r.stdout.strip()


def _cell(v):
    if v is None or v == "":
        return "\\N"
    return str(v).replace("\\", " ").replace("\t", " ").replace("\n", " ").replace("\r", " ")


def ord_ym(ym):
    y, m = ym.split("-"); return int(y) * 12 + int(m)


def ym(year, period):
    return f"{int(year)}-{int(period[1:]):02d}"


def month_label(ym_str):
    y, m = ym_str.split("-"); return f"{MONTHS[int(m)]} {y}"


# ── generic BLS observation upsert with diff ───────────────────────────────
def known_series(schema):
    out = subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB,
                          "-c", f"COPY (SELECT series_id FROM {schema}.series) TO STDOUT"],
                         capture_output=True, text=True).stdout
    return set(l.strip() for l in out.splitlines() if l.strip())


def upsert_observations(schema, obs):
    """
    obs: iterable of (series_id, year:int, period, value|None, footnote|None).
    Stages to a temp table, computes added/updated diff vs the live table, then
    upserts. Returns dict(added=[ym...], updated=int, latest=ym|None).
    """
    tmp = tempfile.mkdtemp(prefix=f"{schema}_etl_")
    path = os.path.join(tmp, "stage.tsv").replace(os.sep, "/")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for rec in obs:
            f.write("\t".join(_cell(v) for v in rec) + "\n")

    stage = f"{schema}.obs_stage"
    psql(f"DROP TABLE IF EXISTS {stage}; "
         f"CREATE TABLE {stage} (LIKE {schema}.observation INCLUDING DEFAULTS);")
    cp = subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB,
                         "-c", f"\\copy {stage} (series_id,year,period,value,footnote_codes) "
                               f"FROM '{path}' WITH (FORMAT text, NULL '\\N')"],
                        capture_output=True, text=True)
    if cp.returncode:
        psql(f"DROP TABLE IF EXISTS {stage};")
        raise EtlError("stage copy failed: " + (cp.stderr.strip() or cp.stdout.strip()))

    tgt = f"{schema}.observation"
    added_rows = psql_scalar(
        f"SELECT COALESCE(string_agg(DISTINCT s.year||'-'||lpad(substring(s.period from 2),2,'0'), ','),'') "
        f"FROM {stage} s LEFT JOIN {tgt} t USING (series_id,year,period) "
        f"WHERE t.series_id IS NULL AND s.period BETWEEN 'M01' AND 'M12'")
    updated = psql_scalar(
        f"SELECT count(*) FROM {stage} s JOIN {tgt} t USING (series_id,year,period) "
        f"WHERE t.value IS DISTINCT FROM s.value")

    up = psql(f"INSERT INTO {tgt} (series_id,year,period,value,footnote_codes) "
              f"SELECT series_id,year,period,value,footnote_codes FROM {stage} "
              f"ON CONFLICT (series_id,year,period) DO UPDATE "
              f"SET value=EXCLUDED.value, footnote_codes=EXCLUDED.footnote_codes;")
    if up.returncode:
        psql(f"DROP TABLE IF EXISTS {stage};")
        raise EtlError("upsert failed: " + (up.stderr.strip() or up.stdout.strip()))
    psql(f"DROP TABLE IF EXISTS {stage};")

    added = sorted([a for a in added_rows.split(",") if a], key=ord_ym) if added_rows else []
    return {"added": added, "updated": int(updated or 0),
            "latest": added[-1] if added else None}


def finish(survey, diff, latest_in_db=None):
    """Build the standard result dict from an upsert diff and emit it."""
    added, updated = diff.get("added", []), diff.get("updated", 0)
    latest = diff.get("latest") or latest_in_db
    changed = bool(added) or updated > 0
    if added:
        msg = f"Added {month_label(added[-1])}"
        if len(added) > 1:
            msg += f" (+{len(added)} months)"
        if updated:
            msg += f" · {updated} value{'s' if updated != 1 else ''} revised"
    elif updated:
        msg = f"No new month — {updated} value{'s' if updated != 1 else ''} revised"
    else:
        msg = "No changes — already up to date"
    emit({"survey": survey, "changed": changed, "added": added,
          "updated": updated, "latest": latest, "message": msg})


def emit(d):
    print("ETL_RESULT=" + json.dumps(d))


def parse_since(default_year):
    """Read --since YYYY from argv; default to the current year (catch-up only)."""
    for a in sys.argv[1:]:
        m = re.match(r"--since[=\s]?(\d{4})", a)
        if m:
            return int(m.group(1))
        if a.isdigit() and len(a) == 4:
            return int(a)
    return default_year
