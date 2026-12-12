"""Talking to the model.

The agent keeps its history in one small format of its own:

    {"role": "user",  "text": "..."}
    {"role": "model", "text": "...", "calls": [{"id", "name", "args"}], "raw": <provider object>}
    {"role": "tool",  "results": [{"id", "name", "content": "<json string>"}]}

GeminiLLM converts that to Gemini `Content` objects. MockLLM reads it directly and is
what you get when no API key is set, so the app and the tests work offline.
"""
import json
import re
import time
from dataclasses import dataclass, field

from . import config
from .rag import tokenize


class LLMError(Exception):
    """The model call failed (bad key, quota, network, ...)."""


@dataclass
class LLMResponse:
    text: str = ""
    calls: list = field(default_factory=list)  # [{"id", "name", "args"}]
    raw: object = None


class GeminiLLM:
    mode = "gemini"

    def __init__(self, api_key, model):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model

    def complete(self, system, messages, tools):
        from google.genai import errors, types

        declarations = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["parameters"],
            )
            for t in tools
        ]
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            max_output_tokens=2048,
            # we run the tool loop ourselves so every call shows up in the trace
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents = self._contents(messages)

        for attempt in range(3):
            try:
                resp = self.client.models.generate_content(
                    model=self.model, contents=contents, config=cfg
                )
                break
            except errors.APIError as exc:
                # 429 / 503 are usually gone after a second or two
                if exc.code in (429, 503) and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise LLMError(f"Gemini API error {exc.code}: {exc.message}") from exc
            except Exception as exc:
                raise LLMError(f"Gemini request failed: {exc}") from exc

        candidate = resp.candidates[0] if resp.candidates else None
        if candidate is None or candidate.content is None:
            return LLMResponse()  # blocked or empty, the agent falls back to a default message

        text, calls = [], []
        for i, part in enumerate(candidate.content.parts or []):
            if part.function_call:
                fc = part.function_call
                calls.append({"id": fc.id or f"call_{i}", "name": fc.name,
                              "args": dict(fc.args or {})})
            elif part.text and not part.thought:
                text.append(part.text)
        # keep the model's own turn: Gemini 3 wants thought signatures sent back untouched
        return LLMResponse("".join(text), calls, candidate.content)

    @staticmethod
    def _contents(messages):
        from google.genai import types

        contents = []
        for m in messages:
            if m["role"] == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=m["text"])]))
            elif m["role"] == "model":
                if m.get("raw") is not None:
                    contents.append(m["raw"])
                    continue
                parts = [types.Part(text=m["text"])] if m["text"] else []
                parts += [types.Part.from_function_call(name=c["name"], args=c["args"])
                          for c in m["calls"]]
                contents.append(types.Content(role="model", parts=parts))
            else:
                parts = [types.Part.from_function_response(name=r["name"],
                                                           response=json.loads(r["content"]))
                         for r in m["results"]]
                contents.append(types.Content(role="user", parts=parts))
        return contents


class MockLLM:
    """Rule-based stand-in. Picks a tool with a few regexes, then writes the answer
    from whatever the tool returned."""

    mode = "offline-mock"

    def complete(self, system, messages, tools):
        if messages[-1]["role"] == "user":
            return self._route(messages[-1]["text"])
        return self._compose(messages)

    @staticmethod
    def _call(name, args):
        return LLMResponse(calls=[{"id": f"mock_{name}", "name": name, "args": args}])

    def _route(self, q):
        if m := re.search(r"ORD-\d+", q, re.I):
            return self._call("get_order_status", {"order_id": m.group(0).upper()})
        if m := re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", q, re.I):
            return self._call("calculate", {"expression": f"({m.group(1)}/100)*{m.group(2)}"})
        if re.search(r"\d\s*[+*/x×]\s*\d", q):
            m = re.search(r"(\d[\d.\s+\-*/x×()]*\d)", q)
            if m:
                return self._call("calculate", {"expression": re.sub(r"[x×]", "*", m.group(1))})
        return self._call("search_knowledge_base", {"query": q})

    def _compose(self, messages):
        question = messages[0]["text"]
        result = messages[-1]["results"][0]
        name, data = result["name"], json.loads(result["content"])

        if "error" in data:
            text = f"I couldn't complete that: {data['error']}."
        elif name == "calculate":
            text = f"The result is {data['result']}."
        elif name == "get_order_status":
            text = (f"Order {data['order_id']} is {data['status']} "
                    f"(carrier: {data['carrier']}, ETA: {data['eta']}).")
        else:
            text = self._answer_from_chunks(question, data["results"])
        return LLMResponse(text)

    @staticmethod
    def _answer_from_chunks(question, results):
        if not results:
            return "I couldn't find that in the knowledge base, so I can't answer it reliably."
        top = results[0]
        body = top["text"].split(": ", 1)[-1]
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
        words = set(tokenize(question))
        # take the (up to) two sentences that share the most words with the question
        scored = [(len(words & set(tokenize(s))), i, s) for i, s in enumerate(sentences)]
        best = sorted([t for t in sorted(scored, reverse=True) if t[0] > 0][:2], key=lambda t: t[1])
        picked = " ".join(s for _, _, s in best) or sentences[0]
        return f"{picked} [{top['source']}]"


def build_llm():
    if config.GEMINI_API_KEY:
        return GeminiLLM(config.GEMINI_API_KEY, config.LLM_MODEL)
    return MockLLM()
