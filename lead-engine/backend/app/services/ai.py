"""Model Router: which AI model does which job, the call to OpenRouter, and the cost of every call.

Every task belongs to a group (classify, write, analysis). A profile picks a model per group; the Models page
can pin another model for a group. A fallback model answers when the first one is down (OpenRouter `models`).
Answers are JSON, checked against a schema; a wrong answer is sent back once to be fixed (self-check).
"""

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.db.models import AiCall
from app.services.keys import get_key
from app.services.rules import Rules

API = "https://openrouter.ai/api/v1"

OPUS = "anthropic/claude-opus-5.5"
SONNET = "anthropic/claude-sonnet-5.5"
HAIKU = "anthropic/claude-haiku-5.5"
DEFAULT_FALLBACK = "google/gemini-3.1-flash-lite"

GROUPS = ("classify", "write", "analysis")
# task -> group. The agent in charge is in brackets.
TASKS = {
    "score": "classify",  # Mithila: score a lead
    "classify_reply": "classify",  # Nusrat: what kind of reply
    "write": "write",  # Sadia: first line, email, WhatsApp text
    "guide": "write",  # Arif: playbook for a lead
    "design": "write",  # Tania: a designed (HTML) email from a plain draft
    "style": "analysis",  # Tania: the email style guide from the knowledge base
    "review": "classify",  # Rumi: score a draft before a person reads it
    "reply": "write",  # Nusrat: draft an answer
    "strategy": "analysis",  # Nadia: where to search next
    "analyze": "analysis",  # Farhan: weekly report
    "chief": "analysis",  # Maya: chief of staff
}
PROFILES: dict[str, dict[str, str]] = {
    "quality": {"classify": OPUS, "write": OPUS, "analysis": OPUS},
    "balanced": {"classify": HAIKU, "write": SONNET, "analysis": OPUS},
    "economy": {"classify": HAIKU, "write": HAIKU, "analysis": SONNET},
}
DEFAULT_PROFILE = "economy"
DEFAULT_DAILY_BUDGET = 1.0  # USD a day for all AI calls of a company; settings: ai_daily_budget_usd

# USD per million tokens (input, output), checked on openrouter.ai on 2026-12-04. Used for estimates when
# the live price list cannot be read; a real call's cost comes from OpenRouter's own usage figure.
PRICES: dict[str, tuple[float, float]] = {
    OPUS: (4.0, 20.0),
    SONNET: (2.0, 10.0),
    HAIKU: (0.10, 0.50),
    DEFAULT_FALLBACK: (0.25, 1.50),
}

DHAKA = ZoneInfo("Asia/Dhaka")


@dataclass(frozen=True)
class Route:
    task: str
    group: str
    profile: str
    model: str
    fallback: str | None
    pinned: bool  # chosen on the Models page rather than by the profile


def route(rules: Rules, task: str) -> Route:
    group = TASKS[task]
    profile = rules.text("ai_profile", DEFAULT_PROFILE)
    if profile not in PROFILES:
        profile = DEFAULT_PROFILE
    pinned = rules.text(f"ai_model_{group}")
    model = pinned or PROFILES[profile][group]
    fallback = rules.text("ai_model_fallback", DEFAULT_FALLBACK)
    return Route(task, group, profile, model, fallback if fallback and fallback != model else None, bool(pinned))


def estimate_cost(model: str, tokens_in: int, tokens_out: int, prices: dict[str, tuple[float, float]] | None = None) -> float:
    p = (prices or {}).get(model) or PRICES.get(model) or PRICES[HAIKU]
    return (tokens_in * p[0] + tokens_out * p[1]) / 1_000_000


def estimate_tokens(text: str) -> int:
    """Rough: ~3.5 characters a token for English, fewer for Bengali; rounded up on purpose."""
    return int(len(text) / 3.2) + 1


def day_start(now: datetime | None = None) -> datetime:
    """Midnight in Dhaka, as UTC: the budget day."""
    local = (now or utcnow()).astimezone(DHAKA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))


async def spent_since(db: AsyncSession, org_id: int, since: datetime) -> float:
    total = await db.scalar(select(func.sum(AiCall.cost_usd)).where(AiCall.org_id == org_id, AiCall.created_at >= since))
    return float(total or 0.0)


class AiError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code  # no_key | budget | http | bad_answer


@dataclass
class AiResult:
    data: dict
    model_used: str
    cost: float
    tokens_in: int
    tokens_out: int
    attempts: int


_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")


def parse_json(text: str) -> dict:
    data = json.loads(_FENCE.sub("", text or ""))
    if not isinstance(data, dict):
        raise ValueError("the answer is not a JSON object")
    return data


async def complete_json(
    db: AsyncSession,
    client: httpx.AsyncClient,
    *,
    org_id: int,
    rules: Rules,
    task: str,
    system: str,
    user: str,
    schema: type[BaseModel] | None = None,
    agent: str | None = None,
    run_id: int | None = None,
    lead_id: int | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1800,
    model: str | None = None,
) -> AiResult:
    """Asks for a JSON object; checks it; asks once more to fix it if it is wrong. Each request is logged.
    `model` (the Model Lab) asks that one model only, with no fallback."""
    key, _cfg = await get_key(db, org_id, "openrouter")
    if not key:
        raise AiError("no_key", "no OpenRouter key is set")
    budget = rules.num("ai_daily_budget_usd", DEFAULT_DAILY_BUDGET)
    spent = await spent_since(db, org_id, day_start())
    if spent >= budget:
        raise AiError("budget", f"today's AI budget is used up (${spent:.3f} of ${budget:.2f})")

    r = route(rules, task)
    if model:
        r = Route(r.task, r.group, r.profile, model, None, True)
    # The system part (rubric, product list) is the same for every lead, so Claude models may cache it.
    sys_part: dict = {"type": "text", "text": system}
    if r.model.startswith("anthropic/"):
        sys_part["cache_control"] = {"type": "ephemeral"}
    messages: list[dict] = [{"role": "system", "content": [sys_part]}, {"role": "user", "content": user}]
    total_cost = 0.0
    tin = tout = 0
    last_error = ""
    for attempt in (1, 2):
        body = {
            "model": r.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "usage": {"include": True},
        }
        if r.fallback:
            body["models"] = [r.model, r.fallback]
        started = time.monotonic()
        call = AiCall(org_id=org_id, agent=agent, task=task, profile=r.profile, model=r.model, run_id=run_id,
                      lead_id=lead_id, attempt=attempt)
        db.add(call)
        try:
            resp = await client.post(
                f"{API}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "X-Title": "LEAD ENGINE"},
                json=body,
                timeout=httpx.Timeout(120.0),
            )
        except httpx.HTTPError as exc:
            call.ok, call.error = False, f"connection failed: {type(exc).__name__}"
            call.latency_ms = int((time.monotonic() - started) * 1000)
            raise AiError("http", call.error) from exc
        call.latency_ms = int((time.monotonic() - started) * 1000)
        payload = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code != 200 or "choices" not in payload:
            err = (payload.get("error") or {}) if isinstance(payload, dict) else {}
            call.ok, call.error = False, f"HTTP {resp.status_code}: {str(err.get('message') or '')[:200]}"
            raise AiError("http", call.error)
        usage = payload.get("usage") or {}
        call.model_used = payload.get("model") or r.model
        call.prompt_tokens = int(usage.get("prompt_tokens") or 0)
        call.completion_tokens = int(usage.get("completion_tokens") or 0)
        cost = usage.get("cost")
        call.cost_usd = float(cost) if cost is not None else estimate_cost(
            call.model_used, call.prompt_tokens, call.completion_tokens)
        total_cost += call.cost_usd
        tin += call.prompt_tokens
        tout += call.completion_tokens
        choice = payload["choices"][0] or {}
        content = (choice.get("message") or {}).get("content") or ""
        if choice.get("finish_reason") == "length" and attempt == 1:
            # cut off at max_tokens: the JSON is empty or half (a "healed" half answer looks fine but is not), so
            # ask again with twice the room instead of showing the model its broken answer
            call.ok, call.error = False, f"cut off at {max_tokens} tokens"
            last_error = call.error
            max_tokens = min(max_tokens * 2, 8000)
            continue
        try:
            data = parse_json(content)
            if schema is not None:
                data = schema.model_validate(data).model_dump()
            call.ok = True
            return AiResult(data, call.model_used, total_cost, tin, tout, attempt)
        except (ValueError, ValidationError) as exc:
            last_error = str(exc).splitlines()[0][:200]
            call.ok, call.error = False, f"bad answer: {last_error}"
            # Self-check: show the model its answer and what was wrong with it, once.
            messages = [
                *messages,
                {"role": "assistant", "content": content[:6000]},
                {"role": "user", "content": f"That answer could not be used ({last_error}). "
                 "Reply again with ONLY the JSON object, exactly the keys asked for."},
            ]
    raise AiError("bad_answer", last_error)


# ---------- the live model list (free, no key) ----------

_catalog: dict = {"at": 0.0, "models": {}}


async def catalog(client: httpx.AsyncClient, max_age: float = 3600) -> dict[str, dict]:
    """OpenRouter's model list: id -> {name, prompt, completion (USD per million tokens), context}. Cached an hour."""
    if _catalog["models"] and time.monotonic() - _catalog["at"] < max_age:
        return _catalog["models"]
    resp = await client.get(f"{API}/models", timeout=httpx.Timeout(20.0))
    resp.raise_for_status()
    out = {}
    for m in resp.json().get("data", []):
        p = m.get("pricing") or {}
        try:
            out[m["id"]] = {
                "name": m.get("name") or m["id"],
                "prompt": float(p.get("prompt") or 0) * 1_000_000,
                "completion": float(p.get("completion") or 0) * 1_000_000,
                "context": m.get("context_length"),
            }
        except (KeyError, TypeError, ValueError):
            continue
    _catalog.update(at=time.monotonic(), models=out)
    return out


def prices_from(models: dict[str, dict]) -> dict[str, tuple[float, float]]:
    return {k: (v["prompt"], v["completion"]) for k, v in models.items()}


def since_days(days: int) -> datetime:
    return utcnow() - timedelta(days=days)


# ---------- tool calling (Maya) ----------

@dataclass
class ChatTurn:
    content: str
    tool_calls: list[dict]  # [{id, name, arguments (dict)}]
    model_used: str
    cost: float


async def chat_tools(
    db: AsyncSession,
    client: httpx.AsyncClient,
    *,
    org_id: int,
    rules: Rules,
    task: str,
    messages: list[dict],
    tools: list[dict],
    agent: str | None = None,
    max_tokens: int = 1200,
) -> ChatTurn:
    """One step of a tool-using conversation (OpenAI-style tools through OpenRouter). Logged and budgeted."""
    key, _cfg = await get_key(db, org_id, "openrouter")
    if not key:
        raise AiError("no_key", "no OpenRouter key is set")
    budget = rules.num("ai_daily_budget_usd", DEFAULT_DAILY_BUDGET)
    spent = await spent_since(db, org_id, day_start())
    if spent >= budget:
        raise AiError("budget", f"today's AI budget is used up (${spent:.3f} of ${budget:.2f})")
    r = route(rules, task)
    body = {"model": r.model, "messages": messages, "tools": tools, "temperature": 0.2, "max_tokens": max_tokens,
            "usage": {"include": True}}
    if r.fallback:
        body["models"] = [r.model, r.fallback]
    started = time.monotonic()
    call = AiCall(org_id=org_id, agent=agent, task=task, profile=r.profile, model=r.model, attempt=1)
    db.add(call)
    try:
        resp = await client.post(f"{API}/chat/completions", headers={"Authorization": f"Bearer {key}",
                                                                    "X-Title": "LEAD ENGINE"},
                                 json=body, timeout=httpx.Timeout(120.0))
    except httpx.HTTPError as exc:
        call.ok, call.error = False, f"connection failed: {type(exc).__name__}"
        raise AiError("http", call.error) from exc
    call.latency_ms = int((time.monotonic() - started) * 1000)
    payload = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code != 200 or "choices" not in payload:
        err = (payload.get("error") or {}) if isinstance(payload, dict) else {}
        call.ok, call.error = False, f"HTTP {resp.status_code}: {str(err.get('message') or '')[:200]}"
        raise AiError("http", call.error)
    usage = payload.get("usage") or {}
    call.model_used = payload.get("model") or r.model
    call.prompt_tokens = int(usage.get("prompt_tokens") or 0)
    call.completion_tokens = int(usage.get("completion_tokens") or 0)
    cost = usage.get("cost")
    call.cost_usd = float(cost) if cost is not None else estimate_cost(call.model_used, call.prompt_tokens,
                                                                       call.completion_tokens)
    msg = ((payload["choices"][0] or {}).get("message") or {})
    calls = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {}
        calls.append({"id": tc.get("id") or fn.get("name"), "name": fn.get("name") or "", "arguments": args})
    call.ok = True
    return ChatTurn(str(msg.get("content") or ""), calls, call.model_used, call.cost_usd)
