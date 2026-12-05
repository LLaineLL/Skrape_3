"""MI pakalpojums: izvēle tikai ar vides mainīgajiem (24. funkcija).

LLM_PROVIDER=anthropic  — Claude (izstrādē); LLM_API_KEY = Anthropic API atslēga, LLM_MODEL neobligāts.
LLM_PROVIDER=openwebui  — Open WebUI (ieviešanā); LLM_URL = Open WebUI adrese, LLM_API_KEY, LLM_MODEL.
"""
import os

import chatlas


class LLMConfigError(Exception):
    pass


def settings_problem() -> str:
    """Kas trūkst iestatījumos ("" — viss kārtībā)."""
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if provider not in ("anthropic", "openwebui"):
        return "LLM_PROVIDER jābūt „anthropic” vai „openwebui”"
    missing = [n for n in ("LLM_API_KEY",) if not os.environ.get(n, "").strip()]
    if provider == "openwebui":
        missing += [n for n in ("LLM_URL", "LLM_MODEL") if not os.environ.get(n, "").strip()]
    return f"Nav iestatīts: {', '.join(missing)}" if missing else ""


def make_client(system_prompt: str) -> chatlas.Chat:
    problem = settings_problem()
    if problem:
        raise LLMConfigError(problem)
    provider = os.environ["LLM_PROVIDER"].strip().lower()
    key, model = os.environ["LLM_API_KEY"].strip(), os.environ.get("LLM_MODEL", "").strip() or None
    if provider == "anthropic":
        return chatlas.ChatAnthropic(system_prompt=system_prompt, model=model, api_key=key, max_tokens=16000)
    url = os.environ["LLM_URL"].strip().rstrip("/")
    base_url = url if url.endswith("/api") else f"{url}/api"  # Open WebUI OpenAI saderīgais API
    return chatlas.ChatOpenAICompletions(base_url=base_url, system_prompt=system_prompt, model=model,
                                         api_key=key)


def model_label() -> str:
    provider = os.environ.get("LLM_PROVIDER", "?")
    return f"{provider} · {os.environ.get('LLM_MODEL', '').strip() or 'noklusētais modelis'}"
