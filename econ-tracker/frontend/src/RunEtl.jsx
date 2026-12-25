import { useState } from "react";
import { runEtl } from "./api";

// Self-service "Run ETL" control. Triggers the server-side incremental loader
// for a survey, shows a live status, and reports the diff (added / revised /
// no changes / error). Optional `onDone` lets the parent re-fetch its data so
// a newly-added month appears without a page reload.
export default function RunEtl({ survey, onDone }) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);      // {ok, changed, message, ...}
  const [showSince, setShowSince] = useState(false);
  const [since, setSince] = useState("");

  const go = async () => {
    setBusy(true);
    setRes(null);
    try {
      const r = await runEtl(survey, since && /^\d{4}$/.test(since) ? since : undefined);
      setRes(r);
      if (r && r.ok && r.changed && onDone) onDone();
    } catch (e) {
      setRes({ ok: false, message: "Request failed — is the API running?" });
    } finally {
      setBusy(false);
    }
  };

  // result palette
  const tone = !res ? null
    : !res.ok ? { bg: "#f0883e22", bd: "#f0883e", fg: "#f0883e" }        // error / no data
    : res.changed ? { bg: "#3fb95022", bd: "#3fb950", fg: "#3fb950" }     // added / revised
    : { bg: "#1e2733", bd: "#2d3948", fg: "#8b949e" };                    // no changes

  return (
    <div className="flex items-center gap-2 flex-wrap">
      <div className="flex items-center rounded-lg overflow-hidden border border-[#1e2733]">
        <button
          onClick={go}
          disabled={busy}
          title={`Fetch the latest ${survey.toUpperCase()} data from source and update the database`}
          className={`px-3 py-1.5 text-sm font-medium flex items-center gap-2 transition-colors ${
            busy ? "bg-[#161d27] text-slate-500 cursor-wait"
                 : "bg-[#1f6feb] text-white hover:bg-[#2b7cff]"}`}>
          <span className={busy ? "animate-spin" : ""}>⟳</span>
          {busy ? "Running…" : "Run ETL"}
        </button>
        <button
          onClick={() => setShowSince((s) => !s)}
          disabled={busy}
          title="Optional: force a deeper re-pull from a given year (catches BLS revisions)"
          className="px-2 py-1.5 text-xs bg-[#121821] text-slate-500 hover:text-slate-200 border-l border-[#1e2733]">
          {showSince ? "▾" : "▸"}
        </button>
      </div>

      {showSince && (
        <input
          value={since}
          onChange={(e) => setSince(e.target.value.replace(/\D/g, "").slice(0, 4))}
          placeholder="since yr"
          className="w-20 px-2 py-1.5 text-sm rounded-lg bg-[#0d1117] border border-[#1e2733] text-slate-200 placeholder-slate-600"
        />
      )}

      {res && tone && (
        <span
          onClick={() => setRes(null)}
          title="dismiss"
          className="px-3 py-1.5 rounded-lg text-sm font-medium cursor-pointer max-w-xs truncate"
          style={{ background: tone.bg, border: `1px solid ${tone.bd}`, color: tone.fg }}>
          {res.ok ? (res.changed ? "✓ " : "● ") : "⚠ "}{res.message}
        </span>
      )}
    </div>
  );
}
