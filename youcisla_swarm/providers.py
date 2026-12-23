"""Model names, credentials and prices for any provider.

Most users do not run Claude models directly. This module holds the few rules
that let one runtime serve them all: LiteLLM `provider/model` names, the
endpoint Claude Code was pointed at, local servers and OpenAI-compatible hosts.
"""

from __future__ import annotations

import importlib.metadata
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .model_catalog import ALIASES, DEFAULT_MODEL

# Every value `init` ever wrote by itself. None of them is a user's choice.
BUILT_IN_DEFAULTS = frozenset({DEFAULT_MODEL, "claude-3-7-sonnet-20250219"})
LOCAL_PROVIDERS = ("ollama/", "ollama_chat/", "lm_studio/", "llamafile/")
# USD per token, (input, output), given by the user for a model.
PRICES: dict[str, tuple[float, float]] = {}

_CONTEXT_TAG = re.compile(r"\[\d+[km]\]$", re.IGNORECASE)
_SESSION_WORDS = frozenset({"default", "best", "opusplan", "inherit"})


def custom_endpoint(env: Mapping[str, str] | None = None) -> str:
    """Host of a non-Anthropic service behind the Anthropic variables, or ''."""
    env = os.environ if env is None else env
    base = env.get("ANTHROPIC_API_BASE") or env.get("ANTHROPIC_BASE_URL") or ""
    parts = urlsplit(base if "//" in base else f"//{base}")
    host = parts.hostname or ""
    if host == "anthropic.com" or host.endswith(".anthropic.com"):
        return ""
    return host


def session_model(configured: str, env: Mapping[str, str] | None = None) -> str:
    """The model to use when the user configured none: the one Claude Code uses.

    A configured model always wins.
    """
    if configured not in BUILT_IN_DEFAULTS:
        return configured
    env = os.environ if env is None else env
    custom = bool(custom_endpoint(env))
    name = _CONTEXT_TAG.sub("", (env.get("ANTHROPIC_MODEL") or "").strip())
    alias = name.lower() if name.lower() in ALIASES and "-" not in name else ""
    if not name and custom:
        alias = "sonnet"
    if alias:
        mapped = (env.get(f"ANTHROPIC_DEFAULT_{alias.upper()}_MODEL") or "").strip()
        name = _CONTEXT_TAG.sub("", mapped) or ALIASES[alias]
    if not name or name.lower() in _SESSION_WORDS:
        return DEFAULT_MODEL
    if name in ALIASES:
        return name
    if env.get("CLAUDE_CODE_USE_BEDROCK") == "1":
        return f"bedrock/{name}"
    if env.get("CLAUDE_CODE_USE_VERTEX") == "1":
        return f"vertex_ai/{name}"
    if custom or name.startswith("claude-"):
        return f"anthropic/{name}"
    return DEFAULT_MODEL


def load_litellm() -> Any:
    """LiteLLM without the banners it prints for an unknown model."""
    import litellm

    litellm.suppress_debug_info = True
    return litellm


def provider_model(name: str) -> str:
    """The name LiteLLM needs, or a ValueError that says how to write it."""
    name = _CONTEXT_TAG.sub("", name.strip())
    if "/" in name:
        return name
    try:
        load_litellm().get_llm_provider(name)
        return name
    except Exception:
        # Claude names stay routable after LiteLLM drops a retired one.
        if name.startswith("claude-") or custom_endpoint():
            return f"anthropic/{name}"
    raise ValueError(
        f"model {name!r} names no provider. Write it as provider/model, "
        f"for example deepseek/{name} or openrouter/{name}."
    )


def missing_credentials(model: str) -> list[str]:
    """Variables the provider of `model` still needs. Empty when it is ready."""
    model = provider_model(model)
    if model.startswith(LOCAL_PROVIDERS):
        return []
    missing = list(load_litellm().validate_environment(model).get("missing_keys") or [])
    if "ANTHROPIC_API_KEY" in missing and os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        missing.remove("ANTHROPIC_API_KEY")
    return missing


def _is_free(model: str) -> bool:
    """Local servers cost nothing. Ollama's hosted models are tagged "cloud"."""
    return model.startswith(LOCAL_PROVIDERS) and not model.endswith("cloud")


def _price_names(model: str) -> list[tuple[str, str | None]]:
    """(name, provider) pairs that may have a list price, best match first."""
    name = provider_model(model)
    names: list[tuple[str, str | None]] = [(name, None)]
    # Another vendor's model behind the Anthropic endpoint has its own price.
    bare = name.removeprefix("anthropic/")
    entry = load_litellm().model_cost.get(bare) if bare != name else None
    if entry:
        names.append((bare, entry.get("litellm_provider")))
    return names


def response_cost(resp: Any, model: str) -> tuple[float, bool]:
    """Cost of one reply in USD, and whether a price was known.

    Gateways and aliases often report a model name that has no list price, so
    the requested name is tried after the served one.
    """
    if model in PRICES:
        usage = getattr(resp, "usage", None)
        price_in, price_out = PRICES[model]
        return (
            float(getattr(usage, "prompt_tokens", 0) or 0) * price_in
            + float(getattr(usage, "completion_tokens", 0) or 0) * price_out,
            True,
        )
    litellm = load_litellm()
    for name, provider in [(None, None), *_price_names(model)]:
        try:
            cost = litellm.completion_cost(
                completion_response=resp, model=name, custom_llm_provider=provider
            )
        except Exception:
            continue
        if cost and cost > 0:
            return float(cost), True
    return 0.0, _is_free(model)


def token_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """List price of a planned run, or None when no price is known."""
    if model in PRICES:
        price_in, price_out = PRICES[model]
        return prompt_tokens * price_in + completion_tokens * price_out
    litellm = load_litellm()
    for name, provider in _price_names(model):
        try:
            cost = sum(
                litellm.cost_per_token(
                    model=name,
                    custom_llm_provider=provider,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
            )
        except Exception:
            continue
        if cost > 0:
            return float(cost)
    return 0.0 if _is_free(model) else None


def dependency_problems() -> list[str]:
    """Why this Python cannot run this version properly. Empty when it can.

    The usual cause is an install that went into another Python, which leaves
    new code running with old packages.
    """
    from packaging.requirements import Requirement

    from . import __version__

    try:
        installed = importlib.metadata.version("agent-foundry-runtime")
        declared = importlib.metadata.requires("agent-foundry-runtime") or []
    except importlib.metadata.PackageNotFoundError:
        return []
    if installed != __version__:
        return [f"the code is {__version__} but the installed packages are for {installed}"]
    problems = []
    for line in declared:
        need = Requirement(line)
        if need.marker is not None and not need.marker.evaluate({"extra": ""}):
            continue
        try:
            found = importlib.metadata.version(need.name)
        except importlib.metadata.PackageNotFoundError:
            problems.append(f"{need.name} is not installed")
            continue
        if not need.specifier.contains(found, prereleases=True):
            problems.append(f"{need.name} {found} does not match {need.specifier}")
    return problems


def install_command() -> str:
    """The install command for the Python that is running now."""
    root = Path(__file__).resolve().parent.parent
    target = f'-e "{root}"' if (root / "pyproject.toml").is_file() else "-U agent-foundry-runtime"
    return f'"{sys.executable}" -m pip install {target}'
