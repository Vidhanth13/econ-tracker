import { useEffect, useMemo, useState } from "react";

// PMI — regional Fed manufacturing surveys (Philadelphia / New York / Dallas).
// The free, DB-backed stand-in for a national ISM/S&P PMI: each survey is a
// diffusion index (% up − % down), 0-centred → positive = expansion, negative =
// contraction. Prices Paid / Prices Received are the CPI/PPI leading tie.
// Pure DB → API → app, no LLM.
const j = (url) => fetch(url).then((r) => r.json());

const GREEN = "#3fb950", RED = "#f85149", HOT = "#f0883e", BLUE = "#58a6ff", NEU = "#7d8590";
const ordOf = (ym) => { const [y, m] = ym.split("-").map(Number); return y * 12 + m; };
const signed = (v, s = "") => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(1) + s;

// Colour an indicator's level. Price indexes read as inflation heat; activity
// indexes read as expansion (positive green) / contraction (negative red),
// flipped for "bad-up" metrics like delivery time (longer = stress).
const valColor = (ind) => {
  if (ind.is_price) return HOT;
  if (ind.value == null) return NEU;
  const good = ind.good_up ? ind.value : -ind.value;
  return good > 0 ? GREEN : good < 0 ? RED : NEU;
};
// Colour a month-over-month point change by what the move *means*.
const chgColor = (ind, chg) => {
  if (chg == null) return NEU;
  if (ind.is_price) return chg > 0 ? HOT : GREEN;       // rising prices = hotter
  const good = ind.good_up ? chg : -chg;
  return good > 0 ? GREEN : good < 0 ? RED : NEU;
};

export default function PmiExplorer() {
  const [surveys, setSurveys] = useState([]);
  const [ov, setOv] = useState([]);
  const [focus, setFocus] = useState(null);

  const [bd, setBd] = useState(null);            // breakdown: latest month's sub-indices
  const [months, setMonths] = useState([]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [indicator, setIndicator] = useState("gen_activity");
  const [horizon, setHorizon] = useState("C");   // C current | F 6-month outlook
  const [trend, setTrend] = useState(null);

  useEffect(() => {
    j("/api/pmi/surveys").then((s) => { setSurveys(s); if (s.length && !focus) setFocus(s[0].code); });
    j("/api/pmi/overview?spark=24").then(setOv);
  }, []);

  // when the focused district changes: load its breakdown + month range
  useEffect(() => {
    if (!focus) return;
    setBd(null); setIndicator("gen_activity");
    j(`/api/pmi/indicators?survey=${focus}`).then(setBd);
    j(`/api/pmi/months?survey=${focus}`).then((m) => {
      setMonths(m);
      if (m.length) { setTo(m[m.length - 1].value); setFrom(m[Math.max(0, m.length - 61)].value); }
    });
  }, [focus]);

  // trend follows district + indicator + horizon + range
  useEffect(() => {
    if (!focus || !from || !to) return;
    j(`/api/pmi/trend?survey=${focus}&indicator=${indicator}&from=${from}&to=${to}&horizon=${horizon}`).then(setTrend);
  }, [focus, indicator, horizon, from, to]);

  const sv = surveys.find((s) => s.code === focus);
  const inds = bd?.indicators || [];
  const byCode = useMemo(() => Object.fromEntries(inds.map((i) => [i.code, i])), [inds]);
  const head = byCode["gen_activity"];
  const pp = byCode["prices_paid"], pr = byCode["prices_received"];
  const maxAbs = Math.max(1, ...inds.map((i) => Math.abs(i.value ?? 0)));
  const label = (v) => months.find((m) => m.value === v)?.label || v;

  return (
    <div className="space-y-4">
      {/* Intro */}
      <div className="text-sm text-slate-400">
        Regional Fed manufacturing surveys · diffusion index (% reporting increase − % decrease, 0 = no change) ·
        the free, deep-history stand-in for national ISM/S&P PMI, carrying the <span style={{ color: HOT }}>Prices Paid</span> read that front-runs CPI/PPI.
      </div>

      {/* District selector = one tile per survey (click to focus) */}
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {ov.map((o) => (
          <DistrictCard key={o.code} o={o} active={o.code === focus} onClick={() => setFocus(o.code)} />
        ))}
      </div>

      {sv && (
        <>
          {/* Hero: headline + the two price reads for the focused district */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <HeroStat title={`${sv.name} · headline`} sub="General business activity"
              ind={head} big tag={head && (head.value >= 0 ? "Expanding" : "Contracting")} />
            <HeroStat title="Prices paid" sub="Input-cost pressure · CPI/PPI tie" ind={pp} />
            <HeroStat title="Prices received" sub="Selling-price pressure" ind={pr} />
          </div>

          {/* Trend */}
          <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-5">
            <div className="flex items-center justify-between mb-3 flex-wrap gap-3">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <div className="text-lg font-medium">{trend?.label || "General activity"}</div>
                  <select value={indicator} onChange={(e) => setIndicator(e.target.value)}
                    className="bg-[#0d1117] border border-[#30363d] rounded-md px-2.5 py-1.5 text-sm min-w-[200px]">
                    {inds.map((i) => <option key={i.code} value={i.code}>{i.label}</option>)}
                  </select>
                </div>
                <div className="text-xs text-slate-500 mt-0.5">
                  {sv.region} · diffusion index{sv.sa ? " · SA" : ""}
                  {from && to && <span className="text-slate-600"> · {label(from)} → {label(to)}</span>}
                </div>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <div className="flex items-center gap-1 bg-[#0d1117] rounded-lg p-1 border border-[#1e2733]">
                  {[["C", "Current"], ["F", "6-mo outlook"]].map(([h, lbl]) => (
                    <button key={h} onClick={() => setHorizon(h)}
                      className={`px-2.5 py-1 rounded-md text-xs ${horizon === h ? "bg-[#1f6feb] text-white" : "text-slate-400 hover:text-slate-200"}`}>{lbl}</button>
                  ))}
                </div>
                <div className="flex items-center gap-1.5">
                  <MonthSelect value={from} onChange={setFrom} options={months} />
                  <span className="text-slate-600 text-sm">→</span>
                  <MonthSelect value={to} onChange={setTo} options={months} />
                </div>
              </div>
            </div>
            <DiffLine points={trend?.points || []} isPrice={byCode[indicator]?.is_price} />
          </div>

          {/* Breakdown — every sub-index this month */}
          <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-5">
            <div className="flex items-center justify-between mb-1 flex-wrap gap-2">
              <div className="text-lg font-medium">What's moving
                <span className="text-xs text-slate-500"> · all sub-indices · {bd?.month_label || "…"} · click to chart</span>
              </div>
              <div className="text-xs text-slate-500">
                <span style={{ color: GREEN }}>expanding</span> · <span style={{ color: RED }}>contracting</span> · <span style={{ color: HOT }}>price pressure</span>
              </div>
            </div>
            {bd === null
              ? <div className="text-slate-500 p-6 text-sm">Loading…</div>
              : <div className="space-y-1.5 mt-3">
                  {inds.map((i) => (
                    <button key={i.code} onClick={() => setIndicator(i.code)}
                      className={`group w-full text-left ${indicator === i.code ? "bg-[#1f6feb1a] -mx-2 px-2 rounded-lg" : ""}`}>
                      <div className="flex items-center justify-between text-sm gap-3">
                        <span className={`truncate ${indicator === i.code ? "text-white" : "text-slate-300 group-hover:text-white"}`}>
                          {i.label}{i.is_price && <span className="text-[10px] ml-1.5 px-1 py-0.5 rounded bg-[#2a2113] text-[#f0883e]">price</span>}
                        </span>
                        <span className="flex items-center gap-4 tabular-nums shrink-0 text-xs">
                          <span className="w-16 text-right font-semibold" style={{ color: valColor(i) }}>{i.value == null ? "—" : i.value.toFixed(1)}</span>
                          <span className="w-16 text-right" style={{ color: chgColor(i, i.mom_chg) }}>{signed(i.mom_chg)} m/m</span>
                          <span className="w-16 text-right" style={{ color: chgColor(i, i.yoy_chg) }}>{signed(i.yoy_chg)} y/y</span>
                        </span>
                      </div>
                      {/* magnitude bar, centred on zero */}
                      <div className="relative h-1.5 bg-[#0d1117] rounded mt-1 overflow-hidden">
                        <div className="absolute top-0 bottom-0 left-1/2 w-px bg-[#30363d]" />
                        <div className="absolute top-0 bottom-0 rounded"
                          style={{
                            background: valColor(i),
                            width: `${(Math.abs(i.value ?? 0) / maxAbs) * 50}%`,
                            left: (i.value ?? 0) >= 0 ? "50%" : undefined,
                            right: (i.value ?? 0) < 0 ? "50%" : undefined,
                          }} />
                      </div>
                    </button>
                  ))}
                </div>}
          </div>

          <div className="text-center text-slate-600 text-xs mt-2">
            econ_data · {surveys.map((s) => s.name.replace(/ \(.*/, "")).join(" · ")} · diffusion indexes, SA · no LLM, pure DB → API → app
          </div>
        </>
      )}
    </div>
  );
}

function DistrictCard({ o, active, onClick }) {
  const expanding = o.value >= 0;
  return (
    <button onClick={onClick}
      className={`text-left rounded-xl p-4 border transition-colors ${active ? "border-[#1f6feb] bg-[#141c28]" : "border-[#1e2733] bg-[#121821] hover:border-[#30426b]"}`}>
      <div className="flex items-start justify-between">
        <div>
          <div className="text-sm font-semibold">{o.name.replace(/ \(.*/, "")}</div>
          <div className="text-[10px] uppercase tracking-wide text-slate-500">{o.region}</div>
        </div>
        <div className="text-[11px] text-slate-500">{o.month_label}</div>
      </div>
      <div className="flex items-end justify-between gap-2 mt-3">
        <div>
          <div className="text-[11px] text-slate-500">{expanding ? "Activity · expanding" : "Activity · contracting"}</div>
          <div className="text-3xl font-semibold tabular-nums" style={{ color: expanding ? GREEN : RED }}>
            {o.value > 0 ? "+" : ""}{o.value?.toFixed(1)}
          </div>
          <div className="text-[11px] tabular-nums mt-0.5">
            <span style={{ color: (o.mom_chg ?? 0) >= 0 ? GREEN : RED }}>{signed(o.mom_chg)} m/m</span>
            <span className="text-slate-600"> · {signed(o.yoy_chg)} y/y</span>
          </div>
        </div>
        <Spark points={(o.spark || []).map((p) => p.value)} color={expanding ? GREEN : RED} />
      </div>
      {o.prices_paid && (
        <div className="mt-3 pt-2 border-t border-[#1e2733] flex items-center justify-between text-xs">
          <span className="text-slate-500">Prices paid</span>
          <span className="tabular-nums"><span style={{ color: HOT }} className="font-semibold">{o.prices_paid.value?.toFixed(1)}</span>
            <span className="text-slate-600"> ({signed(o.prices_paid.mom_chg)} m/m)</span></span>
        </div>
      )}
    </button>
  );
}

function HeroStat({ title, sub, ind, big, tag }) {
  const col = ind ? valColor(ind) : NEU;
  return (
    <div className="bg-[#121821] border border-[#1e2733] rounded-xl p-4">
      <div className="flex items-start justify-between">
        <div className="text-xs uppercase tracking-wide text-slate-500">{title}</div>
        {tag && ind && <span className="text-[10px] px-1.5 py-0.5 rounded" style={{ background: col + "22", color: col }}>{tag}</span>}
      </div>
      <div className={`${big ? "text-4xl" : "text-3xl"} font-semibold tabular-nums mt-1`} style={{ color: col }}>
        {ind?.value == null ? "—" : (ind.value > 0 ? "+" : "") + ind.value.toFixed(1)}
      </div>
      <div className="text-xs tabular-nums mt-1">
        <span style={{ color: chgColor(ind || {}, ind?.mom_chg) }}>{signed(ind?.mom_chg)} m/m</span>
        <span className="text-slate-600"> · {signed(ind?.yoy_chg)} y/y</span>
      </div>
      <div className="text-[11px] text-slate-500 mt-1 leading-tight">{sub}</div>
    </div>
  );
}

function Spark({ points, color = BLUE, h = 34, w = 100 }) {
  const vals = (points || []).map(Number).filter((v) => !Number.isNaN(v));
  if (vals.length < 2) return <div style={{ width: w, height: h }} />;
  const min = Math.min(...vals, 0), max = Math.max(...vals, 0), span = max - min || 1;
  const step = w / (vals.length - 1);
  const Y = (v) => h - ((v - min) / span) * h;
  const d = vals.map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  return (
    <svg width={w} height={h} className="overflow-visible">
      {min < 0 && max > 0 && <line x1="0" x2={w} y1={Y(0)} y2={Y(0)} stroke="#30363d" strokeWidth="1" />}
      <path d={d} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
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

// Diffusion-index line chart: plots the index with a zero baseline (the
// expansion/contraction divide) + hover crosshair.
function DiffLine({ points, isPrice }) {
  const [hover, setHover] = useState(null);
  const W = 900, H = 320, padL = 44, padR = 16, padT = 16, padB = 34;
  const pts = (points || []).filter((p) => p.value != null);
  if (pts.length < 2) return <div className="text-slate-500 p-8">Not enough data for this range.</div>;

  const color = isPrice ? HOT : BLUE;
  const ords = pts.map((p) => ordOf(p.ym));
  const x0 = Math.min(...ords), x1 = Math.max(...ords);
  const vs = pts.map((p) => p.value);
  const lo0 = Math.min(...vs, 0), hi0 = Math.max(...vs, 0);
  const pad = (hi0 - lo0) * 0.08 || 1;
  const lo = lo0 - pad, hi = hi0 + pad;
  const span = Math.max(1, x1 - x0);
  const X = (o) => padL + ((o - x0) / span) * (W - padL - padR);
  const Y = (v) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);

  const ticks = 5;
  const grid = Array.from({ length: ticks + 1 }, (_, k) => lo + (k / ticks) * (hi - lo));
  const nLab = 7;
  const xlabs = Array.from({ length: nLab + 1 }, (_, k) => Math.round(x0 + (k / nLab) * span));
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
          <text x={padL - 6} y={Y(g) + 4} textAnchor="end" fontSize="10" fill="#7d8590">{g.toFixed(0)}</text>
        </g>
      ))}
      {lo < 0 && hi > 0 && <line x1={padL} x2={W - padR} y1={Y(0)} y2={Y(0)} stroke="#3b4654" strokeWidth="1.5" />}
      {xlabs.map((o, k) => (
        <text key={k} x={X(o)} y={H - padB + 16} textAnchor="middle" fontSize="10" fill="#7d8590">{labOf(o)}</text>
      ))}
      <path d={path} fill="none" stroke={color} strokeWidth="2" />
      {hp && (
        <g>
          <line x1={X(ords[hover])} x2={X(ords[hover])} y1={padT} y2={H - padB} stroke="#3b4654" strokeDasharray="3 3" />
          <circle cx={X(ords[hover])} cy={Y(hp.value)} r="3.5" fill={color} />
          <g transform={`translate(${Math.min(X(ords[hover]) + 10, W - 130)}, ${padT + 4})`}>
            <rect width="124" height="36" rx="6" fill="#0d1117" stroke="#30363d" />
            <text x="9" y="15" fontSize="10" fill="#e6edf3">{hp.label}</text>
            <text x="9" y="30" fontSize="11" fill={color} fontWeight="600">{hp.value.toFixed(1)}</text>
          </g>
        </g>
      )}
    </svg>
  );
}
