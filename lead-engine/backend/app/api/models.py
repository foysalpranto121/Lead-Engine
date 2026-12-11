"""Models page: the profile, a model pinned per group, the fallback, the daily AI budget, and what AI cost."""

from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.deps import err, require
from app.db.models import AiCall, User
from app.db.session import get_db
from app.services import ai
from app.services.audit import audit
from app.services.rules import load_rules, set_rule

router = APIRouter(prefix="/models", tags=["models"])

MODEL_ID = r"^[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._:-]*$"


class ModelsIn(BaseModel):
    profile: Literal["quality", "balanced", "economy"] | None = None
    # "" removes the pin: the profile chooses again
    classify: str | None = Field(default=None, max_length=120)
    write: str | None = Field(default=None, max_length=120)
    analysis: str | None = Field(default=None, max_length=120)
    fallback: str | None = Field(default=None, max_length=120)
    daily_budget_usd: float | None = Field(default=None, ge=0, le=1000)

    @field_validator("classify", "write", "analysis", "fallback")
    @classmethod
    def _model_id(cls, v: str | None) -> str | None:
        import re

        if v is None or v == "":
            return v
        v = v.strip()
        if not re.match(MODEL_ID, v):
            raise ValueError("not a model id like vendor/model-name")
        return v


async def _state(db: AsyncSession, org_id: int) -> dict:
    rules = await load_rules(db, org_id)
    routes = {g: ai.route(rules, next(t for t, gg in ai.TASKS.items() if gg == g)) for g in ai.GROUPS}
    since7 = ai.since_days(7)
    by_model = [
        {"model": m or "?", "calls": n, "cost_usd": round(float(c or 0), 4), "tokens_in": int(ti or 0),
         "tokens_out": int(to or 0)}
        for m, n, c, ti, to in await db.execute(
            select(AiCall.model_used, func.count(), func.sum(AiCall.cost_usd), func.sum(AiCall.prompt_tokens),
                   func.sum(AiCall.completion_tokens))
            .where(AiCall.org_id == org_id, AiCall.created_at >= since7).group_by(AiCall.model_used))
    ]
    by_agent = [
        {"agent": a or "?", "calls": n, "cost_usd": round(float(c or 0), 4)}
        for a, n, c in await db.execute(
            select(AiCall.agent, func.count(), func.sum(AiCall.cost_usd))
            .where(AiCall.org_id == org_id, AiCall.created_at >= since7).group_by(AiCall.agent))
    ]
    failed = await db.scalar(select(func.count()).select_from(AiCall).where(
        AiCall.org_id == org_id, AiCall.created_at >= since7, AiCall.ok.is_(False))) or 0
    scored = await db.scalar(select(func.count(func.distinct(AiCall.lead_id))).where(
        AiCall.org_id == org_id, AiCall.created_at >= since7, AiCall.task == "score", AiCall.ok.is_(True))) or 0
    week = sum(m["cost_usd"] for m in by_model)
    return {
        "profile": routes["classify"].profile,
        "profiles": ai.PROFILES,
        "groups": {g: {"model": r.model, "pinned": r.pinned, "tasks": [t for t, gg in ai.TASKS.items() if gg == g]}
                   for g, r in routes.items()},
        "fallback": routes["classify"].fallback or rules.text("ai_model_fallback", ai.DEFAULT_FALLBACK),
        "prices": {m: {"input": p[0], "output": p[1]} for m, p in ai.PRICES.items()},
        "daily_budget_usd": rules.num("ai_daily_budget_usd", ai.DEFAULT_DAILY_BUDGET),
        "spent_today_usd": round(await ai.spent_since(db, org_id, ai.day_start()), 4),
        "week": {"cost_usd": round(week, 4), "calls": sum(m["calls"] for m in by_model), "failed": failed,
                 "leads_scored": scored, "by_model": by_model, "by_agent": by_agent},
    }


@router.get("")
async def get_models(user: User = Depends(require("models.manage")), db: AsyncSession = Depends(get_db)):
    return await _state(db, user.org_id)


@router.put("")
async def put_models(body: ModelsIn, request: Request, user: User = Depends(require("models.manage")),
                     db: AsyncSession = Depends(get_db)):
    before = await _state(db, user.org_id)
    changes: dict = {}
    if body.profile is not None:
        await set_rule(db, user.org_id, "ai_profile", body.profile, "AI model profile (Models page)")
        changes["profile"] = body.profile
    for group in ai.GROUPS:
        v = getattr(body, group)
        if v is not None:
            await set_rule(db, user.org_id, f"ai_model_{group}", v or None, f"Model pinned for {group} tasks")
            changes[group] = v or "(profile)"
    if body.fallback is not None:
        await set_rule(db, user.org_id, "ai_model_fallback", body.fallback or None, "Fallback AI model")
        changes["fallback"] = body.fallback or "(default)"
    if body.daily_budget_usd is not None:
        await set_rule(db, user.org_id, "ai_daily_budget_usd", f"{body.daily_budget_usd:g}",
                       "AI spend limit per day, USD")
        changes["daily_budget_usd"] = body.daily_budget_usd
    if changes:
        audit(db, action="models.update", user=user, entity="models", entity_id=user.org_id,
              before={"profile": before["profile"], "fallback": before["fallback"],
                      **{g: before["groups"][g]["model"] for g in ai.GROUPS}},
              after=changes, ip=ratelimit.client_ip(request))
        await db.commit()
    return await _state(db, user.org_id)


@router.get("/catalog")
async def model_catalog(user: User = Depends(require("models.manage"))):
    """OpenRouter's current models with prices (public list, cached an hour)."""
    try:
        async with httpx.AsyncClient() as client:
            models = await ai.catalog(client)
    except (httpx.HTTPError, ValueError) as exc:
        raise err(502, "upstream_failed") from exc
    keep = ("anthropic/", "google/", "openai/", "meta-llama/", "mistralai/", "deepseek/", "qwen/", "x-ai/")
    return sorted(
        ({"id": k, **v} for k, v in models.items() if k.startswith(keep) and not k.endswith(":batch")),
        key=lambda m: m["id"],
    )
