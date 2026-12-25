"""Strict, offline TOML readers. Credentials are names of environment variables only."""
import math
from pathlib import Path
import re

CONFIG = Path(__file__).resolve().parents[1] / "config"
THINKING = frozenset(("off", "low", "medium", "high", "xhigh"))
RATES = {"input_microyuan_per_1m", "cached_input_microyuan_per_1m",
         "cache_write_input_microyuan_per_1m", "output_microyuan_per_1m"}
STAGES = {"draft_low_med", "high_direct_rewrite", "polish_patch", "optional_logic_audit"}
PROTOCOLS = {"openai_compatible", "anthropic", "gemini", "mock"}
QA_CHECKS = frozenset("""
    PROPER_NAME_MISSING IDIOM_MISMATCH PARAGRAPH_COUNT_MISMATCH EMPTY_OR_LEAKED_PLACEHOLDER
    LITERAL_LOST NUMBER_OR_REF_MISMATCH UNDER_TRANSLATION OVER_TRANSLATION UNBALANCED_PUNCTUATION
    UNTRANSLATED_ENGLISH NEGATION_DROPPED QUESTION_DROPPED ARCHAIC_REGISTER CALQUE_PHRASING
    MODERN_SLANG_OR_CORP MODEL_UNCERTAINTY_FLAG SEMANTIC_DRIFT_SUSPECT
    SCRIPTURE_BOOK_MISMATCH EDITORIAL_MARKER_LOST STRUCTURE_MISMATCH
""".split())
SECRET = re.compile(r"sk-|AIza", re.I)


def _read(path):
    import tomllib

    text = Path(path).read_text(encoding="utf-8")
    if SECRET.search(text):
        raise ValueError("配置禁止包含明文凭证")
    config = tomllib.loads(text)
    # Inspect decoded strings too, including escaped TOML values.
    def inspect(obj):
        if isinstance(obj, str) and SECRET.search(obj):
            raise ValueError("配置禁止包含明文凭证")
        if isinstance(obj, dict):
            for key, value in obj.items():
                inspect(key)
                inspect(value)
        if isinstance(obj, list):
            for value in obj:
                inspect(value)
    inspect(config)
    return config


def _require(condition, field):
    if not condition:
        raise ValueError(f"配置缺失或无效（{field}）")


def _keys(obj, required, optional=()):
    _require(isinstance(obj, dict) and required <= obj.keys()
             and obj.keys() <= required.union(optional), "字段集合")


def _text(value):
    return isinstance(value, str) and value.strip() and value == value.strip()


def _strings(values, field):
    _require(isinstance(values, list) and all(_text(v) for v in values)
             and len(set(values)) == len(values), field)


def _table(items, field):
    _require(isinstance(items, dict) and items, field)
    for key, row in items.items():
        _require(re.fullmatch(r"[A-Za-z0-9_-]+", key) and isinstance(row, dict), field)
        yield key, row


def list_profiles():
    return sorted(path.stem for path in (CONFIG / "profiles").glob("*.toml"))


def load_profile(name_or_path):
    builtin = str(name_or_path) in list_profiles()
    path = CONFIG / "profiles" / f"{name_or_path}.toml" if builtin else Path(name_or_path)
    p = _read(path)
    strings = {"profile_id", "display_name", "genre", "notes"}
    numbers = {"ot_weight", "nt_weight", "cuv_density", "length_ratio_min", "length_ratio_max"}
    lists = {"qa_enabled_checks", "qa_extra_forbidden_terms", "qa_exempt_terms"}
    _keys(p, strings | numbers | lists | {"allow_typo_fix", "high_risk_threshold"})
    for key in strings:
        _require(_text(p[key]), key)
    _require(re.fullmatch("[a-z][a-z0-9_]*", p["profile_id"])
             and (not builtin or p["profile_id"] == str(name_or_path)), "profile_id")
    for key in numbers:
        value = p[key]
        _require(type(value) in (float, int) and 0 <= value < math.inf, key)
    _require(p["ot_weight"] + p["nt_weight"] > 0, "经卷权重")
    _require(p["cuv_density"] <= 1, "cuv_density")
    _require(0 < p["length_ratio_min"] < p["length_ratio_max"], "长度比")
    _require(type(p["allow_typo_fix"]) is bool, "allow_typo_fix")
    _require(type(p["high_risk_threshold"]) is int and p["high_risk_threshold"] > 0,
             "high_risk_threshold")
    for key in lists:
        _strings(p[key], key)
    checks = p["qa_enabled_checks"]
    _require(checks == ["*"] or (checks and set(checks) <= QA_CHECKS), "qa_enabled_checks")
    _require(not set(p["qa_extra_forbidden_terms"]).intersection(p["qa_exempt_terms"]), "禁用与豁免冲突")
    return p


def load_models(path):
    config = _read(path)
    _keys(config, {"providers", "models"})
    env = {"api_key_env", "base_url_env"}
    flags = {"supports_prompt_cache", "free_tier_guard", "mask_phone_numbers"}
    for _, provider in _table(config["providers"], "providers"):
        _keys(provider, {"protocol"}, env | flags)
        protocol = provider["protocol"]
        _require(_text(protocol) and protocol in PROTOCOLS, "protocol")
        if protocol != "mock":
            _require("api_key_env" in provider, "api_key_env")
        for key in env.intersection(provider):
            _require(_text(provider[key]) and re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", provider[key]), key)
        for key in flags.intersection(provider):
            _require(type(provider[key]) is bool, key)
    for _, model in _table(config["models"], "models"):
        _keys(model, {"provider", "model_id", "role_tags", "thinking", "max_output_tokens"},
              RATES | {"response_format"})
        _require(_text(model["provider"]) and model["provider"] in config["providers"], "provider")
        _require(_text(model["model_id"]), "model_id")
        _strings(model["role_tags"], "role_tags")
        _require(model["role_tags"], "role_tags")
        _require(_text(model["thinking"]) and model["thinking"] in THINKING, "thinking")
        _require(model.get("response_format", "text") in ("text", "json_object"), "response_format")
        _require(type(model["max_output_tokens"]) is int and model["max_output_tokens"] > 0,
                 "max_output_tokens")
        for key in RATES.intersection(model):
            _require(type(model[key]) is int and model[key] >= 0, key)
    return config


def load_routing(path):
    """Resolve routes against the matching sibling model file, never an implicit fallback."""
    path = Path(path)
    config = _read(path)
    _keys(config, {"budget", "routes"})
    budget = config["budget"]
    _keys(budget, {"default_run_cap_microyuan", "dry_run_default"})
    cap = budget["default_run_cap_microyuan"]
    _require(type(cap) is int and cap >= 0, "default_run_cap_microyuan")
    _require(type(budget["dry_run_default"]) is bool, "dry_run_default")
    filename = "models.example.toml" if path.name == "routing.example.toml" else "models.toml"
    models = load_models(path.with_name(filename))["models"]
    for name, route in _table(config["routes"], "routes"):
        _require(name in list_profiles(), "route profile")
        _keys(route, STAGES)
        for stage, keys in route.items():
            _strings(keys, stage)
            _require((keys or stage == "optional_logic_audit") and set(keys) <= models.keys(), stage)
    return config
