import { Fragment } from "react";
import { Check, Lock, ShieldCheck, XCircle } from "lucide-react";
import type { LeadState } from "../types/api";

const LINEAR_STAGES: Array<{ key: LeadState; shortLabel: string }> = [
  { key: "NEW", shortLabel: "New" },
  { key: "ENRICHED", shortLabel: "Enriched" },
  { key: "SCORED", shortLabel: "Scored" },
  { key: "DRAFT_READY", shortLabel: "Draft" },
  { key: "PENDING_APPROVAL", shortLabel: "HITL Gate" },
];

function stageIndex(state: LeadState): number {
  if (state === "EXECUTED" || state === "REJECTED") return LINEAR_STAGES.length;
  return LINEAR_STAGES.findIndex((s) => s.key === state);
}

export function FsmStepper({
  state,
  crmSynced,
}: {
  state: LeadState;
  crmSynced: boolean;
}) {
  const currentIdx = stageIndex(state);
  const isExecuted = state === "EXECUTED";
  const isRejected = state === "REJECTED";

  return (
    <div className="card-elevated rounded-xl p-4">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Explicit FSM Lifecycle
        </span>
        {isExecuted && crmSynced ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
            <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-emerald-600" />
            Synced to CRM (Locked)
          </span>
        ) : isRejected ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[11px] font-semibold text-rose-800">
            <Lock aria-hidden="true" className="h-3.5 w-3.5 text-rose-600" />
            Rejected • CRM Sync Blocked
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-mono text-[11px] font-medium text-slate-600">
            <Lock aria-hidden="true" className="h-3 w-3 text-slate-400" />
            crm_synced = false
          </span>
        )}
      </div>

      {/* Connected Horizontal Node Stepper */}
      <ol
        aria-label="Workflow state progression"
        className="flex items-start justify-between gap-1 overflow-x-auto pb-1"
      >
        {LINEAR_STAGES.map((stage, idx) => {
          const completed = idx < currentIdx;
          const active = idx === currentIdx;
          return (
            <Fragment key={stage.key}>
              <li className="flex min-w-[4.25rem] flex-col items-center text-center">
                <span
                  className={`flex h-7 w-7 items-center justify-center rounded-full border text-[11px] font-bold transition-colors ${
                    active
                      ? "border-indigo-600 bg-indigo-600 text-white ring-4 ring-indigo-500/15"
                      : completed
                        ? "border-emerald-600 bg-emerald-600 text-white"
                        : "border-slate-300 bg-white text-slate-400"
                  }`}
                >
                  {completed ? (
                    <Check aria-hidden="true" className="h-3.5 w-3.5" />
                  ) : (
                    idx + 1
                  )}
                </span>
                <span
                  className={`mt-1.5 text-[11px] font-medium leading-tight ${
                    active
                      ? "font-semibold text-indigo-700"
                      : completed
                        ? "text-slate-700"
                        : "text-slate-400"
                  }`}
                >
                  {stage.shortLabel}
                </span>
              </li>
              <div
                aria-hidden="true"
                className={`mt-3.5 h-0.5 flex-1 rounded-full ${
                  completed ? "bg-emerald-500" : "bg-slate-200"
                }`}
              />
            </Fragment>
          );
        })}

        <li className="flex min-w-[4.5rem] flex-col items-center text-center">
          <span
            className={`flex h-7 w-7 items-center justify-center rounded-full border text-[11px] font-bold transition-colors ${
              isExecuted
                ? "border-emerald-600 bg-emerald-600 text-white ring-4 ring-emerald-500/15"
                : isRejected
                  ? "border-rose-600 bg-rose-600 text-white ring-4 ring-rose-500/15"
                  : "border-dashed border-slate-300 bg-white text-slate-400"
            }`}
          >
            {isExecuted ? (
              <Check aria-hidden="true" className="h-3.5 w-3.5" />
            ) : isRejected ? (
              <XCircle aria-hidden="true" className="h-3.5 w-3.5" />
            ) : (
              "6"
            )}
          </span>
          <span
            className={`mt-1.5 text-[11px] font-semibold leading-tight ${
              isExecuted
                ? "text-emerald-700"
                : isRejected
                  ? "text-rose-700"
                  : "text-slate-400"
            }`}
          >
            {isRejected ? "Rejected" : "Executed"}
          </span>
        </li>
      </ol>
    </div>
  );
}
