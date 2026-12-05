import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Loader2,
  Mail,
  Play,
  Save,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type { LeadDetail } from "../types/api";
import { FsmStepper } from "./FsmStepper";
import { ScoreBreakdownPanel } from "./ScoreBreakdownPanel";
import {
  CompanyAvatar,
  LeadStateBadge,
  formatCurrency,
  parseDealValue,
} from "./StateBadge";

const MAX_DRAFT_WORDS = 130;
const HIGH_VALUE_THRESHOLD = 25000;

interface HitlReviewDrawerProps {
  leadId: string | null;
  highValueThreshold?: number;
  onClose: () => void;
  onLeadMutated: () => void;
}

function countWords(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

export function HitlReviewDrawer({
  leadId,
  highValueThreshold = HIGH_VALUE_THRESHOLD,
  onClose,
  onLeadMutated,
}: HitlReviewDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const { isManager } = useAuth();
  const { notify } = useToast();

  const [detail, setDetail] = useState<LeadDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [savingDraft, setSavingDraft] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);

  const [runningWorkflow, setRunningWorkflow] = useState(false);
  const [approving, setApproving] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [governanceBanner, setGovernanceBanner] = useState<{
    status: number;
    detail: string;
  } | null>(null);

  const loadLead = useCallback(async (id: string) => {
    setLoading(true);
    setLoadError(null);
    setDraftError(null);
    setGovernanceBanner(null);
    setShowRejectBox(false);
    setRejectReason("");
    try {
      const data = await api.getLeadDetail(id);
      setDetail(data);
      setSubject(data.outreach_draft?.subject ?? "");
      setBody(data.outreach_draft?.body ?? "");
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Failed to load lead details";
      setLoadError(msg);
      setDetail(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (leadId) {
      if (!dialog.open) {
        dialog.showModal();
      }
      void loadLead(leadId);
    } else if (dialog.open) {
      dialog.close();
      setDetail(null);
    }
  }, [leadId, loadLead]);

  const handleRunWorkflow = async () => {
    if (!detail) return;
    setRunningWorkflow(true);
    setGovernanceBanner(null);
    try {
      const res = await api.runWorkflow(detail.id);
      notify(
        "success",
        "Workflow halted at PENDING_APPROVAL",
        `Run ${res.run_id.slice(0, 8)} executed: ${res.steps_executed.join(" -> ") || "already queued"}`
      );
      await loadLead(detail.id);
      onLeadMutated();
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 500;
      const msg = err instanceof ApiError ? err.detail : "Workflow execution failed";
      setGovernanceBanner({ status, detail: msg });
      notify("error", `Workflow error (HTTP ${status})`, msg);
    } finally {
      setRunningWorkflow(false);
    }
  };

  const handleSaveDraft = async () => {
    if (!detail) return;
    setSavingDraft(true);
    setDraftError(null);
    try {
      const updated = await api.updateDraft(detail.id, { subject, body });
      setDetail((prev) => (prev ? { ...prev, outreach_draft: updated } : prev));
      setSubject(updated.subject);
      setBody(updated.body);
      notify("success", "Draft saved", `Word count: ${updated.word_count} / ${MAX_DRAFT_WORDS}`);
      onLeadMutated();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Failed to update draft";
      setDraftError(msg);
      notify("error", "Playbook validation rejected edit", msg);
    } finally {
      setSavingDraft(false);
    }
  };

  const handleApprove = async () => {
    if (!detail) return;
    setApproving(true);
    setGovernanceBanner(null);
    try {
      const res = await api.approveLead(detail.id);
      notify(
        "success",
        "Outreach approved & synced to CRM",
        `${res.lead.full_name} transitioned to Executed.`
      );
      await loadLead(detail.id);
      onLeadMutated();
    } catch (err) {
      if (err instanceof ApiError) {
        setGovernanceBanner({ status: err.status, detail: err.detail });
        notify(
          err.status === 403 ? "warning" : "error",
          err.status === 403 ? "RBAC Governance Gate (403 Forbidden)" : `HTTP ${err.status}`,
          err.detail
        );
      } else {
        notify("error", "Approval failed", "Unexpected error while approving lead.");
      }
    } finally {
      setApproving(false);
    }
  };

  const handleReject = async () => {
    if (!detail) return;
    const trimmed = rejectReason.trim();
    if (!trimmed) {
      setGovernanceBanner({
        status: 422,
        detail: "Please provide a non-empty rejection reason before rejecting.",
      });
      return;
    }
    setRejecting(true);
    setGovernanceBanner(null);
    try {
      await api.rejectLead(detail.id, trimmed);
      notify(
        "info",
        "Lead rejected and locked",
        "Lead transitioned to Rejected (CRM sync permanently blocked)."
      );
      await loadLead(detail.id);
      onLeadMutated();
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 500;
      const msg = err instanceof ApiError ? err.detail : "Failed to reject lead";
      setGovernanceBanner({ status, detail: msg });
      notify("error", `Rejection failed (HTTP ${status})`, msg);
    } finally {
      setRejecting(false);
    }
  };

  const dealVal = detail ? parseDealValue(detail.deal_value_usd) : 0;
  const requiresManager = dealVal >= highValueThreshold;
  const liveWordCount = countWords(body);
  const overWordCap = liveWordCount > MAX_DRAFT_WORDS;
  const wordPct = Math.min(100, Math.round((liveWordCount / MAX_DRAFT_WORDS) * 100));
  const wordBarColor = overWordCap
    ? "bg-rose-600"
    : liveWordCount >= 111
      ? "bg-amber-500"
      : "bg-indigo-600";

  const isTerminal = detail?.state === "EXECUTED" || detail?.state === "REJECTED";
  const canEditDraft = Boolean(detail?.outreach_draft) && !isTerminal;
  const canRunWorkflow = Boolean(
    detail && ["NEW", "ENRICHED", "SCORED", "DRAFT_READY"].includes(detail.state)
  );
  const isPendingApproval = detail?.state === "PENDING_APPROVAL";

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={onClose}
      className="app-dialog app-drawer"
    >
      {/* Elevated Header */}
      <div className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
        <div className="flex min-w-0 items-start gap-3">
          {detail && <CompanyAvatar domain={detail.company_domain} />}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 id={titleId} className="truncate text-base font-bold text-slate-900">
                {detail ? detail.full_name : "HITL Lead Review"}
              </h1>
              {detail && <LeadStateBadge state={detail.state} />}
              {detail && (
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-mono text-xs font-semibold tabular-nums text-slate-800">
                  {formatCurrency(detail.deal_value_usd)}
                </span>
              )}
            </div>
            {detail && (
              <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                  <Building2 aria-hidden="true" className="h-3.5 w-3.5 text-slate-400" />
                  {detail.company_domain}
                </span>
                {detail.industry && <span>• {detail.industry}</span>}
                {detail.company_size && (
                  <span>• {detail.company_size.toLocaleString()} employees</span>
                )}
              </p>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          autoFocus
          aria-label="Close HITL review drawer"
          className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
        >
          <X aria-hidden="true" className="h-5 w-5" />
        </button>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 space-y-4 overflow-y-auto bg-[#F8FAFC] p-5">
        {loading && (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
            <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin text-indigo-600" />
            <span>Loading lead record &amp; draft...</span>
          </div>
        )}

        {loadError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
          >
            <ShieldAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
            <div>
              <p className="font-semibold">Unable to load lead details</p>
              <p className="mt-1 text-xs">{loadError}</p>
            </div>
          </div>
        )}

        {!loading && detail && (
          <>
            {/* FSM Stepper */}
            <FsmStepper state={detail.state} crmSynced={detail.crm_synced} />

            {/* Governance / RBAC / FSM Error Banner */}
            {governanceBanner && (
              <div
                role="alert"
                className="flex items-start gap-3 rounded-xl border border-rose-300 bg-rose-50 p-4 text-sm text-rose-950 shadow-2xs"
              >
                <ShieldAlert
                  aria-hidden="true"
                  className="mt-0.5 h-5 w-5 shrink-0 text-rose-600"
                />
                <div className="min-w-0 flex-1">
                  <p className="font-mono text-[11px] font-bold uppercase tracking-wide text-rose-700">
                    HTTP {governanceBanner.status} —{" "}
                    {governanceBanner.status === 403
                      ? "RBAC Governance Policy Enforced"
                      : governanceBanner.status === 409
                        ? "FSM State Conflict"
                        : "Validation Error"}
                  </p>
                  <p className="mt-1 text-sm font-semibold">{governanceBanner.detail}</p>
                  {governanceBanner.status === 403 && (
                    <p className="mt-1 text-xs text-rose-800">
                      This blocked attempt has been logged to{" "}
                      <code className="font-mono font-semibold">execution_logs</code> with
                      status <code className="font-mono font-semibold">BLOCKED_RBAC</code>.
                    </p>
                  )}
                </div>
              </div>
            )}

            {/* Hybrid Score Breakdown */}
            <ScoreBreakdownPanel
              totalScore={detail.total_score}
              breakdown={detail.score_breakdown}
            />

            {/* Inquiry Context */}
            <section className="card-elevated rounded-xl p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <h2 className="font-bold text-slate-900">Inbound Inquiry Notes</h2>
                <span className="font-mono text-[11px] tabular-nums text-slate-500">
                  budget: {detail.budget_tier} • visits: {detail.pricing_page_visits}
                </span>
              </div>
              <p className="mt-2 whitespace-pre-wrap rounded-lg border border-slate-200/70 bg-slate-50 p-3 text-xs leading-relaxed text-slate-700">
                {detail.inquiry_notes || "No inquiry notes provided."}
              </p>
            </section>

            {/* Email Composer Card */}
            <section
              aria-label="Outreach draft composer"
              className="card-elevated overflow-hidden rounded-xl"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/70 px-4 py-3">
                <div className="flex items-center gap-2">
                  <Mail aria-hidden="true" className="h-4 w-4 text-indigo-600" />
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      Outreach Draft Composer
                    </h2>
                    <p className="text-[11px] text-slate-500">
                      {detail.outreach_draft
                        ? `Playbook ${detail.outreach_draft.playbook_version} • Grounded & banned-claim guarded`
                        : "Draft will be generated when workflow runs to Pending Approval"}
                    </p>
                  </div>
                </div>

                {detail.outreach_draft && (
                  <div className="flex items-center gap-2.5">
                    <div className="w-24">
                      <div className="flex justify-end font-mono text-[11px] font-semibold tabular-nums text-slate-700">
                        <span className={overWordCap ? "text-rose-600" : ""}>
                          {liveWordCount}
                        </span>
                        <span className="text-slate-400">/{MAX_DRAFT_WORDS} w</span>
                      </div>
                      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className={`h-full rounded-full transition-all duration-200 ${wordBarColor}`}
                          style={{ width: `${wordPct}%` }}
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {detail.outreach_draft ? (
                <div className="divide-y divide-slate-100">
                  <div className="flex items-center gap-3 px-4 py-2.5 text-xs">
                    <span className="w-16 shrink-0 font-semibold text-slate-500">To</span>
                    <span className="font-mono text-slate-800">{detail.email}</span>
                  </div>

                  <div className="flex items-center gap-3 px-4 py-2 text-xs">
                    <label
                      htmlFor="draft-subject"
                      className="w-16 shrink-0 font-semibold text-slate-500"
                    >
                      Subject
                    </label>
                    <input
                      id="draft-subject"
                      type="text"
                      disabled={!canEditDraft}
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                      className="w-full rounded-md border border-transparent bg-transparent px-2 py-1 text-sm font-medium text-slate-900 transition-colors focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:text-slate-600"
                    />
                  </div>

                  <div className="p-4">
                    <label
                      htmlFor="draft-body"
                      className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-500"
                    >
                      Message Body
                    </label>
                    <textarea
                      id="draft-body"
                      rows={6}
                      disabled={!canEditDraft}
                      value={body}
                      onChange={(e) => setBody(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-relaxed text-slate-900 transition-colors focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:bg-slate-50 disabled:text-slate-600"
                    />
                    {overWordCap && (
                      <p className="mt-1.5 text-xs font-medium text-rose-700">
                        Exceeds playbook maximum of {MAX_DRAFT_WORDS} words. Shorten before saving.
                      </p>
                    )}

                    {draftError && (
                      <div
                        role="alert"
                        className="mt-2.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900"
                      >
                        {draftError}
                      </div>
                    )}

                    {canEditDraft && (
                      <div className="mt-3 flex justify-end">
                        <button
                          type="button"
                          onClick={handleSaveDraft}
                          disabled={savingDraft || overWordCap}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 shadow-2xs transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:opacity-50"
                        >
                          <Save aria-hidden="true" className="h-3.5 w-3.5 text-slate-600" />
                          {savingDraft ? "Saving..." : "Save Draft"}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <p className="p-4 text-xs text-slate-600">
                  No outreach draft exists yet. Click <strong>Run Workflow</strong> below to
                  enrich, score, draft, and queue this lead for human review.
                </p>
              )}
            </section>

            {/* Terminal Lock Status */}
            {detail.state === "EXECUTED" && (
              <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-950">
                <ShieldCheck
                  aria-hidden="true"
                  className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700"
                />
                <div>
                  <p className="font-bold">Executed &amp; Synced to CRM (Terminal State)</p>
                  <p className="mt-0.5 text-emerald-900">
                    Approved by{" "}
                    <span className="font-mono">
                      {detail.outreach_draft?.approved_by?.slice(0, 8) ?? "authorized user"}
                    </span>
                    {detail.outreach_draft?.approved_at &&
                      ` at ${new Date(detail.outreach_draft.approved_at).toLocaleString()}`}
                    . Further workflow mutations are locked by the FSM.
                  </p>
                </div>
              </div>
            )}

            {detail.state === "REJECTED" && (
              <div className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-950">
                <XCircle aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" />
                <div>
                  <p className="font-bold">Rejected &amp; Locked (CRM Sync Blocked)</p>
                  <p className="mt-0.5 text-rose-900">
                    External email and CRM dispatch are permanently disabled for this lead.
                  </p>
                </div>
              </div>
            )}

            {/* Reject Reason Inline Panel */}
            {isPendingApproval && showRejectBox && (
              <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
                <label
                  htmlFor="reject-reason-input"
                  className="block text-xs font-bold text-rose-950"
                >
                  Mandatory Rejection Reason
                </label>
                <textarea
                  id="reject-reason-input"
                  rows={2}
                  placeholder="e.g., Prospect timeline moved to next fiscal year / unqualified budget"
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-rose-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-rose-600 focus:outline-none focus:ring-2 focus:ring-rose-500/20"
                />
                <div className="mt-2.5 flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowRejectBox(false)}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleReject}
                    disabled={rejecting}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                  >
                    <XCircle aria-hidden="true" className="h-3.5 w-3.5" />
                    {rejecting ? "Rejecting..." : "Confirm Reject"}
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Sticky Footer with Governance Warning & HITL Actions */}
      {!loading && detail && (
        <div className="shrink-0 border-t border-slate-200 bg-white">
          {requiresManager && !isManager && !isTerminal && (
            <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-5 py-2.5 text-xs font-medium text-amber-950">
              <AlertTriangle
                aria-hidden="true"
                className="h-4 w-4 shrink-0 text-amber-600"
              />
              <span>
                <strong>Manager Approval Required:</strong> Deals ≥{" "}
                {formatCurrency(highValueThreshold)} require{" "}
                <code className="font-mono font-semibold">sales_manager</code> sign-off.
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
            <span className="font-mono text-[11px] tabular-nums text-slate-400">
              ID: {detail.id.slice(0, 8)}…
            </span>

            <div className="flex flex-wrap items-center gap-2">
              {canRunWorkflow && (
                <button
                  type="button"
                  onClick={handleRunWorkflow}
                  disabled={runningWorkflow}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Play aria-hidden="true" className="h-3.5 w-3.5" />
                  {runningWorkflow ? "Running FSM..." : "Run Workflow to HITL Gate"}
                </button>
              )}

              {isPendingApproval && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowRejectBox((prev) => !prev)}
                    disabled={approving || rejecting}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 transition-colors hover:bg-rose-50 disabled:opacity-50"
                  >
                    <XCircle aria-hidden="true" className="h-4 w-4" />
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={handleApprove}
                    disabled={approving || rejecting}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors disabled:opacity-50 ${
                      requiresManager && !isManager
                        ? "bg-amber-600 hover:bg-amber-700"
                        : "bg-emerald-600 hover:bg-emerald-700"
                    }`}
                  >
                    <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
                    {approving
                      ? "Executing..."
                      : requiresManager && !isManager
                        ? "Approve & Execute (Manager Gate)"
                        : "Approve & Execute"}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </dialog>
  );
}
