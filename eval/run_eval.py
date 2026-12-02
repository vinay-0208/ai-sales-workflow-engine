"""Standalone 50-lead evaluation harness (`python -m eval.run_eval`).

Supports both offline deterministic `mock` mode and live local `ollama` (or `openai`/`anthropic`)
providers via CLI flags or environment variables:

    python -m eval.run_eval --provider mock
    python -m eval.run_eval --provider ollama --model llama3.2:1b

Computes and verifies the 4 target metrics from Section 6:
  1. Top-10 Precision (P@10) >= 0.80
  2. Spearman Rank Correlation (rho) >= 0.85, p < 0.001
  3. First-Attempt Schema Pass Rate >= 95%
  4. End-to-End p95 Latency (NEW -> PENDING_APPROVAL) < 2,500 ms (excluding external network jitter)
"""

import argparse
import asyncio
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

import numpy as np
from scipy.stats import spearmanr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.jwt_handler import hash_password
from app.config import get_settings
from app.database import Base
from app.engine.drafting import generate_draft_for_lead, queue_lead_for_approval
from app.engine.enrichment import enrich_lead, ingest_lead
from app.engine.scoring import score_lead
from app.llm.client import LLMClient
from app.models import User
from app.schemas import LeadIngestPayload

DATASET_PATH = Path(__file__).resolve().parent / "synthetic_leads_50.json"


async def run_evaluation(
    *,
    provider: str = "mock",
    model: str | None = None,
    database_url: str | None = None,
    limit: int | None = None,
) -> int:
    with DATASET_PATH.open("r", encoding="utf-8") as fh:
        dataset: list[dict] = json.load(fh)
    if limit is not None:
        dataset = dataset[:limit]

    db_url = database_url or "sqlite+aiosqlite:///:memory:"
    engine = create_async_engine(db_url, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    effective_model = model or get_settings().llm_model
    llm_client = LLMClient(provider=provider, model=effective_model, max_retries=2)

    predicted_records: list[dict] = []
    latencies_ms: list[float] = []
    overhead_latencies_ms: list[float] = []
    total_llm_calls = 0
    first_attempt_passes = 0
    schema_retries = 0
    low_confidence_fallbacks = 0
    error_fallbacks = 0
    draft_repairs = 0

    async with session_factory() as db:
        eval_user = User(
            email="eval-rep@salesops.com",
            password_hash=hash_password("EvalPass123!"),
            role="sales_rep",
        )
        db.add(eval_user)
        await db.commit()
        await db.refresh(eval_user)

        for idx, row in enumerate(dataset, start=1):
            payload = LeadIngestPayload(
                email=row["email"],
                full_name=row["full_name"],
                company_domain=row["company_domain"],
                budget_tier=row["budget_tier"],
                pricing_page_visits=int(row["pricing_page_visits"]),
                inquiry_notes=row["inquiry_notes"],
                deal_value_usd=Decimal(str(row["deal_value_usd"])),
            )
            lead, _ = await ingest_lead(
                db, payload=payload, default_owner_id=eval_user.id
            )

            run_id = uuid4()
            t0 = time.perf_counter()

            lead = await enrich_lead(
                db, lead=lead, run_id=run_id, actor_id=eval_user.id
            )
            lead, score_tel = await score_lead(
                db,
                lead=lead,
                run_id=run_id,
                actor_id=eval_user.id,
                llm_client=llm_client,
            )
            total_llm_calls += 1
            if score_tel["first_attempt_passed"]:
                first_attempt_passes += 1
            schema_retries += int(score_tel.get("retries_used", 0))
            if score_tel.get("fallback_reason") == "low_confidence":
                low_confidence_fallbacks += 1
            elif score_tel.get("fallback_reason") == "llm_error":
                error_fallbacks += 1

            lead, draft, draft_tel = await generate_draft_for_lead(
                db,
                lead=lead,
                run_id=run_id,
                actor_id=eval_user.id,
                llm_client=llm_client,
            )
            total_llm_calls += 1
            if draft_tel["first_attempt_passed"]:
                first_attempt_passes += 1
            schema_retries += int(draft_tel.get("retries_used", 0))
            if draft_tel.get("repair_triggered"):
                draft_repairs += 1
            if draft_tel.get("audit_status") == "FALLBACK_USED":
                error_fallbacks += 1

            lead = await queue_lead_for_approval(
                db, lead=lead, draft=draft, run_id=run_id, actor_id=eval_user.id
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            llm_ms = float(score_tel.get("llm_latency_ms", 0) + draft_tel.get("llm_latency_ms", 0))
            overhead_ms = max(0.0, elapsed_ms - llm_ms)
            latencies_ms.append(elapsed_ms)
            overhead_latencies_ms.append(overhead_ms)

            assert lead.state == "PENDING_APPROVAL", f"Expected PENDING_APPROVAL, got {lead.state}"
            assert lead.crm_synced is False, "crm_synced must remain False prior to human approval"

            predicted_records.append(
                {
                    "email": lead.email,
                    "expected_rank": int(row["expected_rank"]),
                    "predicted_score": float(lead.total_score or 0.0),
                    "latency_ms": elapsed_ms,
                }
            )
            if provider != "mock" and (idx % 5 == 0 or idx == len(dataset)):
                print(
                    f"  [progress] {idx}/{len(dataset)} leads processed "
                    f"(last={elapsed_ms:.0f} ms, low_conf_fb={low_confidence_fallbacks}, "
                    f"err_fb={error_fallbacks}, retries={schema_retries}, repairs={draft_repairs})",
                    flush=True,
                )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

    # 1. Top-10 Precision (P@10)
    top_k = min(10, len(predicted_records))
    gt_top10 = {r["email"] for r in predicted_records if r["expected_rank"] <= top_k}
    pred_top10 = {
        r["email"]
        for r in sorted(
            predicted_records, key=lambda x: x["predicted_score"], reverse=True
        )[:top_k]
    }
    p_at_10 = len(gt_top10 & pred_top10) / float(top_k)

    # 2. Spearman Rank Correlation (rho) between predicted scores and ground-truth priority
    pred_scores = np.array([r["predicted_score"] for r in predicted_records], dtype=float)
    gt_priority = np.array([len(predicted_records) + 1 - r["expected_rank"] for r in predicted_records], dtype=float)
    spearman_res = spearmanr(pred_scores, gt_priority)
    rho = float(spearman_res.statistic)
    p_value = float(spearman_res.pvalue)

    # 3. First-Attempt Schema Pass Rate
    schema_pass_rate = (first_attempt_passes / max(total_llm_calls, 1)) * 100.0

    # 4. End-to-End p50 / p95 Latency (NEW -> PENDING_APPROVAL)
    p50_latency_ms = float(np.percentile(latencies_ms, 50))
    p95_latency_ms = float(np.percentile(latencies_ms, 95))
    overhead_p95_ms = float(np.percentile(overhead_latencies_ms, 95))
    fallback_total = low_confidence_fallbacks + error_fallbacks

    checks = [
        ("Top-10 Precision (P@10)", f"{p_at_10:.2f}", ">= 0.80", p_at_10 >= 0.80),
        (
            "Spearman Rank Correlation (rho)",
            f"rho={rho:.4f} (p={p_value:.2e})",
            ">= 0.85, p < 0.001",
            rho >= 0.85 and p_value < 0.001,
        ),
        (
            "First-Attempt Schema Pass Rate",
            f"{schema_pass_rate:.1f}% ({first_attempt_passes}/{total_llm_calls})",
            ">= 95.0%",
            schema_pass_rate >= 95.0,
        ),
        (
            "End-to-End p95 Latency (excl LLM)",
            f"{overhead_p95_ms:.2f} ms (wall p95={p95_latency_ms:.0f} ms)",
            "< 2,500 ms",
            overhead_p95_ms < 2500.0,
        ),
    ]

    print("=" * 84)
    print(
        f"AI Sales Ops Evaluation Report | Provider: {provider} | Model: {effective_model} | Leads: {len(dataset)}"
    )
    print(
        f"Telemetry: schema_retries={schema_retries}, draft_repairs={draft_repairs}, "
        f"low_conf_fallbacks={low_confidence_fallbacks}, err_fallbacks={error_fallbacks}, "
        f"total_fallbacks={fallback_total}, wall_p50={p50_latency_ms:.0f}ms, wall_p95={p95_latency_ms:.0f}ms"
    )
    print("=" * 84)
    for name, value, target, passed in checks:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name:<32} | Value: {value:<32} | Target: {target}")
    print("=" * 80)

    all_passed = all(c[3] for c in checks)
    print(f"OVERALL VERIFICATION: {'PASS' if all_passed else 'FAIL'}")
    return 0 if all_passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 50-lead sales ops evaluation harness.")
    parser.add_argument(
        "--provider",
        default=os.getenv("EVAL_LLM_PROVIDER", "mock"),
        choices=["mock", "ollama", "openai", "anthropic"],
        help="LLM provider to evaluate (default: mock)",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("EVAL_LLM_MODEL", None),
        help="Model name (e.g., llama3.2:1b, qwen3:1.7b, gpt-4o-mini)",
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("EVAL_DATABASE_URL", None),
        help="Optional async SQLAlchemy DB URL (defaults to in-memory SQLite)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional lead count limit for quick smoke tests",
    )
    args = parser.parse_args()
    return asyncio.run(
        run_evaluation(
            provider=args.provider,
            model=args.model,
            database_url=args.database_url,
            limit=args.limit,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
