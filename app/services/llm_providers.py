"""Provider-independent external LLM client, cost tracker, and retry layer for study-note synthesis."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import re
import time
from typing import Any, Callable
import urllib.error
import urllib.request


VALID_LLM_PROVIDERS = ("none", "gemini", "claude", "openai")

DEFAULT_LLM_MODELS: dict[str, str] = {
    "none": "",
    "gemini": "gemini-2.5-flash",
    "claude": "claude-sonnet-4-20250514",
    "openai": "gpt-4o-mini",
}

PROVIDER_METADATA: dict[str, dict[str, Any]] = {
    "gemini": {
        "key": "gemini",
        "label": "Google Gemini API",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        "env_vars": ["LEXITRACE_LLM_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "context_window_tokens": 1_000_000,
        "supports_json_mode": True,
        "strengths": "Large 1M context handles full 60-minute MIT lectures in few calls with native JSON schema output.",
    },
    "claude": {
        "key": "claude",
        "label": "Anthropic Claude API",
        "default_model": "claude-sonnet-4-20250514",
        "models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
        "env_vars": ["LEXITRACE_LLM_API_KEY", "ANTHROPIC_API_KEY"],
        "context_window_tokens": 200_000,
        "supports_json_mode": False,
        "strengths": "Strong instructional structuring, mathematical precision, and careful adherence to grounding instructions.",
    },
    "openai": {
        "key": "openai",
        "label": "OpenAI API",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o"],
        "env_vars": ["LEXITRACE_LLM_API_KEY", "OPENAI_API_KEY"],
        "context_window_tokens": 128_000,
        "supports_json_mode": True,
        "strengths": "Deterministic JSON object mode, low latency, and reliable technical notation formatting.",
    },
}

PROVIDER_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "claude-sonnet-4-20250514": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}


class LLMProviderError(RuntimeError):
    """Base error raised on external LLM API request failure."""


class LLMAuthError(LLMProviderError):
    """Raised when API key is missing, invalid, or unauthorized."""


class LLMRateLimitError(LLMProviderError):
    """Raised when external provider rejects calls due to quota or rate limit."""


@dataclass
class LLMGenerationConfig:
    provider: str = "none"
    model: str = ""
    api_key: str = ""
    temperature: float = 0.15
    max_output_tokens: int = 4096
    timeout_sec: float = 60.0
    max_retries: int = 2
    include_optional_supplements: bool = False

    def normalized(self) -> "LLMGenerationConfig":
        prov = str(self.provider or "none").strip().lower()
        if prov not in VALID_LLM_PROVIDERS:
            raise ValueError(f"Unsupported LLM provider: {prov!r}")
        model = str(self.model or DEFAULT_LLM_MODELS.get(prov, "")).strip()
        key = str(self.api_key or "").strip()
        if not key and prov != "none":
            key = resolve_provider_api_key(prov)
        return LLMGenerationConfig(
            provider=prov,
            model=model,
            api_key=key,
            temperature=max(0.0, min(1.0, float(self.temperature))),
            max_output_tokens=max(256, min(16384, int(self.max_output_tokens))),
            timeout_sec=max(5.0, min(300.0, float(self.timeout_sec))),
            max_retries=max(0, min(5, int(self.max_retries))),
            include_optional_supplements=bool(self.include_optional_supplements),
        )


@dataclass
class LLMCallResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    retries_used: int = 0


@dataclass
class LLMUsageTracker:
    provider: str = "none"
    model: str = ""
    calls_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    retries_used: int = 0
    errors: list[str] = field(default_factory=list)

    def record(self, res: LLMCallResult) -> None:
        self.provider = res.provider or self.provider
        self.model = res.model or self.model
        self.calls_count += 1
        self.prompt_tokens += int(res.prompt_tokens or 0)
        self.completion_tokens += int(res.completion_tokens or 0)
        self.total_tokens += int(res.total_tokens or (res.prompt_tokens + res.completion_tokens))
        self.estimated_cost_usd = round(self.estimated_cost_usd + float(res.estimated_cost_usd or 0.0), 6)
        self.retries_used += int(res.retries_used or 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "calls_count": self.calls_count,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
            "retries_used": self.retries_used,
            "pricing_basis": "Estimated from configured per-1M token reference rates; actual billing varies by account tier.",
            "errors": list(self.errors),
        }


def resolve_provider_api_key(provider: str, explicit_key: str = "") -> str:
    """Resolve server-side API key strictly from runtime memory or process environment."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    prov = (provider or "").strip().lower()
    if prov not in PROVIDER_METADATA:
        return ""
    for env_name in PROVIDER_METADATA[prov]["env_vars"]:
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return ""


def detect_default_llm_provider() -> str:
    """Pick configured external provider only if explicitly configured or an API key exists."""
    explicit = os.environ.get("LEXITRACE_LLM_PROVIDER", "").strip().lower()
    if explicit in VALID_LLM_PROVIDERS:
        return explicit
    for prov in ("gemini", "claude", "openai"):
        if resolve_provider_api_key(prov):
            return prov
    return "none"


def estimate_call_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    rates = PROVIDER_PRICING_USD_PER_1M.get(model)
    if not rates:
        for known, pair in PROVIDER_PRICING_USD_PER_1M.items():
            if known in model or model in known:
                rates = pair
                break
    if not rates:
        return 0.0
    in_rate, out_rate = rates
    return round((prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0, 6)


def parse_llm_json(raw_text: str) -> dict[str, Any]:
    """Extract and parse a JSON object cleanly from LLM output text."""
    txt = str(raw_text or "").strip()
    if not txt:
        raise ValueError("LLM returned empty response.")
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, re.I)
    if fence:
        txt = fence.group(1).strip()
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    first = txt.find("{")
    last = txt.rfind("}")
    if first != -1 and last > first:
        parsed = json.loads(txt[first : last + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


def _extract_error_detail(raw_body: str) -> str:
    txt = str(raw_body or "").strip()
    if not txt:
        return ""
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            err = obj.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:280]
            if isinstance(err, str):
                return err[:280]
            if obj.get("message"):
                return str(obj["message"])[:280]
    except Exception:
        pass
    return txt[:280]


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    *,
    timeout_sec: float,
    max_retries: int,
    urlopen_fn: Callable[..., Any] | None = None,
) -> tuple[dict[str, Any], int]:
    opener = urlopen_fn or urllib.request.urlopen
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **headers}
    retries_used = 0
    last_err: Exception | None = None

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        try:
            with opener(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw), retries_used
        except urllib.error.HTTPError as exc:
            err_raw = ""
            try:
                err_raw = exc.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            err_detail = _extract_error_detail(err_raw)
            if exc.code in (401, 403):
                detail_suffix = f": {err_detail}" if err_detail else ""
                raise LLMAuthError(f"Provider authentication rejected ({exc.code}){detail_suffix}") from exc
            if exc.code == 400:
                if "api_key_invalid" in err_raw.lower() or "api key not valid" in err_raw.lower():
                    raise LLMAuthError(f"Provider rejected API key (400): {err_detail}") from exc
                raise LLMProviderError(f"Provider rejected request (400): {err_detail}") from exc
            if exc.code in (429, 500, 502, 503, 504):
                last_err = (
                    LLMRateLimitError(f"Provider rate limit exceeded (429): {err_detail}")
                    if exc.code == 429
                    else LLMProviderError(f"Provider transient HTTP {exc.code}: {err_detail}")
                )
                if attempt < max_retries:
                    retries_used += 1
                    time.sleep(min(4.0, 0.4 * (2**attempt)))
                    continue
                raise last_err from exc
            raise LLMProviderError(f"Provider HTTP error {exc.code}: {err_detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = LLMProviderError(f"Provider network/timeout error: {exc}")
            if attempt < max_retries:
                retries_used += 1
                time.sleep(min(4.0, 0.4 * (2**attempt)))
                continue
            raise last_err from exc

    raise LLMProviderError(str(last_err or "Unknown LLM request failure"))


class StudyNoteLLMProvider:
    """Abstract provider-independent interface for academic study-note generation."""

    provider_id: str = "base"

    def __init__(self, config: LLMGenerationConfig, urlopen_fn: Callable[..., Any] | None = None) -> None:
        self.config = config.normalized()
        self.urlopen_fn = urlopen_fn
        if self.config.provider != "none" and not self.config.api_key:
            raise LLMAuthError(
                f"API key missing for provider '{self.config.provider}'. Configure key securely in environment or Settings."
            )

    def complete_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], LLMCallResult]:
        res = self.generate(system_prompt, user_prompt, json_mode=True)
        parsed = parse_llm_json(res.text)
        return parsed, res

    def generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool = True) -> LLMCallResult:
        raise NotImplementedError


class GeminiLLMProvider(StudyNoteLLMProvider):
    provider_id = "gemini"

    def generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool = True) -> LLMCallResult:
        model = self.config.model or DEFAULT_LLM_MODELS["gemini"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen_cfg: dict[str, Any] = {
            "temperature": self.config.temperature,
            "maxOutputTokens": self.config.max_output_tokens,
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        data, retries = _http_post_json(
            url,
            payload,
            {"x-goog-api-key": self.config.api_key},
            timeout_sec=self.config.timeout_sec,
            max_retries=self.config.max_retries,
            urlopen_fn=self.urlopen_fn,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMProviderError("Gemini returned no candidates.")
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(str(p.get("text") or "") for p in parts).strip()
        usage = data.get("usageMetadata") or {}
        ptok = int(usage.get("promptTokenCount") or 0)
        ctok = int(usage.get("candidatesTokenCount") or 0)
        ttok = int(usage.get("totalTokenCount") or (ptok + ctok))
        return LLMCallResult(
            text=text,
            provider="gemini",
            model=model,
            prompt_tokens=ptok,
            completion_tokens=ctok,
            total_tokens=ttok,
            estimated_cost_usd=estimate_call_cost_usd(model, ptok, ctok),
            retries_used=retries,
        )


class ClaudeLLMProvider(StudyNoteLLMProvider):
    provider_id = "claude"

    def generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool = True) -> LLMCallResult:
        model = self.config.model or DEFAULT_LLM_MODELS["claude"]
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "max_tokens": self.config.max_output_tokens,
            "temperature": self.config.temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data, retries = _http_post_json(
            url,
            payload,
            {
                "x-api-key": self.config.api_key,
                "anthropic-version": "2023-06-01",
            },
            timeout_sec=self.config.timeout_sec,
            max_retries=self.config.max_retries,
            urlopen_fn=self.urlopen_fn,
        )
        blocks = data.get("content") or []
        text = "".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict)).strip()
        if not text:
            raise LLMProviderError("Claude returned empty content.")
        usage = data.get("usage") or {}
        ptok = int(usage.get("input_tokens") or 0)
        ctok = int(usage.get("output_tokens") or 0)
        return LLMCallResult(
            text=text,
            provider="claude",
            model=model,
            prompt_tokens=ptok,
            completion_tokens=ctok,
            total_tokens=ptok + ctok,
            estimated_cost_usd=estimate_call_cost_usd(model, ptok, ctok),
            retries_used=retries,
        )


class OpenAILLMProvider(StudyNoteLLMProvider):
    provider_id = "openai"

    def generate(self, system_prompt: str, user_prompt: str, *, json_mode: bool = True) -> LLMCallResult:
        model = self.config.model or DEFAULT_LLM_MODELS["openai"]
        url = "https://api.openai.com/v1/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        data, retries = _http_post_json(
            url,
            payload,
            {"Authorization": f"Bearer {self.config.api_key}"},
            timeout_sec=self.config.timeout_sec,
            max_retries=self.config.max_retries,
            urlopen_fn=self.urlopen_fn,
        )
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError("OpenAI returned no choices.")
        text = str(((choices[0].get("message") or {}).get("content")) or "").strip()
        usage = data.get("usage") or {}
        ptok = int(usage.get("prompt_tokens") or 0)
        ctok = int(usage.get("completion_tokens") or 0)
        ttok = int(usage.get("total_tokens") or (ptok + ctok))
        return LLMCallResult(
            text=text,
            provider="openai",
            model=model,
            prompt_tokens=ptok,
            completion_tokens=ctok,
            total_tokens=ttok,
            estimated_cost_usd=estimate_call_cost_usd(model, ptok, ctok),
            retries_used=retries,
        )


def build_llm_provider(
    config: LLMGenerationConfig | None = None,
    *,
    urlopen_fn: Callable[..., Any] | None = None,
) -> StudyNoteLLMProvider | None:
    """Instantiate the configured external LLM provider, or None when operating offline/local-only."""
    cfg = (config or LLMGenerationConfig(provider=detect_default_llm_provider())).normalized()
    if cfg.provider == "none":
        return None
    if cfg.provider == "gemini":
        return GeminiLLMProvider(cfg, urlopen_fn=urlopen_fn)
    if cfg.provider == "claude":
        return ClaudeLLMProvider(cfg, urlopen_fn=urlopen_fn)
    if cfg.provider == "openai":
        return OpenAILLMProvider(cfg, urlopen_fn=urlopen_fn)
    raise ValueError(f"Unsupported LLM provider: {cfg.provider!r}")


def test_llm_connection(
    config: LLMGenerationConfig,
    *,
    urlopen_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Perform a minimal non-logging connectivity verification call against the configured LLM provider."""
    norm = config.normalized()
    if norm.provider == "none":
        raise ValueError("No external LLM provider selected.")
    ping_cfg = LLMGenerationConfig(
        provider=norm.provider,
        model=norm.model,
        api_key=norm.api_key,
        temperature=0.0,
        max_output_tokens=256,
        timeout_sec=min(30.0, norm.timeout_sec),
        max_retries=0,
    )
    provider = build_llm_provider(ping_cfg, urlopen_fn=urlopen_fn)
    if provider is None:
        raise ValueError("No external LLM provider selected.")
    t0 = time.monotonic()
    res = provider.generate(
        "Reply briefly with OK.",
        "Confirm connectivity by replying with OK.",
        json_mode=False,
    )
    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
    return {
        "connected": True,
        "provider": res.provider,
        "model": res.model,
        "latency_ms": latency_ms,
        "reply_preview": res.text[:80],
        "usage": {
            "prompt_tokens": res.prompt_tokens,
            "completion_tokens": res.completion_tokens,
            "total_tokens": res.total_tokens,
        },
    }
