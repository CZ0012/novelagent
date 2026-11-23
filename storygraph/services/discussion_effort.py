"""Per-turn discussion controls. Capability checks never contact a provider."""
from storygraph.core.errors import ContractError
from storygraph.core.reasoning_capabilities import anthropic_efforts, official_endpoint, openai_efforts
from storygraph.services.author_connections import runtime_scope


def discussion_efforts(runtime):
    protocol = runtime.llm_protocol
    plan = runtime.llm_auth_mode == "chatgpt_plan"
    if (protocol == "responses" and plan) or (protocol in {"responses", "chat_completions"}
            and official_endpoint(runtime.llm_base_url, "api.openai.com")):
        catalog = getattr(runtime, "discussion_model_catalog", None)
        known = catalog.efforts(runtime_scope(runtime), runtime.llm_model) if catalog is not None else None
        return list(openai_efforts(runtime.llm_model)) if known is None else list(known)
    if protocol == "chat_completions" and official_endpoint(runtime.llm_base_url, "api.deepseek.com"):
        return ["none", "low", "high", "max"]
    if protocol == "anthropic_messages" and official_endpoint(runtime.llm_base_url, "api.anthropic.com"):
        return list(anthropic_efforts(runtime.llm_model))
    return []


def apply_discussion_effort(runtime, requested):
    if requested is None:
        return
    if requested == "provider_default":
        runtime.llm_thinking_mode = "provider_default"
        runtime.llm_reasoning_effort = None
    elif requested not in discussion_efforts(runtime):
        raise ContractError("authoring_reasoning_effort_unsupported")
    elif runtime.llm_protocol == "chat_completions" and official_endpoint(runtime.llm_base_url, "api.deepseek.com"):
        runtime.llm_thinking_mode = "disabled" if requested == "none" else "enabled"
        runtime.llm_reasoning_effort = None if requested == "none" else requested
    else:
        runtime.llm_reasoning_effort = requested
    runtime.model_execution = dict(runtime.model_execution, thinking_mode=runtime.llm_thinking_mode,
                                   reasoning_effort=runtime.llm_reasoning_effort)
