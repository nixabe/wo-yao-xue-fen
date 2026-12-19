"""
A conversation with tool calling for the same providers as llm.py.

    chat = Chat(provider, model, api_key, system, tools, base_url)
    turn = chat.send("...")                    # -> Turn(text, calls)
    turn = chat.reply([(call_id, "result")])   # after running turn.calls

`tools` is a list of {name, description, input_schema}, exactly what the MCP servers advertise.

`temperature` and `seed` pin the sampling so that the same input gives the same answer as far as the server
allows. A provider that rejects one of them is asked again without it, and `sampling_ignored` says so.

`usage` counts the tokens of every completion ({"input_tokens", "output_tokens", "calls"}), so an analysis can say
what it cost. A server that reports no usage counts the call with zero tokens.
"""
import json
import re
from dataclasses import dataclass, field

from llm import GEMINI_BASE_URL, PROVIDERS, SELF_HOSTED, self_hosted_url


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
                 base_url: str = "", max_tokens: int = 8192, temperature: float | None = None,
                 seed: int | None = None):
        self.provider, self.model, self.system = provider, model or PROVIDERS[provider][0], system
        self.tools = list(tools or [])
        self.max_tokens = max_tokens
        self.tools_unavailable = False
        self.sampling_ignored = False
        self.sampling = {}
        if temperature is not None:
            self.sampling["temperature"] = temperature
        if seed is not None and provider != "Claude":        # the Claude API has no seed
            self.sampling["seed"] = seed
        self.messages = []
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
        if provider in SELF_HOSTED:
            from openai import OpenAI
            self.client = OpenAI(api_key=api_key or "no-key", base_url=self_hosted_url(provider, base_url))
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

    def _count(self, input_tokens, output_tokens) -> None:
        self.usage["calls"] += 1
        self.usage["input_tokens"] += int(input_tokens or 0)
        self.usage["output_tokens"] += int(output_tokens or 0)

    def _complete(self) -> Turn:
        return self._claude() if self.provider == "Claude" else self._openai()

    def _create(self, create, **kwargs):
        """One completion with the pinned sampling. Models that only accept their default sampling (some
        reasoning models) reject the parameters: drop them, remember it, and ask again."""
        try:
            return create(**kwargs, **self.sampling)
        except Exception as exc:
            if not (self.sampling and re.search(r"temperature|seed|sampling", str(exc), re.IGNORECASE)):
                raise
            self.sampling, self.sampling_ignored = {}, True
            return create(**kwargs)

    def _claude(self) -> Turn:
        kwargs = {}
        if self.tools:
            kwargs["tools"] = self.tools
        resp = self._create(self.client.messages.create, model=self.model, max_tokens=self.max_tokens,
                            system=self.system, messages=self.messages, **kwargs)
        self.messages.append({"role": "assistant", "content": resp.content})
        usage = getattr(resp, "usage", None)
        self._count(getattr(usage, "input_tokens", 0), getattr(usage, "output_tokens", 0))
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
            resp = self._create(self.client.chat.completions.create, model=self.model, messages=messages, **kwargs)
        except Exception as exc:
            # Some local servers have no tool calling. The context already holds the pre-fetched MCP results,
            # so carry on without tools and say so in the result, rather than failing the whole run.
            first = len(self.messages) == 1
            if not (self.tools and first and "tool" in str(exc).lower()):
                raise
            self.tools, self.tools_unavailable = [], True
            resp = self._create(self.client.chat.completions.create, model=self.model, messages=messages)
        usage = getattr(resp, "usage", None)
        self._count(getattr(usage, "prompt_tokens", 0), getattr(usage, "completion_tokens", 0))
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
