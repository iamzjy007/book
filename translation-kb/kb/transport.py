"""Budgeted local/HTTPS transport for explicitly approved v2 stages only.

The endpoint and secret come only from the named environment variables. Use a
versioned API base URL or the complete endpoint. A bare host uses /v1 for chat
and messages, /v1beta for generateContent. Never retry an uncertain request.
"""
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from . import ROOT
from .ledger import Ledger
from .providers import NoRedirect, stage_payload


class TransportError(RuntimeError):
    """Contains neither credential, endpoint, server-supplied message nor raw reply."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def _json(text):
    """Do not let duplicate IDs or duplicate billing keys replace earlier values."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("JSON 含重复键")
        return result

    def invalid(_):
        raise ValueError("JSON 含非有限数值")

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def _endpoint(url, protocol, model):
    if not url or any(c.isspace() or ord(c) < 32 for c in url) or any(c in url for c in "\\?#@"):
        raise ValueError("请配置无凭据、无查询参数的 API 端点")
    try:
        parsed = urlsplit(url)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        raise ValueError("API 端点格式错误") from None
    if not host or port == 0 or parsed.netloc.endswith(":") or "%" in parsed.netloc:
        raise ValueError("API 端点格式错误")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and host in ("127.0.0.1", "localhost")):
        raise ValueError("仅允许 HTTPS 或本机 127.0.0.1 / localhost 回环 HTTP")
    base = url.rstrip("/")
    if not parsed.path.strip("/"):
        base += "/v1beta" if protocol == "gemini" else "/v1"
    if protocol == "gemini":
        name = model.removeprefix("models/")
        if not re.fullmatch("[A-Za-z0-9_-][A-Za-z0-9._-]*", name):
            raise ValueError("Gemini 模型名称无效")
        suffix = "/models/" + name + ":generateContent"
        if base.endswith(":generateContent") and not base.endswith(suffix):
            raise ValueError("Gemini 端点与模型不一致")
    elif protocol == "anthropic":
        suffix = "/messages"
    elif protocol == "openai_compatible":
        suffix = "/chat/completions"
    else:
        raise ValueError("不支持此实盘协议")
    return base if base.endswith(suffix) else base + suffix


def _count(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("无效的计费用量")
    return value


def _usage(protocol, result):
    if protocol == "gemini":
        usage = result["usageMetadata"]
        prompt = _count(usage["promptTokenCount"])
        cached = _count(usage.get("cachedContentTokenCount", 0))
        output = _count(usage["candidatesTokenCount"]) + _count(usage.get("thoughtsTokenCount", 0))
    elif protocol == "anthropic":
        usage = result["usage"]
        cached = _count(usage.get("cache_read_input_tokens", 0))
        created = _count(usage.get("cache_creation_input_tokens", 0))
        prompt = _count(usage["input_tokens"]) + cached + created
        output = _count(usage["output_tokens"])
    else:
        usage = result["usage"]
        details = usage.get("prompt_tokens_details") or {}
        prompt = _count(usage["prompt_tokens"])
        cached = _count(details.get("cached_tokens", usage.get("prompt_cache_hit_tokens", 0)))
        output = _count(usage["completion_tokens"])
    if cached > prompt:
        raise ValueError("缓存用量超过输入用量")
    counts = dict(prompt_tokens=_count(prompt), cached_tokens=cached, completion_tokens=_count(output))
    if protocol == "anthropic":
        counts["cache_creation_input_tokens"] = created
    return counts


def _reply(protocol, result, stage):
    if protocol == "gemini":
        first = result["candidates"][0]
        if first["finishReason"] != "STOP":
            raise ValueError("响应未完成")
        text = "".join(p["text"] for p in first["content"]["parts"] if not p.get("thought") and "text" in p)
    elif protocol == "anthropic":
        if result["stop_reason"] not in ("end_turn", "stop_sequence"):
            raise ValueError("响应未完成")
        text = "".join(p["text"] for p in result["content"] if p["type"] == "text")
    else:
        first = result["choices"][0]
        if first["finish_reason"] != "stop":
            raise ValueError("响应未完成")
        text = first["message"]["content"]
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.I | re.S)
    payload = _json(fenced[1] if fenced else text)
    if stage == "polish_patch" and payload == []:
        return {"patches": []}
    if not isinstance(payload, dict):
        raise ValueError("答复必须为 JSON 对象")
    return payload


def _retry_after(value):
    try:
        if value and value.isdecimal():
            return max(1, min(int(value), 2**31-1))
        expiry = parsedate_to_datetime(value)
        return max(1, math.ceil((expiry - datetime.now(timezone.utc)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 60


def _audit(path, ticket, outcome, body, response):
    # Whitelist only fingerprints, sizes and local outcome. A remote server
    # might echo authorization data inside an otherwise valid reply.
    def summary(data):
        return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    record = dict(ticket_id=ticket, outcome=outcome, request=summary(body),
                  response=summary(response) if response is not None else None)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path, delete=False) as out:
        temp = Path(out.name)
        try:
            json.dump(record, out, ensure_ascii=False)
            out.close()
            os.replace(temp, path / f"transport-{uuid4().hex}.json")
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def endpoint_id(models_cfg, model_key):
    provider = models_cfg["providers"][models_cfg["models"][model_key]["provider"]]
    return hashlib.sha256(os.getenv(provider.get("base_url_env", ""), "").encode("utf-8")).hexdigest()


def send_stage(request: dict, *, models_cfg: dict, model_key: str, routing_cfg: dict,
               ledger_db: Path, job_id: str, allow_live=False, audit_dir=None, timeout=120,
               attempt_id=None, batch_key=None, on_reserved=None, expected_endpoint_id=None) -> dict:
    """Charge confirmed usage before validating the model-generated JSON.

    A timeout, redirect, unknown HTTP failure or unreadable billing envelope
    leaves the full reservation in place for reconciliation.
    """
    if allow_live is not True or request.get("dry_run", False) is not False:
        raise ValueError("未明确允许实盘请求")
    if request.get("stage") not in ("draft", "polish_patch", "high_rewrite"):
        raise ValueError("不支持的模型阶段")
    if routing_cfg.get("routes", {}).get(request.get("profile"), {}).get("optional_logic_audit"):
        raise ValueError("尚未实现 optional_logic_audit，请显式清空路由")
    if not ledger_db or Path(ledger_db).resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("实盘必须指定源码树外的独立账本")
    if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("超时须为有限正数")
    cap = routing_cfg.get("budget", {}).get("default_run_cap_microyuan")
    if type(cap) is not int or cap <= 0:
        raise ValueError("实盘必须提供正整数微元预算")
    target, payload = stage_payload(models_cfg, model_key, request)
    provider = models_cfg["providers"][target.provider]
    rates = models_cfg["models"][model_key]
    protocol = target.protocol
    if provider.get("free_tier_guard", False) is not False:
        raise ValueError("free_tier_guard 未接入可验证的免费额度查询，拒绝实盘")
    base_url = os.getenv(provider.get("base_url_env", ""), "")
    if expected_endpoint_id is not None and hashlib.sha256(base_url.encode("utf-8")).hexdigest() != expected_endpoint_id:
        raise ValueError("模型端点已变更，须重新预览")
    url = _endpoint(base_url, protocol, target.model)
    key = os.getenv(provider.get("api_key_env", ""))
    if not key or not re.fullmatch(r"[!-~]+", key):
        raise ValueError("实盘密钥未配置或含非法字符")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if protocol == "openai_compatible":
        headers["Authorization"] = "Bearer " + key
    elif protocol == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["x-goog-api-key"] = key
    if audit_dir is not None:
        audit_dir = Path(audit_dir).resolve()
        if audit_dir.is_relative_to(ROOT.resolve()):
            raise ValueError("审计目录不得位于源码树内")
        audit_dir.mkdir(parents=True, exist_ok=True)

    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    req = Request(url, data=body, method="POST")
    for name, value in headers.items():
        req.add_unredirected_header(name, value)
    opener = build_opener(ProxyHandler({}), NoRedirect())
    ledger = Ledger(ledger_db, cap)
    # Count serialized bytes conservatively, including framing and system text.
    ticket = ledger.reserve(target.provider, target.model, job_id, request["stage"],
                            len(body), target.max_output_tokens, rates, request_id=request.get("request_id"),
                            attempt_id=attempt_id, batch_key=batch_key)
    if on_reserved is not None:
        on_reserved(ticket)
    outcome = "reserved"
    data = None
    try:
        try:
            with opener.open(req, timeout=timeout) as response:
                data = response.read(16 * 1024 * 1024 + 1)
                if len(data) > 16 * 1024 * 1024:
                    raise TransportError("响应过大，保留预留额度")
        except HTTPError as exc:
            with closing(exc):
                code = exc.code
                outcome = f"http_{code}"
                if code in (401, 403, 429):
                    delay = _retry_after(exc.headers.get("Retry-After")) if code == 429 else 0
                    ledger.settle(ticket, outcome, 0, 0, 0, block=code != 429, cooldown_sec=delay)
                raise TransportError(f"模型端点拒绝请求（HTTP {code}）", code) from None
        except (HTTPException, OSError, ValueError, OverflowError):
            raise TransportError("传输失败或超时，保留预留额度") from None
        try:
            result = _json(data.decode("utf-8-sig"))
            usage = _usage(protocol, result)
        except (ValueError, AttributeError, KeyError, TypeError, RecursionError):
            raise TransportError("无法核实计费用量，保留预留额度") from None
        try:
            reply = _reply(protocol, result, request["stage"])
            serialized = json.dumps(reply, ensure_ascii=False, allow_nan=False)
            if key in serialized:
                raise ValueError("不安全的响应")
            serialized.encode("utf-8")  # Reject unpaired surrogates before persistence.
            outcome = "completed"
        except (ValueError, AttributeError, KeyError, TypeError, IndexError, RecursionError):
            outcome = "invalid_response"
        ledger.settle(ticket, outcome, usage["prompt_tokens"], usage["cached_tokens"], usage["completion_tokens"],
                      cache_write_tokens=usage.get("cache_creation_input_tokens", 0))
        if outcome != "completed":
            raise TransportError("模型输出不完整或 JSON 格式无效，已结算用量")
        with closing(sqlite3.connect(ledger.path.as_uri()+"?mode=ro", uri=True)) as db:
            cost = db.execute("SELECT actual_microyuan FROM costs WHERE usage_id=?", (ticket,)).fetchone()[0]
        return dict(payload=reply, usage=usage, ticket_id=ticket, cost_microyuan=cost)
    finally:
        if audit_dir is not None:
            _audit(audit_dir, ticket, outcome, body, data)
