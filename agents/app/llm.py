"""Azure OpenAI wrapper: low temperature, per-request token cap, daily token budget per agent, llm.call spans
(no prompt text in telemetry), token/cost/error metrics, backoff on 429."""
import json
import time
from datetime import date
from functools import lru_cache

from common.config import env, env_int
from common.errors import AppError
from common.logging import event
from common.metrics import L, llm_cost, llm_errors, llm_latency, llm_requests, llm_tokens
from common.telemetry import tracer

ENDPOINT = (env("AOAI_ENDPOINT", env("AZURE_OPENAI_ENDPOINT", "")) or "").split("/openai")[0]
KEY = env("AOAI_API_KEY", env("AZURE_OPENAI_API_KEY"))
API_VERSION = env("AOAI_API_VERSION", "2024-10-21")
CHAT = env("CHAT_DEPLOYMENT", "gpt-4.1-mini")
EMBED = env("EMBED_DEPLOYMENT", "text-embedding-3-small")
MAX_TOKENS = env_int("MAX_TOKENS_PER_REQUEST", 600)
DAILY_BUDGET = env_int("DAILY_TOKEN_BUDGET", 200000)
PRICE_IN, PRICE_OUT = float(env("PRICE_INPUT_PER_1M", "0.40")), float(env("PRICE_OUTPUT_PER_1M", "1.60"))
_usage: dict = {}


def configured() -> bool:
    return bool(ENDPOINT and KEY)


@lru_cache
def client():
    from openai import AzureOpenAI
    return AzureOpenAI(azure_endpoint=ENDPOINT, api_key=KEY, api_version=API_VERSION, timeout=30, max_retries=0)


def _budget(agent, n=0):
    k = (agent, date.today())
    _usage[k] = _usage.get(k, 0) + n
    return _usage[k]


def chat_json(agent: str, system: str, user: str, schema_hint: str = "", max_tokens: int | None = None) -> dict:
    """Structured output: the model must return a JSON object."""
    if not configured():
        raise AppError("CONFIG_ERROR", "Azure OpenAI is not configured", 503)
    if _budget(agent) > DAILY_BUDGET:
        llm_errors.labels(**L(code="budget")).inc()
        raise AppError("LLM_RATE_LIMIT", "daily token budget for this agent is exhausted", 429)
    msgs = [{"role": "system", "content": system + "\nRespond ONLY with a JSON object. " + schema_hint},
            {"role": "user", "content": user}]
    for attempt in range(3):
        t0 = time.perf_counter()
        with tracer.start_as_current_span("llm.call", attributes={"deployment": CHAT, "agent": agent}) as span:
            try:
                r = client().chat.completions.create(model=CHAT, messages=msgs, temperature=0.1,
                                                     max_tokens=max_tokens or MAX_TOKENS,
                                                     response_format={"type": "json_object"})
                u = r.usage
                span.set_attribute("tokens_in", u.prompt_tokens)
                span.set_attribute("tokens_out", u.completion_tokens)
                llm_requests.labels(**L(agent=agent)).inc()
                llm_tokens.labels(**L(deployment=CHAT, kind="prompt", agent=agent)).inc(u.prompt_tokens)
                llm_tokens.labels(**L(deployment=CHAT, kind="completion", agent=agent)).inc(u.completion_tokens)
                llm_cost.labels(**L(agent=agent)).inc(u.prompt_tokens / 1e6 * PRICE_IN + u.completion_tokens / 1e6 * PRICE_OUT)
                llm_latency.labels(**L(deployment=CHAT)).observe(time.perf_counter() - t0)
                _budget(agent, u.total_tokens)
                return json.loads(r.choices[0].message.content or "{}")
            except Exception as e:
                code = getattr(e, "status_code", None)
                name = type(e).__name__
                if code == 429 or "RateLimit" in name:
                    llm_errors.labels(**L(code="429")).inc()
                    time.sleep(2 ** attempt)
                    continue
                if "Timeout" in name:
                    llm_errors.labels(**L(code="timeout")).inc()
                    continue
                if "content_filter" in str(e):
                    llm_errors.labels(**L(code="filter")).inc()
                    raise AppError("GUARDRAIL_BLOCKED", "content filter blocked the request", 400)
                llm_errors.labels(**L(code="error")).inc()
                event("llm.error", level=40, error_code="LLM_ERROR", agent=agent, exception=name)
                raise AppError("LLM_ERROR", f"model call failed ({name})", 502)
    raise AppError("LLM_RATE_LIMIT", "model is throttled, try again shortly", 429)


def embed(texts: list[str]) -> list[list[float]]:
    t0 = time.perf_counter()
    r = client().embeddings.create(model=EMBED, input=texts)
    llm_tokens.labels(**L(deployment=EMBED, kind="embedding", agent="rag")).inc(r.usage.total_tokens)
    llm_latency.labels(**L(deployment=EMBED)).observe(time.perf_counter() - t0)
    return [d.embedding for d in r.data]
