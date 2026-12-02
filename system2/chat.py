"""
A conversation with tool calling for the same four providers as llm.py.

    chat = Chat(provider, model, api_key, system, tools, base_url)
    turn = chat.send("...")                    # -> Turn(text, calls)
    turn = chat.reply([(call_id, "result")])   # after running turn.calls

`tools` is a list of {name, description, input_schema}, exactly what the MCP servers advertise.
"""
import json
from dataclasses import dataclass, field

from llm import GEMINI_BASE_URL, LLAMACPP_BASE_URL, PROVIDERS


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    text: str
    calls: list = field(default_factory=list)


class Chat:
    def __init__(self, provider: str, model: str, api_key: str, system: str, tools: list | None = None,
                 base_url: str = "", max_tokens: int = 8192):
        self.provider, self.model, self.system = provider, model or "local", system
        self.tools = list(tools or [])
        self.max_tokens = max_tokens
        self.tools_unavailable = False
        self.messages = []
        if provider == "llama.cpp":
            from openai import OpenAI
            self.client = OpenAI(api_key=api_key or "no-key", base_url=base_url or LLAMACPP_BASE_URL)
        else:
            if not api_key:
                raise ValueError(f"No API key for {provider}. Enter it in the sidebar or set {PROVIDERS[provider][1]}.")
            if provider == "Claude":
                import anthropic
                self.client = anthropic.Anthropic(api_key=api_key)
            else:
                from openai import OpenAI
                self.client = OpenAI(api_key=api_key, base_url=GEMINI_BASE_URL if provider == "Gemini" else None)

    def send(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._complete()

    def reply(self, results: list) -> Turn:
        if self.provider == "Claude":
            self.messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": cid, "content": content} for cid, content in results]})
        else:
            self.messages += [{"role": "tool", "tool_call_id": cid, "content": content} for cid, content in results]
        return self._complete()

    def _complete(self) -> Turn:
        return self._claude() if self.provider == "Claude" else self._openai()

    def _claude(self) -> Turn:
        kwargs = {}
        if self.tools:
            kwargs["tools"] = self.tools
        resp = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=self.system,
                                           messages=self.messages, **kwargs)
        self.messages.append({"role": "assistant", "content": resp.content})
        return Turn("".join(b.text for b in resp.content if b.type == "text"),
                    [Call(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"])

    def _openai(self) -> Turn:
        messages = [{"role": "system", "content": self.system}] + self.messages
        kwargs = {}
        if self.tools:
            kwargs["tools"] = [{"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
                for t in self.tools]
        try:
            resp = self.client.chat.completions.create(model=self.model, messages=messages, **kwargs)
        except Exception as exc:
            # Some local servers have no tool calling. The context already holds the pre-fetched MCP results,
            # so carry on without tools and say so in the result, rather than failing the whole run.
            first = len(self.messages) == 1
            if not (self.tools and first and "tool" in str(exc).lower()):
                raise
            self.tools, self.tools_unavailable = [], True
            resp = self.client.chat.completions.create(model=self.model, messages=messages)
        msg = resp.choices[0].message
        calls = []
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(Call(tc.id, tc.function.name, args if isinstance(args, dict) else {}))
        entry = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            entry["tool_calls"] = [tc.model_dump(exclude_none=True) for tc in msg.tool_calls]
        self.messages.append(entry)
        if not calls and not msg.content:
            raise RuntimeError(f"{self.provider} returned an empty answer "
                               f"(finish_reason={resp.choices[0].finish_reason}).")
        return Turn(msg.content or "", calls)
