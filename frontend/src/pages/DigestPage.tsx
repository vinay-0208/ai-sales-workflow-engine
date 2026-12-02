import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Clock,
  Copy,
  Eye,
  Flame,
  Loader2,
  RefreshCw,
  Sprout,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { HitlReviewDrawer } from "../components/HitlReviewDrawer";
import { CompanyAvatar, LeadStateBadge, formatCurrency } from "../components/StateBadge";
import { useToast } from "../context/ToastContext";
import type { DailyDigest, DigestLeadItem } from "../types/api";

function humanizeNextAction(rawAction: string): string {
  if (rawAction.includes("POST /leads/{id}/run")) {
    return "Run automated enrichment, scoring, and outreach drafting to queue for HITL approval";
  }
  return rawAction;
}

interface TierSectionProps {
  title: string;
  subtitle: string;
  items: DigestLeadItem[];
  tone: "high" | "stalled" | "low";
  onInspect: (leadId: string) => void;
}

function DigestTierSection({
  title,
  subtitle,
  items,
  tone,
  onInspect,
}: TierSectionProps) {
  const Icon = tone === "high" ? Flame : tone === "stalled" ? Clock : Sprout;
  const iconBadge =
    tone === "high"
      ? "bg-amber-50 text-amber-700 border-amber-200"
      : tone === "stalled"
        ? "bg-rose-50 text-rose-700 border-rose-200"
        : "bg-slate-100 text-slate-600 border-slate-200";

  return (
    <section className="card-elevated overflow-hidden rounded-xl">
      <div className="flex items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/70 px-5 py-3.5">
        <div className="flex items-center gap-3">
          <span
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${iconBadge}`}
          >
            <Icon aria-hidden="true" className="h-4 w-4" />
          </span>
          <div>
            <h2 className="text-sm font-bold text-slate-900">{title}</h2>
            <p className="text-xs text-slate-500">{subtitle}</p>
          </div>
        </div>
        <span className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-mono text-xs font-semibold tabular-nums text-slate-800">
          {items.length}
        </span>
      </div>

      {items.length === 0 ? (
        <p className="px-5 py-6 text-xs text-slate-500">
          No active leads currently in this risk tier.
        </p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((item) => (
            <li
              key={item.lead_id}
              onClick={() => onInspect(item.lead_id)}
              className="flex cursor-pointer flex-col justify-between gap-3 px-5 py-3.5 transition-colors hover:bg-slate-50/90 sm:flex-row sm:items-center"
            >
              <div className="flex min-w-0 items-start gap-3">
                <CompanyAvatar domain={item.company_domain} size="sm" />
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{item.full_name}</span>
                    <span className="font-mono text-xs text-slate-500">
                      {item.company_domain}
                    </span>
                    <LeadStateBadge state={item.state} />
                  </div>
                  <p className="text-xs text-slate-600">
                    <span className="font-semibold text-indigo-700">Next Action: </span>
                    {humanizeNextAction(item.next_action)}
                  </p>
                </div>
              </div>

              <div
                className="flex shrink-0 items-center gap-4"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="text-right font-mono text-xs tabular-nums">
                  <p className="font-bold text-slate-900">
                    {formatCurrency(item.deal_value_usd)}
                  </p>
                  <p className="text-slate-500">
                    Score: {item.total_score !== null ? item.total_score.toFixed(1) : "—"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onInspect(item.lead_id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
                >
                  <Eye aria-hidden="true" className="h-3.5 w-3.5 text-slate-500" />
                  Review
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function DigestPage() {
  const { notify } = useToast();
  const [digest, setDigest] = useState<DailyDigest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showMarkdown, setShowMarkdown] = useState(false);
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);

  const loadDigest = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getDailyDigest();
      setDigest(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load daily digest");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDigest();
  }, [loadDigest]);

  const handleCopyMarkdown = async () => {
    if (!digest) return;
    try {
      await navigator.clipboard.writeText(digest.markdown_digest);
      notify("success", "Copied Markdown digest", "Ready to paste into Slack or email.");
    } catch {
      notify("error", "Clipboard unavailable", "Select and copy the Markdown preview manually.");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            End-of-Day Pipeline Digest
          </h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Active leads grouped by risk tier and recommended next action
            {digest && ` • Generated ${new Date(digest.generated_at).toLocaleString()}`}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowMarkdown((prev) => !prev)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:border-slate-300 hover:bg-slate-50"
          >
            {showMarkdown ? "Hide Markdown" : "View Markdown"}
          </button>
          <button
            type="button"
            onClick={() => void handleCopyMarkdown()}
            disabled={!digest}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:opacity-50"
          >
            <Copy aria-hidden="true" className="h-3.5 w-3.5 text-slate-500" />
            Copy Markdown
          </button>
          <button
            type="button"
            onClick={() => void loadDigest()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700"
          >
            <RefreshCw aria-hidden="true" className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900"
        >
          <AlertTriangle aria-hidden="true" className="h-4 w-4 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
          <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin text-indigo-600" />
          <span>Aggregating pipeline risk tiers...</span>
        </div>
      ) : (
        digest && (
          <div className="space-y-4">
            {showMarkdown && (
              <pre className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0F172A] p-4 font-mono text-xs leading-relaxed text-slate-100">
                {digest.markdown_digest}
              </pre>
            )}

            <DigestTierSection
              title="High Priority / High Value"
              subtitle="Score ≥ 75 or Deal ≥ $25,000"
              items={digest.high_priority_high_value}
              tone="high"
              onInspect={setSelectedLeadId}
            />

            <DigestTierSection
              title="Stalled in Approval (> 4 Hours)"
              subtitle="Awaiting approval for > 4 hours"
              items={digest.stalled_in_approval}
              tone="stalled"
              onInspect={setSelectedLeadId}
            />

            <DigestTierSection
              title="Low Intent / Nurture"
              subtitle="Score < 50 — Automated nurture recommended"
              items={digest.low_intent_nurture}
              tone="low"
              onInspect={setSelectedLeadId}
            />
          </div>
        )
      )}

      <HitlReviewDrawer
        leadId={selectedLeadId}
        onClose={() => setSelectedLeadId(null)}
        onLeadMutated={() => void loadDigest()}
      />
    </div>
  );
}
