import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  FileSpreadsheet,
  KeyRound,
  Plus,
  Upload,
  X,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { useToast } from "../context/ToastContext";
import type { BudgetTier, CsvIngestSummary } from "../types/api";

interface ModalBaseProps {
  open: boolean;
  onClose: () => void;
  onIngested: () => void;
}

export function CsvUploadModal({ open, onClose, onIngested }: ModalBaseProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const { notify } = useToast();

  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<CsvIngestSummary | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setError(null);
      setSummary(null);
      setFile(null);
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Select a UTF-8 CSV file to upload.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.ingestCsv(file);
      setSummary(res);
      notify(
        "success",
        "CSV ingestion complete",
        `${res.created_count} created, ${res.deduplicated_count} deduplicated, ${res.failed_rows.length} failed`
      );
      onIngested();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "CSV upload failed";
      setError(msg);
      notify("error", "CSV ingestion failed", msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={onClose}
      className="app-dialog app-modal"
    >
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <FileSpreadsheet aria-hidden="true" className="h-5 w-5 text-blue-600" />
          <h1 id={titleId} className="text-base font-bold text-slate-900">
            Bulk CSV Lead Ingestion
          </h1>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close CSV upload modal"
          className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
        >
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 p-5">
        <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
          <p className="font-semibold text-slate-800">Required CSV Header Columns:</p>
          <p className="mt-1 font-mono text-[11px] break-all text-slate-700">
            email,full_name,company_domain,budget_tier,pricing_page_visits,inquiry_notes,deal_value_usd
          </p>
          <p className="mt-1.5 text-[11px] text-slate-500">
            Duplicate emails increment visits &amp; append notes. Leading spreadsheet
            formula characters (=, +, -, @) are automatically sanitized server-side.
          </p>
        </div>

        <div>
          <label
            htmlFor="csv-file-input"
            className="block text-xs font-semibold text-slate-700"
          >
            Select CSV File
          </label>
          <input
            id="csv-file-input"
            type="file"
            accept=".csv,text/csv"
            autoFocus
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="mt-1.5 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 file:mr-3 file:rounded file:border-0 file:bg-blue-50 file:px-3 file:py-1 file:text-xs file:font-semibold file:text-blue-700 hover:file:bg-blue-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
          />
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-900"
          >
            <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {summary && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-950">
            <div className="flex items-center gap-1.5 font-semibold">
              <CheckCircle2 aria-hidden="true" className="h-4 w-4 text-emerald-700" />
              <span>
                Created {summary.created_count} • Deduplicated {summary.deduplicated_count} •
                Failed {summary.failed_rows.length}
              </span>
            </div>
            {summary.failed_rows.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-red-800">
                {summary.failed_rows.slice(0, 4).map((r) => (
                  <li key={r.row}>
                    Row {r.row}: {r.error}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close
          </button>
          <button
            type="submit"
            disabled={submitting || !file}
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Upload aria-hidden="true" className="h-3.5 w-3.5" />
            {submitting ? "Uploading..." : "Upload CSV"}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function AddInboundLeadModal({ open, onClose, onIngested }: ModalBaseProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const { notify } = useToast();

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [companyDomain, setCompanyDomain] = useState("");
  const [budgetTier, setBudgetTier] = useState<BudgetTier>("enterprise");
  const [visits, setVisits] = useState("4");
  const [dealValue, setDealValue] = useState("35000");
  const [notes, setNotes] = useState("");
  const [webhookSecret, setWebhookSecret] = useState(
    (import.meta.env.VITE_WEBHOOK_SECRET as string | undefined) ||
      "dev-webhook-secret-change-in-production"
  );
  const [showSecret, setShowSecret] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setError(null);
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.ingestWebhook(
        {
          email: email.trim(),
          full_name: fullName.trim(),
          company_domain: companyDomain.trim(),
          budget_tier: budgetTier,
          pricing_page_visits: Math.max(0, Number.parseInt(visits || "0", 10) || 0),
          inquiry_notes: notes.trim(),
          deal_value_usd: dealValue.trim() || "0.00",
        },
        webhookSecret
      );
      notify(
        "success",
        res.deduplicated ? "Lead deduplicated & updated" : "Inbound lead ingested",
        `${res.lead.full_name} (${res.lead.company_domain}) added to queue.`
      );
      setEmail("");
      setFullName("");
      setCompanyDomain("");
      setNotes("");
      onIngested();
      onClose();
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `HTTP ${err.status}: ${err.detail}`
          : "Failed to ingest lead";
      setError(msg);
      notify("error", "Inbound lead rejected", msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={onClose}
      className="app-dialog app-modal"
    >
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <Plus aria-hidden="true" className="h-5 w-5 text-blue-600" />
          <h1 id={titleId} className="text-base font-bold text-slate-900">
            Add Inbound Lead (Webhook)
          </h1>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close add inbound lead modal"
          className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
        >
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-3.5 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="lead-email" className="block text-xs font-semibold text-slate-700">
              Work Email *
            </label>
            <input
              id="lead-email"
              type="email"
              required
              autoFocus
              placeholder="vp.ops@acmecorp.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>
          <div>
            <label htmlFor="lead-name" className="block text-xs font-semibold text-slate-700">
              Full Name *
            </label>
            <input
              id="lead-name"
              type="text"
              required
              placeholder="Jordan Rivera"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="lead-domain" className="block text-xs font-semibold text-slate-700">
              Company Domain *
            </label>
            <input
              id="lead-domain"
              type="text"
              required
              placeholder="acmecorp.com"
              value={companyDomain}
              onChange={(e) => setCompanyDomain(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>
          <div>
            <label htmlFor="lead-budget" className="block text-xs font-semibold text-slate-700">
              Budget Tier
            </label>
            <select
              id="lead-budget"
              value={budgetTier}
              onChange={(e) => setBudgetTier(e.target.value as BudgetTier)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            >
              <option value="enterprise">enterprise</option>
              <option value="mid_market">mid_market</option>
              <option value="smb">smb</option>
              <option value="unknown">unknown</option>
            </select>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="lead-deal" className="block text-xs font-semibold text-slate-700">
              Deal Value (USD)
            </label>
            <input
              id="lead-deal"
              type="number"
              min="0"
              step="100"
              value={dealValue}
              onChange={(e) => setDealValue(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>
          <div>
            <label htmlFor="lead-visits" className="block text-xs font-semibold text-slate-700">
              Pricing Page Visits
            </label>
            <input
              id="lead-visits"
              type="number"
              min="0"
              value={visits}
              onChange={(e) => setVisits(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>
        </div>

        <div>
          <label htmlFor="lead-notes" className="block text-xs font-semibold text-slate-700">
            Inquiry Notes
          </label>
          <textarea
            id="lead-notes"
            rows={3}
            placeholder="Urgent Q4 migration and enterprise pricing demo requested..."
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
          />
        </div>

        <div>
          <button
            type="button"
            onClick={() => setShowSecret((prev) => !prev)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-blue-700"
          >
            <KeyRound aria-hidden="true" className="h-3.5 w-3.5" />
            {showSecret ? "Hide X-Webhook-Secret" : "Configure X-Webhook-Secret header"}
          </button>
          {showSecret && (
            <input
              aria-label="X-Webhook-Secret header value"
              type="text"
              value={webhookSecret}
              onChange={(e) => setWebhookSecret(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-900"
          >
            <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Plus aria-hidden="true" className="h-3.5 w-3.5" />
            {submitting ? "Submitting..." : "Ingest Lead"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
