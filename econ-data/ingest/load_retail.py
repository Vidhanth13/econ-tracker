"""
Load US Census Monthly Retail Trade into econ_data :: retail.

Source: one keyless history workbook (no API key, unlike the Census API):
  https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx
One sheet per year (1992->). Each sheet has a month-header row, then a
NOT ADJUSTED block and an ADJUSTED (seasonally adjusted) block; rows are
categories (NAICS code + name) plus the headline aggregates, columns the
months. Values are $ millions. (S) = suppressed -> NULL.

Dependency-free (stdlib + psql \\copy). Idempotent (apply schema, truncate,
reload). Run:  python load_retail.py
"""
import os, re, io, zipfile, tempfile, subprocess, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
PSQL = r"C:/PostgreSQL/bin/psql.exe"
DB, USER, HOST, PORT = "econ_data", "jarvis", "localhost", "5432"
import _env  # noqa: F401 -- loads PGPASSWORD from ingest/.env
SCHEMA_SQL = os.path.join(HERE, "..", "db", "10_retail_schema.sql")

URL = "https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) econ-data ingest"}
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
       "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


# ── xlsx (column-aware, sheet by name) ──────────────────────────────────────
def _colnum(ref):
    s = 0
    for c in re.match(r"[A-Z]+", ref).group(0):
        s = s * 26 + (ord(c) - 64)
    return s - 1


def load_book():
    b = urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=90).read()
    z = zipfile.ZipFile(io.BytesIO(b))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        t = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in t.findall(X + "si"):
            shared.append("".join(n.text or "" for n in si.iter(X + "t")))
    wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
    sheets = {}
    for name, rid in re.findall(r'<sheet[^>]*name="([^"]+)"[^>]*r:id="(rId\d+)"', wb):
        m = re.search(r'Id="' + rid + r'"[^>]*Target="([^"]+)"', rels)
        if m:
            sheets[name] = "xl/" + m.group(1).replace("../", "")
    return z, shared, sheets


def read_sheet(z, shared, path):
    t = ET.fromstring(z.read(path))
    rows = {}
    for row in t.iter(X + "row"):
        rn = int(row.get("r"))
        cells = {}
        for c in row.findall(X + "c"):
            v = c.find(X + "v")
            if v is None:
                continue
            cells[_colnum(c.get("r"))] = shared[int(v.text)] if c.get("t") == "s" else v.text
        if cells:
            rows[rn] = cells
    return rows


def num(v):
    if v is None:
        return None
    s = str(v).replace(",", "").strip()
    if s in ("", "(S)", "(NA)", "(D)", "NA", "N/A", "-", "(Z)"):
        return None
    try:
        float(s); return s
    except ValueError:
        return None


# headline aggregates (blank NAICS) -> stable synthetic codes
def total_code(name):
    s = re.sub(r"[^a-z0-9]", "", name.lower())
    if s.startswith("retailandfoodservices"):
        return "TOTAL"
    if s.startswith("retailsalesandfoodservicesexcl"):
        mv, gas = "motorvehicle" in s, "gasoline" in s
        return "TOT_EXMVGAS" if (mv and gas) else "TOT_EXMV" if mv else "TOT_EXGAS" if gas else "TOT_EXOTH"
    if s.startswith("retailsalestotal"):
        return "RETAIL_EXMV" if "excl" in s else "RETAIL"
    if s.startswith("gafo"):
        return "GAFO"
    return None


def disp_level(naics):
    digits = re.match(r"\d+", naics or "")
    return max(0, len(digits.group(0)) - 2) if digits else 1


def month_cols(hdr):
    """Map column index -> (year, monthnum) from a header row like 'Jan. 2026'."""
    out = {}
    for col, val in hdr.items():
        m = re.match(r"([A-Za-z]{3})\w*\.?\s*(\d{4})", str(val).strip())
        if m and m.group(1).lower() in MON:
            out[col] = (int(m.group(2)), MON[m.group(1).lower()])
    return out


def parse():
    z, shared, sheets = load_book()
    years = sorted((n for n in sheets if re.fullmatch(r"\d{4}", n)), reverse=True)
    cats = {}          # code -> (name, naics, is_total, level, sort)
    obs = []           # (code, seasonal, year, 'M%02d', value)
    sort_seq = [0]

    for yr in years:
        rows = read_sheet(z, shared, sheets[yr])
        rn_sorted = sorted(rows)
        # locate the NOT ADJUSTED / ADJUSTED markers (col B text)
        na_row = sa_row = None
        for rn in rn_sorted:
            b = str(rows[rn].get(1, "")).strip().upper()
            if b.startswith("NOT ADJUSTED"):
                na_row = rn
            elif b.startswith("ADJUSTED") and sa_row is None and na_row is not None:
                sa_row = rn
        if na_row is None:
            continue
        # header row = the nearest row above NOT ADJUSTED carrying month cells
        hdr = None
        for rn in range(na_row - 1, na_row - 5, -1):
            if rn in rows and month_cols(rows[rn]):
                hdr = month_cols(rows[rn]); break
        if not hdr:
            continue

        def emit_block(start, end, seasonal):
            for rn in rn_sorted:
                if rn <= start or (end and rn >= end):
                    continue
                cells = rows[rn]
                naics = str(cells.get(0, "")).strip()
                name = str(cells.get(1, "")).strip()
                if not name:
                    continue
                code = naics if naics else total_code(name)
                if not code:
                    continue   # footnote / stray text row
                vals = [(c, num(cells.get(c))) for c in hdr]
                if not any(v is not None for _, v in vals):
                    continue   # no data (e.g. fully suppressed) -> skip row
                if code not in cats:
                    sort_seq[0] += 1
                    cats[code] = (name, naics or None, not naics,
                                  0 if not naics else disp_level(naics), sort_seq[0])
                for c, v in vals:
                    if v is not None:
                        y, mo = hdr[c]
                        obs.append((code, seasonal, y, f"M{mo:02d}", v))

        emit_block(na_row, sa_row, "N")
        if sa_row:
            emit_block(sa_row, None, "S")

    return cats, obs


# ── psql helpers ─────────────────────────────────────────────────────────────
def psql(args):
    return subprocess.run([PSQL, "-U", USER, "-h", HOST, "-p", PORT, "-d", DB] + args,
                          capture_output=True, text=True)


def cell(v):
    return "\\N" if v is None else str(v).replace("\\", " ").replace("\t", " ").replace("\n", " ").replace("\r", " ")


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
    cats, obs = parse()
    print(f"parsed {len(cats)} categories, {len(obs)} observations")

    r = psql(["-f", SCHEMA_SQL])
    if r.returncode:
        raise SystemExit(f"schema apply failed: {r.stderr}")

    cat_rows = [(code, name, naics, is_total, lvl, srt)
                for code, (name, naics, is_total, lvl, srt) in cats.items()]
    tmp = tempfile.mkdtemp(prefix="retail_")
    cp = os.path.join(tmp, "cat.tsv"); write_tsv(cp, cat_rows)
    op = os.path.join(tmp, "obs.tsv"); write_tsv(op, obs)

    psql(["-c", "TRUNCATE retail.observation, retail.category CASCADE;"])
    copy("retail.category", "category_code,name,naics,is_total,display_level,sort", cp)
    copy("retail.observation", "category_code,seasonal,year,period,value", op)

    r = psql(["-c", "SELECT seasonal, min(year) a, max(year) b, count(*) n, "
              "count(DISTINCT category_code) cats FROM retail.observation GROUP BY seasonal ORDER BY seasonal;"])
    print(r.stdout.strip())
    print("Done.")


if __name__ == "__main__":
    main()
