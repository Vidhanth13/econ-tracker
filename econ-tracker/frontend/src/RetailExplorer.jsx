import { useEffect, useMemo, useState } from "react";

// Retail sales — US Census Monthly Retail Trade (MARTS). The hard read on
// consumer demand. Dollars, 1992->. Convention: SA for level & MoM, NSA for YoY.
// Pure DB -> API -> app, no LLM.
const j = (url) => fetch(url).then((r) => r.json());

const BLUE = "#58a6ff", GOOD = "#3fb950", BAD = "#f85149", HOT = "#f0883e", NEU = "#7d8590";
const ordOf = (ym) => { const [y, m] = ym.split("-").map(Number); return y * 12 + m; };
const fmtMoney = (m) => m == null ? "—"
  : Math.abs(m) >= 1e6 ? `$${(m / 1e6).toFixed(2)}T` : `$${(m / 1e3).toFixed(1)}B`;
const signed = (v, s = "%") => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(2) + s;
const growthColor = (v) => v == null ? NEU : v >= 0 ? GOOD : BAD;

export default function RetailExplorer() {
  const [ov, setOv] = useState(null);
  const [cats, setCats] = useState([]);
  const [bd, setBd] = useState(null);
  const [months, setMonths] = useState([]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [cat, setCat] = useState("TOTAL");
  const [measure, setMeasure] = useState("mom");     // level | mom | yoy
  const [sortBy, setSortBy] = useState("share");     // share | win | yoy
  const [lookback, setLookback] = useState(1);
  const [trend, setTrend] = useState(null);

  useEffect(() => { j("/api/retail/overview").then(setOv); j("/api/retail/categories").then(setCats); }, []);
  useEffect(() => { setBd(null); j(`/api/retail/breakdown?lookback=${lookback}`).then(setBd); }, [lookback]);
  useEffect(() => {
    j("/api/retail/months").then((m) => {
      setMonths(m);
      if (m.length) { setTo(m[m.length - 1].value); setFrom(m[Math.max(0, m.length - 61)].value); }
    });
  }, []);
  useEffect(() => {
    if (!from || !to) return;
    j(`/api/retail/trend?category=${cat}&measure=${measure}&from=${from}&to=${to}`).then(setTrend);
  }, [cat, measure, from, to]);

  const rows = bd?.rows || [];
  const shops = useMemo(() => {
    const r = rows.filter((x) => !x.is_total);    // real categories only (totals are the hero)
    if (sortBy === "win") return [...r].sort((a, b) => (b.win_pct ?? -99) - (a.win_pct ?? -99));
    if (sortBy === "yoy") return [...r].sort((a, b) => (b.yoy_pct ?? -99) - (a.yoy_pct ?? -99));
    return [...r].sort((a, b) => (b.share_pct ?? -1) - (a.share_pct ?? -1));
  }, [rows, sortBy]);
  const WIN = { 1: "1-month", 3: "3-month", 6: "6-month", 12: "12-month" };
  const catName = cats.find((c) => c.category_code === cat)?.name || cat;

  return (
    <div className="space-y-4">
      <div className="text-sm text-slate-400">
        US retail &amp; food-services sales · Census Monthly Retail Trade · dollars, seasonally adjusted
        {ov?.month_label && <span className="text-slate-500"> · {ov.month_label}</span>} ·
        the hard read on the consumer (~70% of the economy).
      </div>

      {/* Hero */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {(ov?.cards || []).map((c) => <HeroCard key={c.code} c={c} />)}
      </div>

      {/* Trend */}
      <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-5">
        <div className="flex items-center justify-between mb-3 flex-wrap gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <div className="text-lg font-medium">{catName}</div>
              <select value={cat} onChange={(e) => setCat(e.target.value)}
                className="bg-[#0d1117] border border-[#30363d] rounded-md px-2.5 py-1.5 text-sm min-w-[240px]">
                {cats.map((c) => (
                  <option key={c.category_code} value={c.category_code}>
                    {" ".repeat((c.display_level || 0) * 2)}{c.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {measure === "level" ? "sales level, $ (SA)" : measure === "mom" ? "month-over-month %, SA" : "year-over-year %, NSA"}
              {from && to && <span className="text-slate-600"> · {mlabel(months, from)} → {mlabel(months, to)}</span>}
            </div>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <div className="flex items-center gap-1 bg-[#0d1117] rounded-lg p-1 border border-[#1e2733]">
              {[["level", "Level $"], ["mom", "MoM %"], ["yoy", "YoY %"]].map(([m, lbl]) => (
                <button key={m} onClick={() => setMeasure(m)}
                  className={`px-2.5 py-1 rounded-md text-xs ${measure === m ? "bg-[#1f6feb] text-white" : "text-slate-400 hover:text-slate-200"}`}>{lbl}</button>
              ))}
            </div>
            <div className="flex items-center gap-1.5">
              <MonthSelect value={from} onChange={setFrom} options={months} />
              <span className="text-slate-600 text-sm">→</span>
              <MonthSelect value={to} onChange={setTo} options={months} />
            </div>
          </div>
        </div>
        <RetailLine points={trend?.points || []} measure={measure} />
      </div>

      {/* Breakdown */}
      <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-5">
        <div className="flex items-center justify-between mb-1 flex-wrap gap-2">
          <div className="flex items-center gap-3">
            <div className="text-lg font-medium">Where America shopped</div>
            <span className="text-xs text-slate-500">· {bd?.month_label || "…"} · total {fmtMoney(bd?.total)}/mo · {WIN[lookback]} window</span>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <div className="flex items-center gap-1 bg-[#0d1117] rounded-lg p-1 border border-[#1e2733]">
              {[[1, "1M"], [3, "3M"], [6, "6M"], [12, "12M"]].map(([lb, lbl]) => (
                <button key={lb} onClick={() => setLookback(lb)}
                  className={`px-2.5 py-1 rounded-md text-xs ${lookback === lb ? "bg-[#1f6feb] text-white" : "text-slate-400 hover:text-slate-200"}`}>{lbl}</button>
              ))}
            </div>
            <div className="flex items-center gap-1 bg-[#0d1117] rounded-lg p-1 border border-[#1e2733]">
              {[["share", "Share"], ["win", "Growth"], ["yoy", "YoY"]].map(([k, lbl]) => (
                <button key={k} onClick={() => setSortBy(k)}
                  className={`px-2.5 py-1 rounded-md text-xs ${sortBy === k ? "bg-[#30363d] text-white" : "text-slate-400 hover:text-slate-200"}`}>{lbl}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="text-xs text-slate-500 mb-4">
          <span className="text-slate-300">share</span> = % of total retail ·
          <span style={{ color: BLUE }}> growth {WIN[lookback]}</span> = sales change over the window (SA) ·
          <span className="text-slate-400"> YoY</span> = year-over-year (NSA) · click a row to chart it ↑
        </div>
        {bd === null ? <div className="text-slate-500 p-6 text-sm">Loading…</div>
          : <div className="space-y-1.5 max-h-[520px] overflow-y-auto pr-1">
              {shops.map((r) => (
                <button key={r.code} onClick={() => { setCat(r.code); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                  className={`group w-full text-left ${cat === r.code ? "bg-[#1f6feb1a] -mx-2 px-2 rounded-lg" : ""}`}>
                  <div className="flex items-center justify-between text-sm gap-3">
                    <span className={`truncate ${cat === r.code ? "text-white" : "text-slate-300 group-hover:text-white"}`}
                      style={{ paddingLeft: (r.display_level || 0) * 10 }}>{r.name}</span>
                    <span className="flex items-center gap-4 tabular-nums shrink-0 text-xs">
                      <span className="w-16 text-right text-slate-400">{fmtMoney(r.value)}</span>
                      <span className="w-12 text-right font-semibold text-slate-100">{r.share_pct?.toFixed(1)}%</span>
                      <span className="w-20 text-right" style={{ color: growthColor(r.win_pct) }}>{signed(r.win_pct)} win</span>
                      <span className="w-16 text-right text-slate-400">{signed(r.yoy_pct)}</span>
                    </span>
                  </div>
                </button>
              ))}
            </div>}
      </div>

      <div className="text-center text-slate-600 text-xs mt-2">econ_data · US Census Monthly Retail Trade (MARTS) · $ millions · SA level/MoM, NSA YoY · no LLM, pure DB → API → app</div>
    </div>
  );
}

const mlabel = (months, v) => months.find((m) => m.value === v)?.label || v;

function MonthSelect({ value, onChange, options }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className="bg-[#0d1117] border border-[#30363d] rounded-md px-2.5 py-1.5 text-sm">
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

function HeroCard({ c }) {
  return (
    <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-4">
      <div className="flex items-start justify-between">
        <div className="text-xs uppercase tracking-wide text-slate-500 leading-tight">{c.name}</div>
        <span className="w-2 h-2 rounded-full mt-1 shrink-0" style={{ background: growthColor(c.mom) }} />
      </div>
      <div className="text-3xl font-semibold tabular-nums mt-1 text-[#e6edf3]">{fmtMoney(c.level)}</div>
      <div className="text-xs tabular-nums mt-1">
        <span style={{ color: growthColor(c.mom) }}>{signed(c.mom)} MoM</span>
        <span className="text-slate-600"> · {signed(c.yoy)} YoY</span>
      </div>
    </div>
  );
}

// Line chart: level ($) or % with a zero line for the % measures.
function RetailLine({ points, measure }) {
  const [hover, setHover] = useState(null);
  const W = 900, H = 320, padL = 52, padR = 16, padT = 16, padB = 34;
  const pts = (points || []).filter((p) => p.value != null);
  if (pts.length < 2) return <div className="text-slate-500 p-8">Not enough data for this range.</div>;

  const pct = measure !== "level";
  const color = measure === "yoy" ? HOT : BLUE;
  const ords = pts.map((p) => ordOf(p.ym));
  const x0 = Math.min(...ords), x1 = Math.max(...ords);
  const vs = pts.map((p) => p.value);
  const lo0 = Math.min(...vs, pct ? 0 : Math.min(...vs)), hi0 = Math.max(...vs, pct ? 0 : Math.max(...vs));
  const pad = (hi0 - lo0) * 0.08 || 1;
  const lo = lo0 - pad, hi = hi0 + pad;
  const span = Math.max(1, x1 - x0);
  const X = (o) => padL + ((o - x0) / span) * (W - padL - padR);
  const Y = (v) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);
  const fmtY = (v) => pct ? v.toFixed(1) : fmtMoney(v);

  const grid = Array.from({ length: 6 }, (_, k) => lo + (k / 5) * (hi - lo));
  const xlabs = Array.from({ length: 8 }, (_, k) => Math.round(x0 + (k / 7) * span));
  const M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const labOf = (o) => `${M[(o - 1) % 12]} '${String(Math.floor((o - 1) / 12)).slice(2)}`;
  const path = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${X(ords[i]).toFixed(1)} ${Y(p.value).toFixed(1)}`).join(" ");

  const onMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const mx = ((e.clientX - rect.left) / rect.width) * W;
    let best = 0, bd = Infinity;
    for (let i = 0; i < pts.length; i++) { const d = Math.abs(X(ords[i]) - mx); if (d < bd) { bd = d; best = i; } }
    setHover(best);
  };
  const hp = hover == null ? null : pts[hover];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
      {grid.map((g, k) => (
        <g key={k}>
          <line x1={padL} x2={W - padR} y1={Y(g)} y2={Y(g)} stroke="#1e2733" />
          <text x={padL - 6} y={Y(g) + 4} textAnchor="end" fontSize="10" fill="#7d8590">{fmtY(g)}</text>
        </g>
      ))}
      {pct && lo < 0 && hi > 0 && <line x1={padL} x2={W - padR} y1={Y(0)} y2={Y(0)} stroke="#3b4654" strokeWidth="1.5" />}
      {xlabs.map((o, k) => (
        <text key={k} x={X(o)} y={H - padB + 16} textAnchor="middle" fontSize="10" fill="#7d8590">{labOf(o)}</text>
      ))}
      <path d={path} fill="none" stroke={color} strokeWidth="2" />
      {hp && (
        <g>
          <line x1={X(ords[hover])} x2={X(ords[hover])} y1={padT} y2={H - padB} stroke="#3b4654" strokeDasharray="3 3" />
          <circle cx={X(ords[hover])} cy={Y(hp.value)} r="3.5" fill={color} />
          <g transform={`translate(${Math.min(X(ords[hover]) + 10, W - 140)}, ${padT + 4})`}>
            <rect width="134" height="36" rx="6" fill="#0d1117" stroke="#30363d" />
            <text x="9" y="15" fontSize="10" fill="#e6edf3">{hp.label}</text>
            <text x="9" y="30" fontSize="11" fill={color} fontWeight="600">{fmtY(hp.value)}{pct ? "%" : ""}</text>
          </g>
        </g>
      )}
    </svg>
  );
}
