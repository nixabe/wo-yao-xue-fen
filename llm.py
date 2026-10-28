"""
Thin wrapper so the app can call OpenAI, Claude, Gemini or a local llama.cpp server with one function.
System 1 on purpose: one prompt in, one answer out. No tools, no verification.
"""
import os

PROVIDERS = {
    # name: (default model, environment variable for the key)
    "OpenAI": ("gpt-4.1-mini", "OPENAI_API_KEY"),
    "Claude": ("claude-haiku-5-5", "ANTHROPIC_API_KEY"),
    "Gemini": ("gemini-2.5-flash", "GEMINI_API_KEY"),
    "llama.cpp": ("local", "LLAMACPP_API_KEY"),
}
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
# llama-server speaks the OpenAI chat API under /v1. The key is optional (only if started with --api-key).
LLAMACPP_BASE_URL = os.environ.get("LLAMACPP_BASE_URL", "http://localhost:8080/v1")


def default_key(provider: str) -> str:
    return os.environ.get(PROVIDERS[provider][1], "")


def call_llm(provider: str, model: str, api_key: str, system: str, user: str, max_tokens: int = 4096,
             base_url: str = "") -> str:
    if provider == "llama.cpp":
        from openai import OpenAI
        # The OpenAI client refuses an empty key, so send a placeholder when the server has none.
        client = OpenAI(api_key=api_key or "no-key", base_url=base_url or LLAMACPP_BASE_URL)
        resp = client.chat.completions.create(
            model=model or "local", max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        return resp.choices[0].message.content or ""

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
