"""
Load regional Fed manufacturing surveys into econ_data :: pmi.

Free, primary-source stand-in for a national PMI (ISM / S&P are licensed and have
no free deep-history feed). Each survey is a seasonally-adjusted diffusion index
carrying the Prices Paid / Prices Received sub-indices that front-run CPI/PPI.

Design: a SURVEYS registry -- each entry knows how to fetch + parse its bank's
file into observation tuples (indicator_code, horizon, year, period, value). Add a
bank by adding one registry entry + parser; the schema/load path is shared.

Dependency-free (stdlib + psql \\copy), idempotent (applies schema, TRUNCATE +
reload). Run:  python load_pmi.py            # all enabled surveys
               python load_pmi.py phi ny     # a subset
"""
import os, sys, re, io, zipfile, tempfile, subprocess, urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PSQL = r"C:/PostgreSQL/bin/psql.exe"
DB, USER, HOST, PORT = "econ_data", "jarvis", "localhost", "5432"
import _env  # noqa: F401 -- loads PGPASSWORD from ingest/.env
SCHEMA_SQL = os.path.join(HERE, "..", "db", "09_pmi_schema.sql")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) econ-data ingest"}
MON = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
       "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}

# ── canonical indicators (shared across surveys) ────────────────────────────
#   code, label, sort, is_price, good_up
INDICATORS = [
    ("gen_activity",    "General activity",   10, False, True),
    ("new_orders",      "New orders",         20, False, True),
    ("shipments",       "Shipments",          30, False, True),
    ("unfilled_orders", "Unfilled orders",    40, False, True),
    ("delivery_time",   "Delivery time",      50, False, False),  # longer = supply stress
    ("inventories",     "Inventories",        60, False, True),
    ("supply_avail",    "Supply availability", 65, False, True),
    ("employment",      "Employment",         70, False, True),
    ("workweek",        "Avg workweek",       80, False, True),
    ("prices_paid",     "Prices paid",        90, True,  True),   # CPI/PPI tie
    ("prices_received", "Prices received",   100, True,  True),   # CPI/PPI tie
    ("capex",           "Capital spending",  110, False, True),
]

# Shared 2-letter indicator prefix map (same scheme across the Fed surveys).
IND2 = {"GA": "gen_activity", "NO": "new_orders", "SH": "shipments",
        "UO": "unfilled_orders", "DT": "delivery_time", "IV": "inventories",
        "AS": "supply_avail", "PP": "prices_paid", "PR": "prices_received",
        "NE": "employment", "AW": "workweek", "CE": "capex"}


# ── HTTP ────────────────────────────────────────────────────────────────────
def get(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)\
        .read().decode("utf-8", "replace")


def get_bytes(url, timeout=90):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


# Minimal dependency-free xlsx reader (some Fed ".xls" files are really xlsx zips).
# Returns a list of rows, each a list of cell string values (first sheet).
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def xlsx_rows(b):
    z = zipfile.ZipFile(io.BytesIO(b))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        t = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in t.findall(_X + "si"):
            shared.append("".join(n.text or "" for n in si.iter(_X + "t")))
    sheet = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
    t = ET.fromstring(z.read(sheet))
    out = []
    for row in t.iter(_X + "row"):
        cells = []
        for c in row.findall(_X + "c"):
            v = c.find(_X + "v")
            if v is None:
                cells.append("")
            elif c.get("t") == "s":
                cells.append(shared[int(v.text)])
            else:
                cells.append(v.text)
        out.append(cells)
    return out


def num(v):
    if v is None:
        return None
    s = str(v).replace(",", "").strip()
    if s in ("", ".", "#N/A", "NA", "N/A", "ND", "-"):
        return None
    try:
        float(s); return s
    except ValueError:
        return None


# ── Philadelphia Fed (MBOS) ─────────────────────────────────────────────────
# Diffusion-index CSV, SA, 1968->. Header: DATE,GAC,NOC,SHC,UOC,DTC,IVC,PPC,PRC,
# NEC,AWC,  GAF,NOF,SHF,UOF,DTF,IVF,PPF,PRF,NEF,AWF,  CEF
# column = {2-letter indicator}{C current | F future}; CEF = capex (future only).
PHI_URL = ("https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/"
           "MBOS/Historical-Data/Diffusion-Indexes/bos_dif.csv?sc_lang=en")
def parse_phi():
    # column = {2-letter indicator}{C|F}; date = Mon-YY (May-68 .. Dec-26).
    lines = [l for l in get(PHI_URL).splitlines() if l.strip()]
    hdr = [c.strip() for c in lines[0].split(",")]
    out = []
    for ln in lines[1:]:
        cells = [c.strip() for c in ln.split(",")]
        if not cells or "-" not in cells[0]:
            continue
        mon, yy = cells[0].split("-")
        if mon not in MON:
            continue
        yy = int(yy)
        year = 2000 + yy if yy <= 40 else 1900 + yy
        period = f"M{MON[mon]:02d}"
        for col, raw in zip(hdr[1:], cells[1:]):
            ind = IND2.get(col[:2].upper())
            horizon = col[2:3].upper()
            v = num(raw)
            if ind and horizon in ("C", "F") and v is not None:
                out.append((ind, horizon, year, period, v))
    return out


# ── New York Fed (Empire State) ─────────────────────────────────────────────
# Diffusion-index CSV, SA, 2001->. Columns {2-letter}{C|F}DISA (strip DISA);
# AS = supply availability. Date ISO month-end (2001-07-31).
NY_URL = ("https://www.newyorkfed.org/medialibrary/media/survey/empire/data/"
          "esms_seasonallyadjusted_diffusion.csv")


def parse_ny():
    lines = [l for l in get(NY_URL).splitlines() if l.strip()]
    hdr = [c.strip() for c in lines[0].split(",")]
    out = []
    for ln in lines[1:]:
        cells = [c.strip() for c in ln.split(",")]
        if not cells or cells[0].count("-") != 2:
            continue
        y, m, _ = cells[0].split("-")
        year, period = int(y), f"M{int(m):02d}"
        for col, raw in zip(hdr[1:], cells[1:]):
            code = col[:-4] if col.upper().endswith("DISA") else col
            ind = IND2.get(code[:2].upper())
            horizon = code[2:3].upper()
            v = num(raw)
            if ind and horizon in ("C", "F") and v is not None:
                out.append((ind, horizon, year, period, v))
    return out


# ── Dallas Fed (Texas Manufacturing Outlook Survey) ─────────────────────────
# SA index workbook (.xls that is really xlsx), 2004->. Current column = code,
# future = 'f'+code. Date Mon-YY. Headline = general business activity (bact).
DAL_URL = ("https://www.dallasfed.org/~/media/Documents/research/surveys/tmos/"
           "documents/index_sa.xls")
DAL_MAP = {"bact": "gen_activity", "vnwo": "new_orders", "vshp": "shipments",
           "ufil": "unfilled_orders", "dtm": "delivery_time", "fgi": "inventories",
           "prm": "prices_paid", "pfg": "prices_received", "nemp": "employment",
           "avgwk": "workweek", "cexp": "capex"}


def parse_dal():
    rows = xlsx_rows(get_bytes(DAL_URL))
    hdr = [str(c).strip() for c in rows[0]]
    out = []
    for cells in rows[1:]:
        cells = [str(c).strip() for c in cells]
        if not cells or "-" not in cells[0]:
            continue
        mon, yy = cells[0].split("-")
        if mon not in MON:
            continue
        yy = int(yy)
        year = 2000 + yy if yy <= 40 else 1900 + yy
        period = f"M{MON[mon]:02d}"
        for col, raw in zip(hdr[1:], cells[1:]):
            col = col.lower()
            if col in DAL_MAP:          # current (check before stripping 'f')
                ind, horizon = DAL_MAP[col], "C"
            elif col[:1] == "f" and col[1:] in DAL_MAP:
                ind, horizon = DAL_MAP[col[1:]], "F"
            else:
                continue
            v = num(raw)
            if v is not None:
                out.append((ind, horizon, year, period, v))
    return out


# ── Richmond Fed (Fifth District Survey of Manufacturing Activity) ──────────
# Historical xlsx, 1993->. Headline = sa_mfg_composite (SA). Components are NSA
# diffusion indexes (so YoY is the cleaner read than MoM). Date is an Excel
# serial. Prices are reported as expected %-change (different unit from the other
# surveys' diffusion) -> deliberately NOT mapped, to keep Prices Paid comparable.
RICH_URL = ("https://www.richmondfed.org/-/media/RichmondFedOrg/region_communities/"
            "regional_data_analysis/regional_economy/surveys_of_business_conditions/"
            "manufacturing/data/mfg_historicaldata.xlsx")
RICH_MAP = {"sa_mfg_composite": "gen_activity", "nsa_mfg_ship_c": "shipments",
            "nsa_mfg_new_orders_c": "new_orders", "nsa_mfg_bk_logs_c": "unfilled_orders",
            "nsa_mfg_vend_lead_c": "delivery_time", "nsa_mfg_emp_c": "employment",
            "nsa_mfg_workwk_c": "workweek", "nsa_mfg_fd_gds_inv_c": "inventories"}


def _excel_date(serial):
    d = date(1899, 12, 30) + timedelta(days=int(float(serial)))
    return d.year, f"M{d.month:02d}"


def parse_rich():
    rows = xlsx_rows(get_bytes(RICH_URL))
    hdr = [str(c).strip().lower() for c in rows[0]]
    out = []
    for cells in rows[1:]:
        cells = [str(c).strip() for c in cells]
        if not cells or not cells[0]:
            continue
        try:
            year, period = _excel_date(cells[0])
        except (ValueError, OverflowError):
            continue
        for col, raw in zip(hdr[1:], cells[1:]):
            ind = RICH_MAP.get(col)
            v = num(raw)
            if ind and v is not None:
                out.append((ind, "C", year, period, v))
    return out


# ── survey registry ─────────────────────────────────────────────────────────
#   code: dict(name, region, headline_ind, source_url, sort, parse, enabled, sa)
SURVEYS = {
    "phi": dict(name="Philadelphia Fed (MBOS)", region="Third District (PA / NJ / DE)",
                headline_ind="gen_activity", source_url=PHI_URL, sort=10,
                parse=parse_phi, enabled=True),
    "ny":  dict(name="New York Fed (Empire State)", region="New York State",
                headline_ind="gen_activity", source_url=NY_URL, sort=20,
                parse=parse_ny, enabled=True),
    "rich": dict(name="Richmond Fed (Fifth District)", region="5th District (VA / NC / SC / MD / WV / DC)",
                 headline_ind="gen_activity", source_url=RICH_URL, sort=25,
                 parse=parse_rich, enabled=True, sa=False),
    "dal": dict(name="Dallas Fed (Texas / TMOS)", region="Texas",
                headline_ind="gen_activity", source_url=DAL_URL, sort=30,
                parse=parse_dal, enabled=True),
}


# ── psql helpers ─────────────────────────────────────────────────────────────
def psql(args):
    return subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB] + args,
                          capture_output=True, text=True)


def cell(v):
    return "\\N" if v is None else str(v).replace("\\", " ").replace("\t", " ")\
        .replace("\n", " ").replace("\r", " ")


def write_tsv(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for rec in rows:
            f.write("\t".join(cell(v) for v in rec) + "\n")


def copy(table, cols, path):
    r = psql(["-c", f"\\copy {table} ({cols}) FROM '{path}' WITH (FORMAT text, NULL '\\N')"])
    if r.returncode:
        raise SystemExit(f"\\copy {table} failed: {r.stderr}")
    print(f"  copied -> {table}: {r.stdout.strip()}")


def main():
    want = [a for a in sys.argv[1:] if not a.startswith("-")]
    codes = [c for c in SURVEYS if (not want or c in want) and SURVEYS[c]["enabled"]]
    if not codes:
        raise SystemExit("no matching enabled surveys")

    survey_rows, obs_rows = [], []
    for code in codes:
        s = SURVEYS[code]
        recs = s["parse"]()
        print(f"{code}: {len(recs)} observations")
        survey_rows.append((code, s["name"], s["region"], s["headline_ind"],
                            s["source_url"], s.get("sa", True), s["sort"]))
        for ind, horizon, year, period, val in recs:
            obs_rows.append((code, ind, horizon, year, period, val))

    ind_rows = [(c, lbl, srt, ip, gu) for (c, lbl, srt, ip, gu) in INDICATORS]

    r = psql(["-f", SCHEMA_SQL])
    if r.returncode:
        raise SystemExit(f"schema apply failed: {r.stderr}")

    tmp = tempfile.mkdtemp(prefix="pmi_")
    ip = os.path.join(tmp, "ind.tsv");    write_tsv(ip, ind_rows)
    sp = os.path.join(tmp, "survey.tsv"); write_tsv(sp, survey_rows)
    op = os.path.join(tmp, "obs.tsv");    write_tsv(op, obs_rows)

    # Dimensions are small + stable -> upsert via stage tables (safe on re-run).
    psql(["-c", "DROP TABLE IF EXISTS pmi.ind_stage; "
          "CREATE TABLE pmi.ind_stage (LIKE pmi.indicator INCLUDING DEFAULTS); "
          "DROP TABLE IF EXISTS pmi.survey_stage; "
          "CREATE TABLE pmi.survey_stage (LIKE pmi.survey INCLUDING DEFAULTS);"])
    copy("pmi.ind_stage", "indicator_code,label,sort,is_price,good_up", ip)
    copy("pmi.survey_stage", "survey_code,name,region,headline_ind,source_url,sa,sort", sp)
    psql(["-c",
        "INSERT INTO pmi.indicator SELECT * FROM pmi.ind_stage "
        "ON CONFLICT (indicator_code) DO UPDATE SET label=EXCLUDED.label, sort=EXCLUDED.sort, "
        "is_price=EXCLUDED.is_price, good_up=EXCLUDED.good_up; "
        "INSERT INTO pmi.survey SELECT * FROM pmi.survey_stage "
        "ON CONFLICT (survey_code) DO UPDATE SET name=EXCLUDED.name, region=EXCLUDED.region, "
        "headline_ind=EXCLUDED.headline_ind, source_url=EXCLUDED.source_url, sa=EXCLUDED.sa, sort=EXCLUDED.sort; "
        "DROP TABLE pmi.ind_stage; DROP TABLE pmi.survey_stage;"])

    # Reload only the surveys in this run (subset-safe), after dims exist (FK).
    psql(["-c", "DELETE FROM pmi.observation WHERE survey_code = ANY (string_to_array('"
          + ",".join(codes) + "', ','));"])
    copy("pmi.observation", "survey_code,indicator_code,horizon,year,period,value", op)

    r = psql(["-c",
        "SELECT survey_code, min(year) a, max(year) b, count(*) n, "
        "count(DISTINCT indicator_code) ind FROM pmi.observation GROUP BY survey_code ORDER BY survey_code;"])
    print(r.stdout.strip())
    print("Done.")


if __name__ == "__main__":
    main()
