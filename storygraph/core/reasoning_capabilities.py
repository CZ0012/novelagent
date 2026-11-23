"""Reasoning capabilities for known, trusted protocol/endpoint combinations."""
import re
from urllib.parse import urlsplit


EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
_STANDARD = ("low", "medium", "high", "xhigh", "max")
_OPENAI_MODELS = {
    "gpt-6.2-astra": _STANDARD, "gpt-6.2-sol": _STANDARD,
    "gpt-6-astra": _STANDARD, "gpt-6.1-sol": _STANDARD,
    **{name: ("none", *_STANDARD) for name in (
        "gpt-6.1-terra", "gpt-6-sol", "gpt-6-luna",
        "gpt-5.6", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna",
    )},
    "gpt-5.5": ("none", "low", "medium", "high", "xhigh"),
}
_ANTHROPIC_MODELS = {
    "claude-opus-4-6": ("low", "medium", "high", "max"),
    "claude-sonnet-4-6": ("low", "medium", "high", "max"),
    **{name: _STANDARD for name in (
        "claude-opus-4-7", "claude-opus-4-8", "claude-opus-5", "claude-sonnet-5",
    )},
}


def official_endpoint(url, host):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.hostname == host and parsed.port in (None, 443)
                and parsed.username is None and parsed.password is None
                and not parsed.query and not parsed.fragment)
    except (ValueError, TypeError):
        return False


def catalog_efforts(model):
    values = model.get("supported_reasoning_levels")
    if not isinstance(values, list):
        values = model.get("supported_reasoning_efforts")
    if not isinstance(values, list):
        return []
    offered = [value.get("effort") if isinstance(value, dict) else value for value in values]
    return [level for level in EFFORTS if level in offered]


def base_model_name(model):
    return re.sub(r"-(?:20\d\d-\d\d-\d\d|20\d{6})$", "", model)


def openai_efforts(model):
    return _OPENAI_MODELS.get(base_model_name(model), ())


def anthropic_efforts(model):
    return _ANTHROPIC_MODELS.get(base_model_name(model), ())
