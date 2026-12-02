import { AlertTriangle, BrainCircuit, Calculator } from "lucide-react";
import type { ScoreBreakdown } from "../types/api";

export function ScoreBreakdownPanel({
  totalScore,
  breakdown,
}: {
  totalScore: number | null;
  breakdown: ScoreBreakdown | null;
}) {
  if (totalScore === null || !breakdown) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-xs text-slate-600">
        Lead has not been scored yet. Run the workflow to execute 3-tier waterfall
        enrichment and hybrid scoring.
      </div>
    );
  }

  const deterministicPts = Math.min(
    60,
    (breakdown.budget_pts || 0) +
      (breakdown.headcount_pts || 0) +
      (breakdown.visits_pts || 0)
  );
  const intentPts = Math.min(40, breakdown.intent_pts || 0);
  const isFallback = breakdown.source === "fallback";

  const detPct = Math.min(100, Math.round((deterministicPts / 60) * 100));
  const intentPct = Math.min(100, Math.round((intentPts / 40) * 100));

  return (
    <section
      aria-label="Hybrid score breakdown"
      className="card-elevated rounded-xl p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-900">Hybrid Lead Score</h2>
          <p className="text-xs text-slate-500">
            Deterministic rules (60 pts max) + LLM intent extraction (40 pts max)
          </p>
        </div>
        <div className="flex items-baseline gap-1 font-mono tabular-nums">
          <span className="text-2xl font-bold text-slate-900">
            {totalScore.toFixed(1)}
          </span>
          <span className="text-xs font-medium text-slate-400">/ 100</span>
        </div>
      </div>

      {isFallback && (
        <div
          role="status"
          className="mt-3 flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950"
        >
          <AlertTriangle
            aria-hidden="true"
            className="mt-0.5 h-4 w-4 shrink-0 text-amber-600"
          />
          <div>
            <p className="font-mono text-[11px] font-semibold text-amber-900">
              FALLBACK_USED — Deterministic Keyword Scorer Active
            </p>
            <p className="mt-0.5 leading-relaxed text-amber-800">
              LLM confidence fell below threshold or failed schema validation. High-intent
              keyword matching (+6 pts/match up to 30) was applied safely.
            </p>
          </div>
        </div>
      )}

      <div className="mt-4 grid gap-3.5 sm:grid-cols-2">
        {/* Deterministic Rules (/ 60 pts) */}
        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
            <span className="inline-flex items-center gap-1.5">
              <Calculator aria-hidden="true" className="h-3.5 w-3.5 text-indigo-600" />
              Deterministic Rules
            </span>
            <span className="font-mono tabular-nums text-slate-900">
              {deterministicPts.toFixed(1)} / 60 pts
            </span>
          </div>
          <div
            className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200"
            role="progressbar"
            aria-valuenow={Math.round(deterministicPts)}
            aria-valuemin={0}
            aria-valuemax={60}
            aria-label="Deterministic rule points"
          >
            <div
              className="h-full rounded-full bg-indigo-600 transition-all duration-300"
              style={{ width: `${detPct}%` }}
            />
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-700">
              Budget: <strong className="text-slate-900">{breakdown.budget_pts.toFixed(1)}</strong>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-700">
              Headcount:{" "}
              <strong className="text-slate-900">{breakdown.headcount_pts.toFixed(1)}</strong>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-700">
              Visits: <strong className="text-slate-900">{breakdown.visits_pts.toFixed(1)}</strong>
            </span>
          </div>
        </div>

        {/* LLM Intent Signals (/ 40 pts) */}
        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
            <span className="inline-flex items-center gap-1.5">
              <BrainCircuit
                aria-hidden="true"
                className={`h-3.5 w-3.5 ${isFallback ? "text-amber-600" : "text-emerald-600"}`}
              />
              LLM Intent Signals
            </span>
            <span className="font-mono tabular-nums text-slate-900">
              {intentPts.toFixed(1)} / 40 pts
            </span>
          </div>
          <div
            className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200"
            role="progressbar"
            aria-valuenow={Math.round(intentPts)}
            aria-valuemin={0}
            aria-valuemax={40}
            aria-label="LLM intent signal points"
          >
            <div
              className={`h-full rounded-full transition-all duration-300 ${
                isFallback ? "bg-amber-500" : "bg-emerald-500"
              }`}
              style={{ width: `${intentPct}%` }}
            />
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] uppercase text-slate-700">
              Source: <strong className="text-slate-900">{breakdown.source}</strong>
            </span>
            {breakdown.confidence !== undefined && (
              <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] tabular-nums text-slate-700">
                Confidence:{" "}
                <strong className="text-slate-900">
                  {(breakdown.confidence * 100).toFixed(0)}%
                </strong>
              </span>
            )}
          </div>
          {breakdown.primary_pain_point && (
            <p className="mt-2 text-xs text-slate-700">
              <span className="font-medium text-slate-500">Pain point: </span>
              <span className="font-medium text-slate-900">
                {breakdown.primary_pain_point}
              </span>
            </p>
          )}
        </div>
      </div>

      {breakdown.rationale && (
        <p className="mt-3 rounded-lg border border-slate-200/70 bg-slate-50 px-3 py-2 text-xs leading-relaxed text-slate-600">
          <span className="font-semibold text-slate-800">Scoring Rationale: </span>
          {breakdown.rationale}
        </p>
      )}
    </section>
  );
}
