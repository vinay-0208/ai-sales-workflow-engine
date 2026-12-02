import type {
  ApproveLeadResponse,
  AuditLogPage,
  AuditStatus,
  CsvIngestSummary,
  DailyDigest,
  Lead,
  LeadDetail,
  LeadIngestPayload,
  LeadIngestResult,
  LeadState,
  OutreachDraft,
  RejectLeadResponse,
  ScoringConfig,
  ScoringWeightsUpdateRequest,
  TokenResponse,
  WorkflowRunResponse,
} from "../types/api";

const API_BASE_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://localhost:8000";

const DEFAULT_WEBHOOK_SECRET =
  (import.meta.env.VITE_WEBHOOK_SECRET as string | undefined) ||
  "dev-webhook-secret-change-in-production";

export class ApiError extends Error {
  status: number;
  detail: string;
  raw: unknown;

  constructor(status: number, detail: string, raw?: unknown) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.raw = raw;
  }
}

let tokenGetter: () => string | null = () => null;
let unauthorizedHandler: (() => void) | null = null;

export function configureApiAuth(
  getToken: () => string | null,
  onUnauthorized: () => void
): void {
  tokenGetter = getToken;
  unauthorizedHandler = onUnauthorized;
}

function extractErrorDetail(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") return fallback;
  const record = payload as Record<string, unknown>;
  if (typeof record.detail === "string" && record.detail.trim()) {
    return record.detail;
  }
  if (Array.isArray(record.detail)) {
    const messages = record.detail
      .map((item) => {
        if (item && typeof item === "object") {
          const entry = item as Record<string, unknown>;
          const loc = Array.isArray(entry.loc) ? entry.loc.slice(1).join(".") : "";
          const msg = typeof entry.msg === "string" ? entry.msg : JSON.stringify(entry);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(item);
      })
      .filter(Boolean);
    if (messages.length > 0) return messages.join(" • ");
  }
  return fallback;
}

async function request<T>(
  path: string,
  options: RequestInit & { skipAuthRedirect?: boolean; skipAuthHeader?: boolean } = {}
): Promise<T> {
  const { skipAuthRedirect, skipAuthHeader, headers: customHeaders, ...fetchOptions } =
    options;

  const headers = new Headers(customHeaders);
  if (!skipAuthHeader) {
    const token = tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }
  if (
    fetchOptions.body &&
    !(fetchOptions.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...fetchOptions,
      headers,
    });
  } catch (err) {
    throw new ApiError(
      0,
      `Cannot reach backend API at ${API_BASE_URL}. Verify FastAPI is running.`,
      err
    );
  }

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await response.json().catch(() => null) : await response.text();

  if (!response.ok) {
    const detail = extractErrorDetail(
      data,
      `Request failed with HTTP ${response.status}`
    );
    if (response.status === 401 && !skipAuthRedirect && unauthorizedHandler) {
      unauthorizedHandler();
    }
    throw new ApiError(response.status, detail, data);
  }

  return data as T;
}

export const api = {
  baseUrl: API_BASE_URL,

  login(email: string, password: string): Promise<TokenResponse> {
    return request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
      skipAuthHeader: true,
      skipAuthRedirect: true,
    });
  },

  listLeads(params?: { state?: LeadState | "ALL" }): Promise<Lead[]> {
    const query = new URLSearchParams();
    if (params?.state && params.state !== "ALL") {
      query.set("state", params.state);
    }
    const qs = query.toString();
    return request<Lead[]>(`/leads${qs ? `?${qs}` : ""}`);
  },

  getLeadDetail(leadId: string): Promise<LeadDetail> {
    return request<LeadDetail>(`/leads/${leadId}`);
  },

  ingestCsv(file: File): Promise<CsvIngestSummary> {
    const formData = new FormData();
    formData.append("file", file);
    return request<CsvIngestSummary>("/leads/ingest/csv", {
      method: "POST",
      body: formData,
    });
  },

  ingestWebhook(
    payload: LeadIngestPayload,
    webhookSecret?: string
  ): Promise<LeadIngestResult> {
    return request<LeadIngestResult>("/leads/webhook", {
      method: "POST",
      headers: {
        "X-Webhook-Secret": webhookSecret ?? DEFAULT_WEBHOOK_SECRET,
      },
      body: JSON.stringify(payload),
      // Keep user logged in if an invalid webhook secret triggers 401
      skipAuthRedirect: true,
    });
  },

  runWorkflow(leadId: string): Promise<WorkflowRunResponse> {
    return request<WorkflowRunResponse>(`/leads/${leadId}/run`, {
      method: "POST",
    });
  },

  updateDraft(
    leadId: string,
    payload: { subject?: string; body?: string }
  ): Promise<OutreachDraft> {
    return request<OutreachDraft>(`/leads/${leadId}/draft`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  approveLead(leadId: string): Promise<ApproveLeadResponse> {
    return request<ApproveLeadResponse>(`/leads/${leadId}/approve`, {
      method: "POST",
    });
  },

  rejectLead(leadId: string, reason: string): Promise<RejectLeadResponse> {
    return request<RejectLeadResponse>(`/leads/${leadId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  getDailyDigest(): Promise<DailyDigest> {
    return request<DailyDigest>("/reports/daily-digest");
  },

  getScoringWeights(): Promise<ScoringConfig> {
    return request<ScoringConfig>("/admin/scoring-weights");
  },

  updateScoringWeights(
    payload: ScoringWeightsUpdateRequest
  ): Promise<ScoringConfig> {
    return request<ScoringConfig>("/admin/scoring-weights", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getAuditLogs(params?: {
    step_name?: string;
    status?: AuditStatus | "";
    lead_id?: string;
    run_id?: string;
    limit?: number;
    offset?: number;
  }): Promise<AuditLogPage> {
    const query = new URLSearchParams();
    if (params?.step_name) query.set("step_name", params.step_name);
    if (params?.status) query.set("status", params.status);
    if (params?.lead_id) query.set("lead_id", params.lead_id);
    if (params?.run_id) query.set("run_id", params.run_id);
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.offset !== undefined) query.set("offset", String(params.offset));
    const qs = query.toString();
    return request<AuditLogPage>(`/admin/audit-logs${qs ? `?${qs}` : ""}`);
  },
};
