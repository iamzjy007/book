"""Offline request builders. Only kb.transport.send_stage may dispatch a live job."""
import argparse
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import urllib.request

from kb import ROOT
from kb.config import THINKING, load_models


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """An authenticated request must not be replayed at a redirect target."""

    def redirect_request(self, *args, **kwargs):
        return None


WEB_LITERAL = re.compile(
    r"""(?:https?://|www\.)[^\s<>"'，。！？；：“”【】（）　]+"""
    r"|(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I | re.ASCII)
_LITERAL = re.compile(WEB_LITERAL.pattern + r"|(?<!\d)\d{1,3}:\d{1,3}(?:[-–]\d{1,3})?(?!\d)",
                      WEB_LITERAL.flags)
_MARKER = re.compile(r"__KB_LIT_[0-9]+__")
# Require explicit international prefix, area code or grouped NANP digits.
_PHONE = re.compile(
    r"(?<![\d:])(?:\+\d{1,3}[ .-]?(?:\(\d{2,4}\)|\d{2,4})[ .-]?\d{3,4}[ .-]?\d{4}"
    r"|\(\d{2,4}\)[ -]?\d{3,4}[ -]?\d{4}|0\d{2,3}-\d{7,8}|\d{3}-\d{3}-\d{4})(?![\d:])",
    re.ASCII)
_PRIVATE_LITERAL = re.compile(_LITERAL.pattern + "|" + _PHONE.pattern, _LITERAL.flags)


def literal_value(raw: str) -> str:
    """Exclude sentence punctuation, retaining balanced URL path parentheses."""
    value = raw.rstrip(".,;:!?")
    excess = min(value.count(")") - value.count("("), len(value) - len(value.rstrip(")")))
    return value[:-excess] if excess > 0 else value


def mask_literals(text: str, mask_phone_numbers: bool = False) -> tuple[str, dict[str, str]]:
    """Mask each occurrence separately, keeping surrounding punctuation editable."""
    if "__KB_LIT_" in text or "__KB_SYS_" in text:
        raise ValueError("input contains a reserved placeholder")
    table = {}

    def hide(match):
        raw = match.group()
        value = literal_value(raw)
        key = f"__KB_LIT_{len(table)}__"
        table[key] = value
        return key + raw[len(value):]

    if type(mask_phone_numbers) is not bool:
        raise ValueError("mask_phone_numbers must be boolean")
    return (_PRIVATE_LITERAL if mask_phone_numbers else _LITERAL).sub(hide, text), table


def restore_literals(text: str, table: Mapping[str, str]) -> str:
    if Counter(_MARKER.findall(text)) != Counter(table.keys()) or "__KB_LIT_" in _MARKER.sub("", text):
        raise ValueError("missing, repeated or unfamiliar literal placeholder")
    return _MARKER.sub(lambda m: table[m.group()], text)


@dataclass(frozen=True)
class ProviderRequest:
    prompt: str = field(repr=False)
    provider: str = "mock"
    model: str = "mock"
    protocol: str = "mock"
    system: str = field(default="", repr=False)
    thinking: str = "off"
    max_output_tokens: int = 4096
    prompt_cache: bool = False
    cache_key: str | None = None
    response_format: str | None = None
    mask_phone_numbers: bool = False

    @classmethod
    def from_config(cls, models: dict, key: str, prompt: str, system: str = "", *,
                    cache_key: str | None = None) -> "ProviderRequest":
        model = models["models"][key]
        name = model["provider"]
        provider = models["providers"][name]
        return cls(prompt=prompt, provider=name, protocol=provider["protocol"], model=model["model_id"],
                   system=system, thinking=model["thinking"], max_output_tokens=model["max_output_tokens"],
                   prompt_cache=provider.get("supports_prompt_cache", False), cache_key=cache_key,
                   response_format=model.get("response_format"),
                   mask_phone_numbers=provider.get("mask_phone_numbers", False))


@dataclass(frozen=True)
class ProviderResponse:
    model: str
    text: str = field(repr=False)
    payload: dict = field(repr=False)
    dry_run: bool = False
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0


def _openai_compatible(req, system, prompt):
    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    data = {"model": req.model, "messages": messages, "stream": False}
    data["max_completion_tokens" if req.provider == "openai" else "max_tokens"] = req.max_output_tokens
    if req.provider == "openai":
        data["reasoning_effort"] = "none" if req.thinking == "off" else req.thinking
        if req.prompt_cache and req.cache_key:
            data["prompt_cache_key"] = req.cache_key
    elif req.provider == "deepseek":
        data["thinking"] = {"type": "disabled" if req.thinking == "off" else "enabled"}
        if req.thinking != "off":
            data["reasoning_effort"] = req.thinking
    elif req.provider == "bailian":
        data["enable_thinking"] = req.thinking != "off"
    elif req.thinking != "off":
        data["reasoning_effort"] = req.thinking
    if req.response_format:
        data["response_format"] = {"type": req.response_format}
    return data


def _anthropic(req, system, prompt):
    data = {"model": req.model, "max_tokens": req.max_output_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if system:
        prefix = {"type": "text", "text": system}
        if req.prompt_cache:
            prefix["cache_control"] = {"type": "ephemeral"}
        data["system"] = [prefix]
    if req.thinking == "off":
        data["thinking"] = {"type": "disabled"}
    else:
        data["thinking"] = {"type": "adaptive"}
        data["output_config"] = {"effort": "max" if req.thinking == "xhigh" else req.thinking}
    return data


def _gemini(req, system, prompt):
    # Model selection belongs to the endpoint. An explicit cache already owns the system prefix.
    thinking = ({"thinkingBudget": 0} if req.thinking == "off" else
                {"thinkingLevel": "HIGH" if req.thinking == "xhigh" else req.thinking.upper()})
    generation = {"maxOutputTokens": req.max_output_tokens, "thinkingConfig": thinking}
    if req.response_format == "json_object":
        generation["responseMimeType"] = "application/json"
    data = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": generation}
    if req.prompt_cache and req.cache_key:
        if system:
            raise ValueError("supply the cached prefix or system instructions, not both")
        data["cachedContent"] = req.cache_key
    elif system:
        data["systemInstruction"] = {"parts": [{"text": system}]}
    return data


def _payload(req, system, prompt):
    if req.thinking not in THINKING or type(req.max_output_tokens) is not int or req.max_output_tokens <= 0:
        raise ValueError("invalid thinking level or output limit")
    if req.protocol == "mock":
        return {"model": req.model, "system": system, "prompt": prompt}
    builders = {"openai_compatible": _openai_compatible, "anthropic": _anthropic, "gemini": _gemini}
    if req.protocol not in builders:
        raise ValueError("unsupported provider protocol")
    return builders[req.protocol](req, system, prompt)


def stage_payload(models: dict, key: str, stage: dict) -> tuple[ProviderRequest, dict]:
    """Project the pipeline's pre-masked prompt without renumbering segment IDs."""
    prefix, _, prompt = stage["prompt"].rpartition("\n\n")
    if not prompt.strip() or WEB_LITERAL.search(stage["prompt"]):
        raise ValueError("请求为空或仍含未脱敏的网址、邮箱")
    provider = models["providers"][models["models"][key]["provider"]]
    # The hash identifies an OpenAI cache prefix, never a Gemini cachedContents resource.
    cache = stage.get("cache_key") if provider["protocol"] == "openai_compatible" else None
    req = ProviderRequest.from_config(models, key, prompt, prefix, cache_key=cache)
    if req.mask_phone_numbers and _PHONE.search(stage["prompt"]):
        raise ValueError("请求仍含未脱敏的电话号码")
    return req, _payload(req, prefix, prompt)


def _prepare(req: ProviderRequest):
    prompt, table = mask_literals(req.prompt, req.mask_phone_numbers)
    # System instructions are not echoed in the translation. Give their markers
    # a distinct namespace so they cannot silently replace a user literal.
    system = mask_literals(req.system, req.mask_phone_numbers)[0].replace("__KB_LIT_", "__KB_SYS_")
    return _payload(req, system, prompt), table


def build_payload(request: ProviderRequest) -> dict:
    """Return masked JSON data without any HTTP credentials."""
    return _prepare(request)[0]


def call_model(request: ProviderRequest, *, dry_run: bool = False, api_key: str | None = None,
               mock: Callable[[dict], str] | None = None) -> ProviderResponse:
    """Preview a request or execute a local mock. External dispatch is disabled."""
    payload, table = _prepare(request)
    if dry_run:
        return ProviderResponse(request.model, "", payload, dry_run=True)
    if request.protocol != "mock":
        if not api_key or not api_key.strip():
            raise ValueError("missing API key")
        raise NotImplementedError("live requests disabled in this offline adapter")
    reply = payload["prompt"] if mock is None else mock(payload)
    if "__KB_SYS_" in reply:
        raise ValueError("leaked system placeholder")
    return ProviderResponse(request.model, restore_literals(reply, table), payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", help="text to preview")
    parser.add_argument("--models", type=Path, default=ROOT / "config" / "models.example.toml")
    parser.add_argument("--model", help="configured model key (default: mock)")
    parser.add_argument("--dry-run", action="store_true", help="print the masked request only")
    args = parser.parse_args()
    if args.model and not args.dry_run:
        parser.error("configured models require --dry-run")
    request = (ProviderRequest.from_config(load_models(args.models), args.model, args.prompt)
               if args.model else ProviderRequest(args.prompt))
    result = call_model(request, dry_run=args.dry_run)
    print(json.dumps(result.payload, ensure_ascii=False) if args.dry_run else result.text)


if __name__ == "__main__":
    main()
