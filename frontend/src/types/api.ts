export type UserRole = "sales_rep" | "sales_manager";

export type LeadState =
  | "NEW"
  | "ENRICHED"
  | "SCORED"
  | "DRAFT_READY"
  | "PENDING_APPROVAL"
  | "EXECUTED"
  | "REJECTED";

export const FSM_STATES: LeadState[] = [
  "NEW",
  "ENRICHED",
  "SCORED",
  "DRAFT_READY",
  "PENDING_APPROVAL",
  "EXECUTED",
  "REJECTED",
];

export type AuditStatus =
  | "SUCCESS"
  | "RETRY_RECOVERED"
  | "FALLBACK_USED"
  | "FAILED"
  | "BLOCKED_RBAC";

export type BudgetTier = "enterprise" | "mid_market" | "smb" | "unknown";

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  role: UserRole;
}

export interface AuthUser {
  id: string;
  email: string;
  role: UserRole;
  exp: number;
}

export interface ScoreBreakdown {
  budget_pts: number;
  headcount_pts: number;
  visits_pts: number;
  intent_pts: number;
  source: "llm" | "fallback";
  rationale: string;
  confidence?: number;
  primary_pain_point?: string;
}

export interface OutreachDraft {
  id: string;
  lead_id: string;
  playbook_version: string;
  subject: string;
  body: string;
  word_count: number;
  edited_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
}

export interface Lead {
  id: string;
  owner_id: string;
  email: string;
  full_name: string;
  company_domain: string;
  company_size: number | null;
  industry: string | null;
  budget_tier: BudgetTier | string;
  pricing_page_visits: number;
  inquiry_notes: string;
  state: LeadState;
  total_score: number | null;
  score_breakdown: ScoreBreakdown | null;
  deal_value_usd: string | number;
  crm_synced: boolean;
  created_at: string;
  updated_at: string;
}

export interface LeadDetail extends Lead {
  outreach_draft: OutreachDraft | null;
}

export interface LeadIngestPayload {
  email: string;
  full_name: string;
  company_domain: string;
  budget_tier: BudgetTier;
  pricing_page_visits: number;
  inquiry_notes: string;
  deal_value_usd: string;
}

export interface LeadIngestResult {
  lead: Lead;
  deduplicated: boolean;
}

export interface CsvIngestSummary {
  created_count: number;
  deduplicated_count: number;
  failed_rows: Array<{ row: number; error: string }>;
  results: LeadIngestResult[];
}

export interface WorkflowRunResponse {
  run_id: string;
  lead: Lead;
  draft: OutreachDraft | null;
  steps_executed: string[];
}

export interface ApproveLeadResponse {
  run_id: string;
  lead: Lead;
  draft: OutreachDraft;
  crm_dispatch: Record<string, unknown>;
}

export interface RejectLeadResponse {
  run_id: string;
  lead: Lead;
  rejection_reason: string;
}

export interface ScoringConfig {
  id: number;
  weights: {
    budget_multiplier: number;
    headcount_multiplier: number;
    visits_multiplier: number;
  };
  confidence_threshold: number;
  high_value_deal_usd: string | number;
  updated_by: string | null;
  updated_at: string;
}

export interface ScoringWeightsUpdateRequest {
  budget_multiplier: number;
  headcount_multiplier: number;
  visits_multiplier: number;
  confidence_threshold?: number;
  high_value_deal_usd?: number;
}

export interface ExecutionLog {
  id: string;
  run_id: string;
  lead_id: string | null;
  actor_id: string | null;
  step_name: string;
  tool_input: Record<string, unknown>;
  tool_output: Record<string, unknown>;
  latency_ms: number;
  token_count: number;
  cost_usd: string | number;
  status: AuditStatus;
  created_at: string;
}

export interface AuditLogPage {
  total: number;
  limit: number;
  offset: number;
  items: ExecutionLog[];
}

export interface DigestLeadItem {
  lead_id: string;
  email: string;
  full_name: string;
  company_domain: string;
  state: LeadState;
  total_score: number | null;
  deal_value_usd: string | number;
  next_action: string;
}

export interface DailyDigest {
  generated_at: string;
  high_priority_high_value: DigestLeadItem[];
  stalled_in_approval: DigestLeadItem[];
  low_intent_nurture: DigestLeadItem[];
  markdown_digest: string;
}
