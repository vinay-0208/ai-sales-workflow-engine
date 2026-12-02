import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Database,
  Lock,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Workflow,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import { useAuth } from "../context/AuthContext";

const FSM_PIPELINE_STAGES = [
  "NEW",
  "ENRICHED",
  "SCORED",
  "DRAFT_READY",
  "PENDING_APPROVAL",
  "EXECUTED",
] as const;

export function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("rep@salesops.com");
  const [password, setPassword] = useState("RepPass123!");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate("/", { replace: true });
    } catch (err) {
      const msg =
        err instanceof ApiError ? err.detail : "Authentication failed. Check credentials.";
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-12">
      {/* Left Showcase Panel */}
      <aside className="dot-grid-dark relative flex flex-col justify-between border-b border-slate-800 px-6 py-10 text-white sm:px-12 lg:col-span-6 lg:border-r lg:border-b-0 lg:px-14 lg:py-12">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm ring-1 ring-white/15">
            <Workflow aria-hidden="true" className="h-5 w-5" />
          </span>
          <div className="flex items-center gap-2.5">
            <span className="text-base font-semibold tracking-tight text-white">
              SalesOps Engine
            </span>
            <span className="rounded border border-indigo-400/25 bg-indigo-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-indigo-200">
              GOVERNED FSM
            </span>
          </div>
        </div>

        <div className="my-10 space-y-8 lg:my-0">
          <div className="space-y-4">
            <p className="font-mono text-xs font-medium uppercase tracking-widest text-indigo-300">
              Control Plane • Revenue Operations
            </p>
            <h1 className="max-w-xl text-3xl font-bold tracking-tight text-white sm:text-4xl">
              Bounded AI Sales Operations with Deterministic Guardrails
            </h1>
            <p className="max-w-lg text-sm leading-relaxed text-slate-300">
              Every inbound lead is enriched, hybrid-scored, and drafted through strict
              Pydantic v2 contracts—then halted unconditionally at the human approval gate
              before any CRM mutation occurs.
            </p>
          </div>

          {/* 6-Stage FSM Diagram */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4 backdrop-blur-xs">
            <div className="mb-3 flex items-center justify-between text-[11px] font-medium text-slate-400">
              <span className="font-mono uppercase tracking-wider text-slate-300">
                Explicit Finite-State Machine
              </span>
              <span className="font-mono text-emerald-400">Zero state skips</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {FSM_PIPELINE_STAGES.map((stage, idx) => {
                const isGate = stage === "PENDING_APPROVAL";
                const isTerminal = stage === "EXECUTED";
                return (
                  <div key={stage} className="flex items-center gap-1.5">
                    <span
                      className={`rounded-md border px-2 py-1 font-mono text-[11px] font-semibold ${
                        isGate
                          ? "border-amber-400/40 bg-amber-500/15 text-amber-200"
                          : isTerminal
                            ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-200"
                            : "border-slate-700 bg-slate-800 text-slate-200"
                      }`}
                    >
                      {stage}
                    </span>
                    {idx < FSM_PIPELINE_STAGES.length - 1 && (
                      <ArrowRight
                        aria-hidden="true"
                        className="h-3 w-3 shrink-0 text-slate-500"
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Architecture Badges */}
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
              <Sparkles aria-hidden="true" className="h-4 w-4 text-indigo-400" />
              <p className="mt-2 text-xs font-semibold text-white">
                Pydantic v2 Schema Contracts
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Instructor retries + deterministic fallback
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
              <ShieldCheck aria-hidden="true" className="h-4 w-4 text-amber-400" />
              <p className="mt-2 text-xs font-semibold text-white">
                $25k RBAC Approval Gate
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Manager sign-off enforced via HTTP 403
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
              <Database aria-hidden="true" className="h-4 w-4 text-emerald-400" />
              <p className="mt-2 text-xs font-semibold text-white">
                Immutable PostgreSQL Audit Log
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Append-only trigger blocks UPDATE/DELETE
              </p>
            </div>
          </div>
        </div>

        <p className="font-mono text-[11px] text-slate-500">
          FastAPI + PostgreSQL 16 + SQLAlchemy Async • Backend {api.baseUrl}
        </p>
      </aside>

      {/* Right Auth Panel */}
      <main className="flex items-center justify-center bg-[#F8FAFC] px-6 py-12 lg:col-span-6 lg:px-12">
        <div className="w-full max-w-md">
          <div className="mb-6">
            <h2 className="text-2xl font-bold tracking-tight text-slate-900">
              Sign in to Control Plane
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Authenticate with your JWT workspace credentials or select a seeded demo role.
            </p>
          </div>

          <div className="card-elevated rounded-xl p-6">
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Work Email
                </label>
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 transition-colors focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Password
                </label>
                <input
                  id="login-password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 transition-colors focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>

              {error && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900"
                >
                  <AlertCircle
                    aria-hidden="true"
                    className="mt-0.5 h-4 w-4 shrink-0 text-rose-600"
                  />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 disabled:opacity-50"
              >
                <Lock aria-hidden="true" className="h-4 w-4" />
                {submitting ? "Authenticating..." : "Sign In"}
              </button>
            </form>

            {/* Demo Role Cards */}
            <div className="mt-6 border-t border-slate-200 pt-5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Demo Role Quick-Fill
              </p>
              <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => {
                    setEmail("rep@salesops.com");
                    setPassword("RepPass123!");
                  }}
                  className={`group rounded-lg border p-3 text-left transition-all ${
                    email === "rep@salesops.com"
                      ? "border-indigo-500 bg-indigo-50/50 ring-2 ring-indigo-500/15"
                      : "border-slate-200 bg-slate-50/70 hover:border-slate-300 hover:bg-white"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                      <UserCheck aria-hidden="true" className="h-3.5 w-3.5 text-sky-600" />
                      Sales Representative
                    </span>
                    <span className="rounded bg-sky-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-800">
                      &lt; $25k
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-slate-600">
                    rep@salesops.com
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Owned leads • $25k limit
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setEmail("manager@salesops.com");
                    setPassword("MgrPass123!");
                  }}
                  className={`group rounded-lg border p-3 text-left transition-all ${
                    email === "manager@salesops.com"
                      ? "border-indigo-500 bg-indigo-50/50 ring-2 ring-indigo-500/15"
                      : "border-slate-200 bg-slate-50/70 hover:border-slate-300 hover:bg-white"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                      <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-indigo-600" />
                      Sales Manager
                    </span>
                    <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-800">
                      ADMIN
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-slate-600">
                    manager@salesops.com
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Full override &amp; audit
                  </p>
                </button>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
