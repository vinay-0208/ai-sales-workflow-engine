import { Fragment, useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ChevronDown,
  ChevronRight,
  Loader2,
  Lock,
  RefreshCw,
  Save,
  ShieldAlert,
  SlidersHorizontal,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { AuditStatusBadge } from "../components/StateBadge";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type { AuditLogPage, AuditStatus, ScoringConfig } from "../types/api";

const STEP_NAME_OPTIONS = [
  "",
  "ENRICH_LEAD",
  "SCORE_LEAD",
  "GENERATE_DRAFT",
  "QUEUE_APPROVAL",
  "EDIT_DRAFT",
  "EXECUTE_OUTREACH",
  "REJECT_OUTREACH",
  "APPROVE_OUTREACH_RBAC",
  "RBAC_ROLE_CHECK",
  "WEBHOOK_SECRET_CHECK",
  "UPDATE_SCORING_WEIGHTS",
  "INVALID_TRANSITION",
];

const STATUS_OPTIONS: Array<"" | AuditStatus> = [
  "",
  "SUCCESS",
  "RETRY_RECOVERED",
  "FALLBACK_USED",
  "FAILED",
  "BLOCKED_RBAC",
];

export function AdminConsolePage() {
  const { isManager } = useAuth();
  const { notify } = useToast();

  const [config, setConfig] = useState<ScoringConfig | null>(null);
  const [budgetMult, setBudgetMult] = useState("1.0");
  const [headcountMult, setHeadcountMult] = useState("1.0");
  const [visitsMult, setVisitsMult] = useState("1.0");
  const [confidenceThreshold, setConfidenceThreshold] = useState("0.70");
  const [highValueThreshold, setHighValueThreshold] = useState("25000");
  const [savingWeights, setSavingWeights] = useState(false);

  const [auditPage, setAuditPage] = useState<AuditLogPage | null>(null);
  const [loadingLogs, setLoadingLogs] = useState(true);
  const [stepFilter, setStepFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | AuditStatus>("");
  const [offset, setOffset] = useState(0);
  const limit = 25;
  const [expandedRowIds, setExpandedRowIds] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);

  const loadWeights = useCallback(async () => {
    try {
      const cfg = await api.getScoringWeights();
      setConfig(cfg);
      setBudgetMult(String(cfg.weights.budget_multiplier ?? 1.0));
      setHeadcountMult(String(cfg.weights.headcount_multiplier ?? 1.0));
      setVisitsMult(String(cfg.weights.visits_multiplier ?? 1.0));
      setConfidenceThreshold(String(cfg.confidence_threshold));
      setHighValueThreshold(String(cfg.high_value_deal_usd));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load scoring weights");
    }
  }, []);

  const loadAuditLogs = useCallback(async () => {
    setLoadingLogs(true);
    setError(null);
    try {
      const page = await api.getAuditLogs({
        step_name: stepFilter || undefined,
        status: statusFilter || undefined,
        limit,
        offset,
      });
      setAuditPage(page);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load audit logs");
    } finally {
      setLoadingLogs(false);
    }
  }, [stepFilter, statusFilter, offset]);

  useEffect(() => {
    if (!isManager) return;
    void loadWeights();
  }, [isManager, loadWeights]);

  useEffect(() => {
    if (!isManager) return;
    void loadAuditLogs();
  }, [isManager, loadAuditLogs]);

  if (!isManager) {
    return (
      <div
        role="alert"
        className="mx-auto max-w-xl rounded-xl border border-rose-200 bg-rose-50 p-6 text-rose-950"
      >
        <div className="flex items-start gap-3">
          <ShieldAlert aria-hidden="true" className="mt-0.5 h-6 w-6 shrink-0 text-rose-600" />
          <div>
            <h1 className="text-base font-bold">403 Forbidden — Manager Console Restricted</h1>
            <p className="mt-1 text-xs leading-relaxed text-rose-900">
              Scoring weight updates and immutable audit log inspection require the{" "}
              <code className="font-mono font-semibold">sales_manager</code> role.
            </p>
          </div>
        </div>
      </div>
    );
  }

  const handleSaveWeights = async (e: FormEvent) => {
    e.preventDefault();
    const parsedBudget = Number.parseFloat(budgetMult);
    const parsedHeadcount = Number.parseFloat(headcountMult);
    const parsedVisits = Number.parseFloat(visitsMult);
    const parsedConfidence = Number.parseFloat(confidenceThreshold);
    const parsedHighValue = Number.parseFloat(highValueThreshold);

    if (
      ![parsedBudget, parsedHeadcount, parsedVisits, parsedConfidence, parsedHighValue].every(
        (v) => Number.isFinite(v)
      )
    ) {
      const msg = "All scoring weight and threshold fields must be valid numbers.";
      setError(msg);
      notify("error", "Invalid numeric input", msg);
      return;
    }

    setSavingWeights(true);
    setError(null);
    try {
      const updated = await api.updateScoringWeights({
        budget_multiplier: parsedBudget,
        headcount_multiplier: parsedHeadcount,
        visits_multiplier: parsedVisits,
        confidence_threshold: parsedConfidence,
        high_value_deal_usd: parsedHighValue,
      });
      setConfig(updated);
      notify(
        "success",
        "Scoring weights updated",
        "Persisted to scoring_configs (id=1) and logged to execution_logs."
      );
      void loadAuditLogs();
    } catch (err) {
      const msg =
        err instanceof ApiError ? `HTTP ${err.status}: ${err.detail}` : "Update failed";
      setError(msg);
      notify("error", "Failed to update scoring weights", msg);
    } finally {
      setSavingWeights(false);
    }
  };

  const toggleExpand = (id: string) => {
    setExpandedRowIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          Governance &amp; Audit Console
        </h1>
        <p className="mt-0.5 text-xs text-slate-500">
          Configure hybrid scoring multipliers, HITL deal thresholds, and inspect the
          append-only PostgreSQL <code className="font-mono font-medium text-slate-700">execution_logs</code> ledger.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900"
        >
          {error}
        </div>
      )}

      {/* Scoring Weights Editor */}
      <section className="card-elevated rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3.5">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
              <SlidersHorizontal aria-hidden="true" className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Hybrid Scoring Weights &amp; Policy Thresholds
              </h2>
              <p className="text-xs text-slate-500">
                Single-row active policy (<code className="font-mono">scoring_configs.id = 1</code>)
              </p>
            </div>
          </div>
          {config && (
            <span className="font-mono text-[11px] text-slate-500">
              Updated {new Date(config.updated_at).toLocaleString()}
            </span>
          )}
        </div>

        <form onSubmit={handleSaveWeights} className="mt-4 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label htmlFor="w-budget" className="block text-xs font-semibold text-slate-700">
                Budget Multiplier (0–3)
              </label>
              <input
                id="w-budget"
                type="number"
                step="0.05"
                min="0"
                max="3"
                required
                value={budgetMult}
                onChange={(e) => setBudgetMult(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <label htmlFor="w-headcount" className="block text-xs font-semibold text-slate-700">
                Headcount Multiplier (0–3)
              </label>
              <input
                id="w-headcount"
                type="number"
                step="0.05"
                min="0"
                max="3"
                required
                value={headcountMult}
                onChange={(e) => setHeadcountMult(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <label htmlFor="w-visits" className="block text-xs font-semibold text-slate-700">
                Visits Multiplier (0–3)
              </label>
              <input
                id="w-visits"
                type="number"
                step="0.05"
                min="0"
                max="3"
                required
                value={visitsMult}
                onChange={(e) => setVisitsMult(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <label htmlFor="w-conf" className="block text-xs font-semibold text-slate-700">
                Confidence Fallback (&lt;)
              </label>
              <input
                id="w-conf"
                type="number"
                step="0.05"
                min="0"
                max="1"
                required
                value={confidenceThreshold}
                onChange={(e) => setConfidenceThreshold(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <label htmlFor="w-deal" className="block text-xs font-semibold text-slate-700">
                Manager Gate (USD)
              </label>
              <input
                id="w-deal"
                type="number"
                step="1000"
                min="0"
                required
                value={highValueThreshold}
                onChange={(e) => setHighValueThreshold(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingWeights}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 disabled:opacity-50"
            >
              <Save aria-hidden="true" className="h-3.5 w-3.5" />
              {savingWeights ? "Saving Policy..." : "Save Scoring Weights"}
            </button>
          </div>
        </form>
      </section>

      {/* Immutable Audit Log Ledger */}
      <section className="card-elevated overflow-hidden rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-700">
              <Lock aria-hidden="true" className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Immutable Audit Log (<code className="font-mono">execution_logs</code>)
              </h2>
              <p className="text-xs text-slate-500">
                PostgreSQL trigger blocks all UPDATE &amp; DELETE operations •{" "}
                <span className="font-mono tabular-nums">
                  {auditPage ? `${auditPage.total} records` : "Loading..."}
                </span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter audit logs by step name"
              value={stepFilter}
              onChange={(e) => {
                setOffset(0);
                setStepFilter(e.target.value);
              }}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 focus:border-indigo-600 focus:outline-none"
            >
              <option value="">All step_name</option>
              {STEP_NAME_OPTIONS.filter(Boolean).map((step) => (
                <option key={step} value={step}>
                  {step}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter audit logs by status"
              value={statusFilter}
              onChange={(e) => {
                setOffset(0);
                setStatusFilter(e.target.value as "" | AuditStatus);
              }}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 focus:border-indigo-600 focus:outline-none"
            >
              <option value="">All statuses</option>
              {STATUS_OPTIONS.filter(Boolean).map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => void loadAuditLogs()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50"
            >
              <RefreshCw aria-hidden="true" className="h-3.5 w-3.5 text-slate-500" />
              Refresh
            </button>
          </div>
        </div>

        {loadingLogs ? (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500">
            <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin text-indigo-600" />
            <span>Loading audit records...</span>
          </div>
        ) : !auditPage || auditPage.items.length === 0 ? (
          <p className="py-12 text-center text-xs text-slate-500">
            No audit log entries match the active filters.
          </p>
        ) : (
          <>
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="audit-table-caption"
              className="table-wrapper"
            >
              <table className="min-w-[880px] text-left text-xs">
                <caption id="audit-table-caption" className="sr-only">
                  Immutable execution audit log records
                </caption>
                <thead className="border-b border-slate-200 bg-slate-50/90 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th scope="col" className="w-8 px-3 py-3" />
                    <th scope="col" className="px-3 py-3">Step</th>
                    <th scope="col" className="px-3 py-3">Status</th>
                    <th scope="col" className="px-3 py-3">Run ID</th>
                    <th scope="col" className="px-3 py-3 text-right">Latency</th>
                    <th scope="col" className="px-3 py-3 text-right">Tokens</th>
                    <th scope="col" className="px-3 py-3 text-right">Cost USD</th>
                    <th scope="col" className="px-3 py-3 text-right">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditPage.items.map((log) => {
                    const expanded = Boolean(expandedRowIds[log.id]);
                    return (
                      <Fragment key={log.id}>
                        <tr
                          onClick={() => toggleExpand(log.id)}
                          className="cursor-pointer transition-colors hover:bg-slate-50/90"
                        >
                          <td className="px-3 py-2.5">
                            <button
                              type="button"
                              aria-expanded={expanded}
                              aria-label={`Toggle JSON payload for ${log.step_name}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                toggleExpand(log.id);
                              }}
                              className="rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-900"
                            >
                              {expanded ? (
                                <ChevronDown aria-hidden="true" className="h-4 w-4" />
                              ) : (
                                <ChevronRight aria-hidden="true" className="h-4 w-4" />
                              )}
                            </button>
                          </td>
                          <td className="px-3 py-2.5 font-mono font-semibold text-slate-900">
                            {log.step_name}
                          </td>
                          <td className="px-3 py-2.5">
                            <AuditStatusBadge status={log.status} />
                          </td>
                          <td className="px-3 py-2.5 font-mono text-slate-500" title={log.run_id}>
                            {log.run_id.slice(0, 8)}…
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <span className="inline-block rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium tabular-nums text-slate-700">
                              {log.latency_ms} ms
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono tabular-nums text-slate-700">
                            {log.token_count}
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <span className="inline-block rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium tabular-nums text-slate-700">
                              ${Number(log.cost_usd).toFixed(6)}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono text-slate-500">
                            {new Date(log.created_at).toLocaleString()}
                          </td>
                        </tr>
                        {expanded && (
                          <tr className="bg-slate-50/70">
                            <td colSpan={8} className="px-5 py-3.5">
                              <div className="grid gap-3 md:grid-cols-2">
                                <div>
                                  <p className="mb-1.5 font-mono text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                                    tool_input
                                  </p>
                                  <pre className="max-h-60 overflow-auto rounded-lg border border-slate-800 bg-[#0F172A] p-3.5 font-mono text-[11px] leading-relaxed text-slate-100">
                                    {JSON.stringify(log.tool_input, null, 2)}
                                  </pre>
                                </div>
                                <div>
                                  <p className="mb-1.5 font-mono text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                                    tool_output
                                  </p>
                                  <pre className="max-h-60 overflow-auto rounded-lg border border-slate-800 bg-[#0F172A] p-3.5 font-mono text-[11px] leading-relaxed text-slate-100">
                                    {JSON.stringify(log.tool_output, null, 2)}
                                  </pre>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-600">
              <span className="tabular-nums">
                Showing {offset + 1}–{Math.min(offset + auditPage.items.length, auditPage.total)}{" "}
                of {auditPage.total}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                  className="rounded-lg border border-slate-200 bg-white px-3 py-1 font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + limit >= auditPage.total}
                  onClick={() => setOffset(offset + limit)}
                  className="rounded-lg border border-slate-200 bg-white px-3 py-1 font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
