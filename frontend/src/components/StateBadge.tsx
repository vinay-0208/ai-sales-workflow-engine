import { ShieldAlert, ShieldCheck, UserCheck } from "lucide-react";
import type { AuditStatus, LeadState, UserRole } from "../types/api";

const LEAD_STATE_CONFIG: Record<
  LeadState,
  { label: string; pillClass: string; dotClass: string }
> = {
  NEW: {
    label: "New",
    pillClass: "bg-slate-100 text-slate-700 border-slate-200",
    dotClass: "bg-slate-500",
  },
  ENRICHED: {
    label: "Enriched",
    pillClass: "bg-sky-50 text-sky-800 border-sky-200",
    dotClass: "bg-sky-500",
  },
  SCORED: {
    label: "Scored",
    pillClass: "bg-indigo-50 text-indigo-800 border-indigo-200",
    dotClass: "bg-indigo-500",
  },
  DRAFT_READY: {
    label: "Draft Ready",
    pillClass: "bg-violet-50 text-violet-800 border-violet-200",
    dotClass: "bg-violet-500",
  },
  PENDING_APPROVAL: {
    label: "Pending Approval",
    pillClass: "bg-amber-50 text-amber-900 border-amber-200",
    dotClass: "bg-amber-500",
  },
  EXECUTED: {
    label: "Executed",
    pillClass: "bg-emerald-50 text-emerald-800 border-emerald-200",
    dotClass: "bg-emerald-500",
  },
  REJECTED: {
    label: "Rejected",
    pillClass: "bg-rose-50 text-rose-800 border-rose-200",
    dotClass: "bg-rose-500",
  },
};

export function LeadStateBadge({ state }: { state: LeadState }) {
  const cfg = LEAD_STATE_CONFIG[state] ?? LEAD_STATE_CONFIG.NEW;
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-tight ${cfg.pillClass}`}
    >
      <span
        aria-hidden="true"
        className={`h-1.5 w-1.5 shrink-0 rounded-full ${cfg.dotClass}`}
      />
      <span>{cfg.label}</span>
    </span>
  );
}

const AUDIT_STATUS_CONFIG: Record<
  AuditStatus,
  { pillClass: string; dotClass: string }
> = {
  SUCCESS: {
    pillClass: "bg-emerald-50 text-emerald-800 border-emerald-200",
    dotClass: "bg-emerald-500",
  },
  RETRY_RECOVERED: {
    pillClass: "bg-sky-50 text-sky-800 border-sky-200",
    dotClass: "bg-sky-500",
  },
  FALLBACK_USED: {
    pillClass: "bg-amber-50 text-amber-900 border-amber-200",
    dotClass: "bg-amber-500",
  },
  FAILED: {
    pillClass: "bg-rose-50 text-rose-800 border-rose-200",
    dotClass: "bg-rose-500",
  },
  BLOCKED_RBAC: {
    pillClass: "bg-rose-100 text-rose-900 border-rose-300",
    dotClass: "bg-rose-600",
  },
};

export function AuditStatusBadge({ status }: { status: AuditStatus }) {
  const cfg = AUDIT_STATUS_CONFIG[status] ?? AUDIT_STATUS_CONFIG.SUCCESS;
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold ${cfg.pillClass}`}
    >
      {status === "BLOCKED_RBAC" ? (
        <ShieldAlert aria-hidden="true" className="h-3 w-3 shrink-0 text-rose-700" />
      ) : (
        <span
          aria-hidden="true"
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${cfg.dotClass}`}
        />
      )}
      {status}
    </span>
  );
}

export function RoleBadge({
  role,
  variant = "dark",
}: {
  role: UserRole;
  variant?: "dark" | "light";
}) {
  if (variant === "dark") {
    if (role === "sales_manager") {
      return (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-indigo-400/30 bg-indigo-500/15 px-2.5 py-1 font-mono text-[11px] font-medium text-indigo-200">
          <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-indigo-300" />
          sales_manager
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-sky-400/30 bg-sky-500/15 px-2.5 py-1 font-mono text-[11px] font-medium text-sky-200">
        <UserCheck aria-hidden="true" className="h-3.5 w-3.5 text-sky-300" />
        sales_rep
      </span>
    );
  }

  if (role === "sales_manager") {
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-mono text-[11px] font-semibold text-indigo-800">
        <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5" />
        sales_manager
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-sky-200 bg-sky-50 px-2.5 py-1 font-mono text-[11px] font-semibold text-sky-800">
      <UserCheck aria-hidden="true" className="h-3.5 w-3.5" />
      sales_rep
    </span>
  );
}

const MONOGRAM_PALETTES = [
  "bg-indigo-50 text-indigo-700 border-indigo-200/80",
  "bg-sky-50 text-sky-700 border-sky-200/80",
  "bg-emerald-50 text-emerald-700 border-emerald-200/80",
  "bg-violet-50 text-violet-700 border-violet-200/80",
  "bg-amber-50 text-amber-800 border-amber-200/80",
];

function getMonogramInitials(domain: string): string {
  const clean = domain
    .trim()
    .replace(/^www\./i, "")
    .split(".")[0]
    .replace(/[^a-zA-Z0-9]/g, "");
  if (!clean) return "CO";
  if (clean.length === 1) return clean.toUpperCase();
  return clean.slice(0, 2).toUpperCase();
}

function getPaletteIndex(domain: string): number {
  let hash = 0;
  for (let i = 0; i < domain.length; i += 1) {
    hash = (hash * 31 + domain.charCodeAt(i)) >>> 0;
  }
  return hash % MONOGRAM_PALETTES.length;
}

export function CompanyAvatar({
  domain,
  size = "md",
}: {
  domain: string;
  size?: "sm" | "md";
}) {
  const initials = getMonogramInitials(domain);
  const palette = MONOGRAM_PALETTES[getPaletteIndex(domain.toLowerCase())];
  const dims = size === "sm" ? "h-8 w-8 text-[11px]" : "h-9 w-9 text-xs";

  return (
    <span
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-lg border font-mono font-bold tracking-tight ${dims} ${palette}`}
    >
      {initials}
    </span>
  );
}

export function formatCurrency(value: string | number): string {
  const num = typeof value === "string" ? Number.parseFloat(value) : value;
  if (Number.isNaN(num)) return "$0";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(num);
}

export function parseDealValue(value: string | number): number {
  const num = typeof value === "string" ? Number.parseFloat(value) : value;
  return Number.isNaN(num) ? 0 : num;
}
