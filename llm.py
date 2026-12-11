"""
Thin wrapper so the app can call OpenAI, Claude, Gemini or a self-hosted server (llama.cpp, Clef-Flash) with one
function.
System 1 on purpose: one prompt in, one answer out. No tools, no verification.
"""
import os

PROVIDERS = {
    # name: (default model, environment variable for the key)
    "OpenAI": ("gpt-4.1-mini", "OPENAI_API_KEY"),
    "Claude": ("claude-haiku-5-5", "ANTHROPIC_API_KEY"),
    "Gemini": ("gemini-2.5-flash", "GEMINI_API_KEY"),
    "llama.cpp": ("local", "LLAMACPP_API_KEY"),
    "Clef-Flash": (os.environ.get("CLEF_MODEL", "clef-flash"), "CLEF_API_KEY"),
}
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
# llama-server speaks the OpenAI chat API under /v1. The key is optional (only if started with --api-key).
LLAMACPP_BASE_URL = os.environ.get("LLAMACPP_BASE_URL", "http://localhost:8080/v1")
# Self-hosted, OpenAI-compatible servers: provider -> base URL. The address of a private server belongs in the
# environment, not in the repository, so Clef-Flash has no default.
SELF_HOSTED = {"llama.cpp": LLAMACPP_BASE_URL, "Clef-Flash": os.environ.get("CLEF_BASE_URL", "")}


def self_hosted_url(provider: str, base_url: str = "") -> str:
    """The /v1 address of a self-hosted server. Accepts the address with or without the /v1 suffix."""
    url = (base_url or SELF_HOSTED[provider]).strip().rstrip("/")
    if not url:
        raise ValueError(f"No server address for {provider}. Enter it in the sidebar or set CLEF_BASE_URL.")
    return url if url.endswith("/v1") else url + "/v1"


def default_key(provider: str) -> str:
    return os.environ.get(PROVIDERS[provider][1], "")


def call_llm(provider: str, model: str, api_key: str, system: str, user: str, max_tokens: int = 4096,
             base_url: str = "") -> str:
    if provider in SELF_HOSTED:
        from openai import OpenAI
        # The OpenAI client refuses an empty key, so send a placeholder when the server has none.
        client = OpenAI(api_key=api_key or "no-key", base_url=self_hosted_url(provider, base_url))
        # No token limit: reasoning models (Qwen3, DeepSeek-R1, gpt-oss...) can spend thousands of tokens
        # thinking before the answer. The server stops at its own context size (-c) instead.
        resp = client.chat.completions.create(
            model=model or PROVIDERS[provider][0],
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        choice = resp.choices[0]
        if not choice.message.content:
            # An empty answer is a server/model setup problem, not a model flaw, so don't let it reach the parser.
            thought = getattr(choice.message, "reasoning_content", None) or ""
            hint = (" The model only produced reasoning; raise the server context (-c) or turn thinking off."
                    if thought else "")
            raise RuntimeError(f"{provider} returned an empty answer (finish_reason={choice.finish_reason}).{hint}")
        return choice.message.content

    if not api_key:
        raise ValueError(f"No API key for {provider}. Enter it in the sidebar or set {PROVIDERS[provider][1]}.")

    if provider == "Claude":
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        resp = client.messages.create(model=model, max_tokens=max_tokens, system=system,
                                      messages=[{"role": "user", "content": user}])
        return "".join(block.text for block in resp.content if block.type == "text")

    from openai import OpenAI
    client = OpenAI(api_key=api_key, base_url=GEMINI_BASE_URL if provider == "Gemini" else None)
    # No token limit here: newer OpenAI models reject `max_tokens`, and the defaults are large enough.
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return resp.choices[0].message.content or ""
