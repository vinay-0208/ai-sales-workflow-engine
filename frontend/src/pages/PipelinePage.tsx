import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  DollarSign,
  Eye,
  FileSpreadsheet,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Search,
  Users,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { HitlReviewDrawer } from "../components/HitlReviewDrawer";
import { AddInboundLeadModal, CsvUploadModal } from "../components/IngestModals";
import {
  CompanyAvatar,
  LeadStateBadge,
  formatCurrency,
  parseDealValue,
} from "../components/StateBadge";
import { useToast } from "../context/ToastContext";
import { useAuth } from "../context/AuthContext";
import { FSM_STATES, type Lead, type LeadState } from "../types/api";

type StateFilter = "ALL" | LeadState;
const FILTER_TABS: StateFilter[] = ["ALL", ...FSM_STATES];

const TAB_LABELS: Record<StateFilter, string> = {
  ALL: "All",
  NEW: "New",
  ENRICHED: "Enriched",
  SCORED: "Scored",
  DRAFT_READY: "Draft Ready",
  PENDING_APPROVAL: "Pending Approval",
  EXECUTED: "Executed",
  REJECTED: "Rejected",
};

export function PipelinePage() {
  const { isManager } = useAuth();
  const { notify } = useToast();

  const [leads, setLeads] = useState<Lead[]>([]);
  const [highValueThreshold, setHighValueThreshold] = useState<number>(25000);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<StateFilter>("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [runningLeadId, setRunningLeadId] = useState<string | null>(null);
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [csvModalOpen, setCsvModalOpen] = useState(false);
  const [webhookModalOpen, setWebhookModalOpen] = useState(false);

  const fetchLeads = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listLeads();
      setLeads(data);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Failed to fetch leads";
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchLeads();
  }, [fetchLeads]);

  useEffect(() => {
    if (!isManager) return;
    void api
      .getScoringWeights()
      .then((cfg) => {
        const parsed = parseDealValue(cfg.high_value_deal_usd);
        if (parsed > 0) setHighValueThreshold(parsed);
      })
      .catch(() => {});
  }, [isManager]);

  const countsByState = useMemo(() => {
    const counts: Record<string, number> = { ALL: leads.length };
    for (const s of FSM_STATES) counts[s] = 0;
    for (const lead of leads) {
      counts[lead.state] = (counts[lead.state] ?? 0) + 1;
    }
    return counts;
  }, [leads]);

  const kpis = useMemo(() => {
    const total = leads.length;
    const pending = leads.filter((l) => l.state === "PENDING_APPROVAL").length;
    const executed = leads.filter((l) => l.state === "EXECUTED").length;
    const highValue = leads.filter(
      (l) => parseDealValue(l.deal_value_usd) >= highValueThreshold
    ).length;
    return { total, pending, executed, highValue };
  }, [leads, highValueThreshold]);

  const filteredLeads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return leads.filter((lead) => {
      if (activeTab !== "ALL" && lead.state !== activeTab) return false;
      if (!q) return true;
      return (
        lead.full_name.toLowerCase().includes(q) ||
        lead.email.toLowerCase().includes(q) ||
        lead.company_domain.toLowerCase().includes(q) ||
        (lead.industry ?? "").toLowerCase().includes(q)
      );
    });
  }, [leads, activeTab, searchQuery]);

  const handleRunWorkflow = async (lead: Lead) => {
    setRunningLeadId(lead.id);
    try {
      const res = await api.runWorkflow(lead.id);
      notify(
        "success",
        `${lead.full_name} queued for HITL review`,
        `Halted at PENDING_APPROVAL (${res.steps_executed.join(" -> ")})`
      );
      await fetchLeads();
      setSelectedLeadId(lead.id);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `HTTP ${err.status}: ${err.detail}`
          : "Workflow execution failed";
      notify("error", "Workflow execution blocked", msg);
    } finally {
      setRunningLeadId(null);
    }
  };

  return (
    <div className="space-y-5">
      {/* Page Heading & Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Pipeline &amp; FSM Approval Queue
          </h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Automated workflows halt unconditionally at{" "}
            <span className="font-mono font-medium text-slate-700">PENDING_APPROVAL</span>{" "}
            prior to any CRM sync.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void fetchLeads()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:border-slate-300 hover:bg-slate-50"
          >
            <RefreshCw aria-hidden="true" className="h-3.5 w-3.5 text-slate-500" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setCsvModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 shadow-2xs transition-colors hover:border-slate-300 hover:bg-slate-50"
          >
            <FileSpreadsheet aria-hidden="true" className="h-4 w-4 text-indigo-600" />
            Upload CSV
          </button>
          <button
            type="button"
            onClick={() => setWebhookModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700"
          >
            <Plus aria-hidden="true" className="h-4 w-4" />
            Add Inbound Lead
          </button>
        </div>
      </div>

      {/* Uniform Crisp KPI Summary Cards */}
      <section aria-label="Pipeline metrics" className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="card-elevated rounded-xl p-4 transition-colors hover:border-slate-300">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Total Leads
            </span>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
              <Users aria-hidden="true" className="h-4 w-4" />
            </span>
          </div>
          <p className="mt-2 text-[28px] leading-tight font-bold tracking-tight tabular-nums text-slate-900">
            {kpis.total}
          </p>
          <p className="mt-1 text-xs text-slate-500">RBAC-scoped active pipeline</p>
        </div>

        <div className="card-elevated rounded-xl p-4 transition-colors hover:border-slate-300">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Pending Approval
            </span>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <Clock aria-hidden="true" className="h-4 w-4" />
            </span>
          </div>
          <p className="mt-2 text-[28px] leading-tight font-bold tracking-tight tabular-nums text-slate-900">
            {kpis.pending}
          </p>
          <p className="mt-1 text-xs text-slate-500">Awaiting human HITL decision</p>
        </div>

        <div className="card-elevated rounded-xl p-4 transition-colors hover:border-slate-300">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Executed
            </span>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
            </span>
          </div>
          <p className="mt-2 text-[28px] leading-tight font-bold tracking-tight tabular-nums text-slate-900">
            {kpis.executed}
          </p>
          <p className="mt-1 text-xs text-slate-500">Approved &amp; synced to CRM</p>
        </div>

        <div className="card-elevated rounded-xl p-4 transition-colors hover:border-slate-300">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              High-Value ≥ {formatCurrency(highValueThreshold)}
            </span>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-50 text-violet-600">
              <DollarSign aria-hidden="true" className="h-4 w-4" />
            </span>
          </div>
          <p className="mt-2 text-[28px] leading-tight font-bold tracking-tight tabular-nums text-slate-900">
            {kpis.highValue}
          </p>
          <p className="mt-1 text-xs text-slate-500">Requires Manager Approval</p>
        </div>
      </section>

      {/* Filter Tabs + Search + Table Card */}
      <div className="card-elevated overflow-hidden rounded-xl">
        <div className="flex flex-col gap-3 border-b border-slate-200 px-4 pt-2.5 sm:flex-row sm:items-center sm:justify-between">
          <div
            role="tablist"
            aria-label="Filter leads by FSM state"
            className="fsm-tablist -mb-px gap-1"
          >
            {FILTER_TABS.map((tab) => {
              const selected = activeTab === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActiveTab(tab)}
                  className={`fsm-tab inline-flex items-center gap-1.5 px-3 py-2.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-indigo-600 ${
                    selected
                      ? "font-semibold text-indigo-700"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  <span>{TAB_LABELS[tab]}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums ${
                      selected
                        ? "bg-indigo-50 text-indigo-700"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {countsByState[tab] ?? 0}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="relative mb-2.5 sm:mb-2 sm:w-64">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
            />
            <input
              type="search"
              aria-label="Search leads by contact, company, or industry"
              placeholder="Filter company or contact..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pr-3 pl-8 text-xs text-slate-900 transition-colors focus:border-indigo-600 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
            />
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="m-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900"
          >
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
            <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin text-indigo-600" />
            <span>Loading pipeline...</span>
          </div>
        ) : filteredLeads.length === 0 ? (
          <div className="py-16 text-center">
            <p className="text-sm font-semibold text-slate-700">No leads match this view</p>
            <p className="mt-1 text-xs text-slate-500">
              Upload a CSV, add an inbound lead, or switch FSM filter tabs.
            </p>
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-labelledby="pipeline-table-caption"
            className="table-wrapper"
          >
            <table className="min-w-[820px] text-left text-sm">
              <caption id="pipeline-table-caption" className="sr-only">
                Sales operations lead pipeline and FSM approval queue
              </caption>
              <thead className="border-b border-slate-200 bg-slate-50/90 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3">Company</th>
                  <th scope="col" className="px-4 py-3">Contact</th>
                  <th scope="col" className="px-4 py-3 text-right">Deal Value</th>
                  <th scope="col" className="px-4 py-3">FSM State</th>
                  <th scope="col" className="px-4 py-3">Hybrid Score</th>
                  <th scope="col" className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredLeads.map((lead) => {
                  const dealVal = parseDealValue(lead.deal_value_usd);
                  const isHighValue = dealVal >= highValueThreshold;
                  const canRun = ["NEW", "ENRICHED", "SCORED", "DRAFT_READY"].includes(
                    lead.state
                  );
                  const isFallback = lead.score_breakdown?.source === "fallback";
                  const isRunning = runningLeadId === lead.id;

                  const detPts = lead.score_breakdown
                    ? Math.min(
                        60,
                        (lead.score_breakdown.budget_pts || 0) +
                          (lead.score_breakdown.headcount_pts || 0) +
                          (lead.score_breakdown.visits_pts || 0)
                      )
                    : 0;
                  const intentPts = lead.score_breakdown
                    ? Math.min(40, lead.score_breakdown.intent_pts || 0)
                    : 0;

                  return (
                    <tr
                      key={lead.id}
                      onClick={() => setSelectedLeadId(lead.id)}
                      className="cursor-pointer transition-colors hover:bg-slate-50/90"
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          <CompanyAvatar domain={lead.company_domain} />
                          <div className="min-w-0">
                            <p className="truncate font-semibold text-slate-900">
                              {lead.company_domain}
                            </p>
                            <p className="truncate text-xs text-slate-500">
                              {lead.industry || "Unenriched"}
                              {lead.company_size
                                ? ` • ${lead.company_size.toLocaleString()} emp`
                                : ""}
                            </p>
                          </div>
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <p className="font-medium text-slate-900">{lead.full_name}</p>
                        <p className="text-xs text-slate-500">{lead.email}</p>
                      </td>

                      <td className="px-4 py-3 text-right">
                        <p className="font-mono text-sm font-semibold tabular-nums text-slate-900">
                          {formatCurrency(lead.deal_value_usd)}
                        </p>
                        {isHighValue && (
                          <span className="mt-0.5 inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                            <AlertTriangle aria-hidden="true" className="h-2.5 w-2.5" />
                            Manager Gate
                          </span>
                        )}
                      </td>

                      <td className="px-4 py-3">
                        <LeadStateBadge state={lead.state} />
                      </td>

                      <td className="px-4 py-3">
                        {lead.total_score !== null ? (
                          <div className="w-36 space-y-1.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-bold tabular-nums text-slate-900">
                                {lead.total_score.toFixed(1)}
                              </span>
                              {isFallback && (
                                <span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-800">
                                  FALLBACK
                                </span>
                              )}
                            </div>
                            <div
                              className="flex h-1.5 w-full overflow-hidden rounded-full bg-slate-100"
                              title={`Deterministic: ${detPts.toFixed(1)} / 60 • Intent: ${intentPts.toFixed(1)} / 40`}
                            >
                              <div
                                className="h-full bg-indigo-600"
                                style={{ width: `${Math.min(100, detPts)}%` }}
                              />
                              <div
                                className={`h-full ${
                                  isFallback ? "bg-amber-500" : "bg-emerald-500"
                                }`}
                                style={{ width: `${Math.min(100 - Math.min(100, detPts), intentPts)}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          <span className="font-mono text-xs text-slate-400">—</span>
                        )}
                      </td>

                      <td
                        className="px-4 py-3 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center justify-end gap-1.5">
                          {canRun && (
                            <button
                              type="button"
                              onClick={() => void handleRunWorkflow(lead)}
                              disabled={isRunning}
                              className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1.5 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-indigo-700 disabled:opacity-50"
                            >
                              {isRunning ? (
                                <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Play aria-hidden="true" className="h-3.5 w-3.5" />
                              )}
                              <span>{isRunning ? "Running" : "Run Workflow"}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setSelectedLeadId(lead.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
                          >
                            <Eye aria-hidden="true" className="h-3.5 w-3.5 text-slate-500" />
                            <span>
                              {lead.state === "PENDING_APPROVAL" ? "Review HITL" : "Inspect"}
                            </span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Drawers & Modals */}
      <HitlReviewDrawer
        leadId={selectedLeadId}
        highValueThreshold={highValueThreshold}
        onClose={() => setSelectedLeadId(null)}
        onLeadMutated={() => void fetchLeads()}
      />
      <CsvUploadModal
        open={csvModalOpen}
        onClose={() => setCsvModalOpen(false)}
        onIngested={() => void fetchLeads()}
      />
      <AddInboundLeadModal
        open={webhookModalOpen}
        onClose={() => setWebhookModalOpen(false)}
        onIngested={() => void fetchLeads()}
      />
    </div>
  );
}
