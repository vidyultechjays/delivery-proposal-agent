"""Agent tools. Arguments are validated here (subAPI doesn't), errors come back as readable
strings, and all external content is wrapped as untrusted data."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Callable

from discovery.config import Settings
from discovery.documents import Bundle
from discovery.trace import Tracer

FETCH_MAX_CHARS = 6000
_TYPES = {"string": str, "integer": int}


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., str]


class ToolError(Exception):
    pass


def untrusted(source: str, text: str) -> str:
    return f'<untrusted source="{source}">\n{text}\n</untrusted>'


def _search_ddgs(query: str, max_results: int) -> list[dict]:
    from ddgs import DDGS
    return list(DDGS().text(query, max_results=max_results))


def _search_tavily(query: str, max_results: int, api_key: str) -> list[dict]:
    from tavily import TavilyClient
    res = TavilyClient(api_key=api_key).search(query, max_results=max_results)
    return [{"title": r.get("title", ""), "href": r.get("url", ""), "body": r.get("content", "")}
            for r in res.get("results", [])]


def _fetch_text(url: str) -> str:
    import httpx
    import trafilatura
    resp = httpx.get(url, timeout=20, follow_redirects=True, headers={"User-Agent": "discovery-agent/0.1"})
    resp.raise_for_status()
    return trafilatura.extract(resp.text) or ""


def build_tools(bundle: Bundle, settings: Settings) -> dict[str, ToolSpec]:
    def web_search(query: str, max_results: int = 5) -> str:
        if settings.search_provider == "tavily":
            if not settings.tavily_api_key:
                raise ToolError("TAVILY_API_KEY not set")
            results = _search_tavily(query, max_results, settings.tavily_api_key)
        else:
            try:
                results = _search_ddgs(query, max_results)
            except Exception as e:  # ddgs raises instead of returning [] for an empty search
                if "no results found" not in str(e).lower():
                    raise
                results = []
        if not results:
            return f"no results for '{query}'"
        return "\n".join(untrusted(r.get("href", ""), f"{r.get('title', '')}\n{r.get('body', '')}") for r in results)

    def fetch_page(url: str) -> str:
        text = _fetch_text(url)
        if not text:
            return f"no readable text at {url}"
        if len(text) > FETCH_MAX_CHARS:
            text = text[:FETCH_MAX_CHARS] + "\n[truncated]"
        return untrusted(url, text)

    def list_documents() -> str:
        return "\n".join(
            f"{d.doc_id} | type={d.doc_type} | date={d.date or '-'} | author={d.author or '-'} | lines={len(d.lines)}"
            for d in bundle.docs.values())

    def read_document(doc_id: str, start: int = 1, end: int = 200) -> str:
        if doc_id not in bundle.docs:
            raise ToolError(f"no document '{doc_id}'. Use list_documents to see ids")
        return untrusted(doc_id, bundle.read_lines(doc_id, start, end))

    specs = [
        ToolSpec("web_search", "Search the public web. Returns titles, URLs and snippets.",
                 {"type": "object", "properties": {"query": {"type": "string"}, "max_results": {"type": "integer"}},
                  "required": ["query"]}, web_search),
        ToolSpec("fetch_page", "Fetch the readable text of a web page (truncated).",
                 {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}, fetch_page),
        ToolSpec("list_documents", "List the client's supporting documents with id, type, date and author.",
                 {"type": "object", "properties": {}, "required": []}, list_documents),
        ToolSpec("read_document", "Read numbered lines of one client document.",
                 {"type": "object", "properties": {"doc_id": {"type": "string"}, "start": {"type": "integer"},
                                                   "end": {"type": "integer"}}, "required": ["doc_id"]},
                 read_document),
    ]
    return {s.name: s for s in specs}


def openai_tool_defs(tools: dict[str, ToolSpec]) -> list[dict]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description,
                                              "parameters": t.parameters}} for t in tools.values()]


def _validate(spec: ToolSpec, args_json: str) -> dict:
    try:
        args = json.loads(args_json or "{}")
    except json.JSONDecodeError:
        raise ToolError("arguments are not valid JSON")
    if not isinstance(args, dict):
        raise ToolError("arguments must be a JSON object")
    props = spec.parameters["properties"]
    for req in spec.parameters["required"]:
        if req not in args:
            raise ToolError(f"missing required argument '{req}'")
    for k, v in args.items():
        if k not in props:
            raise ToolError(f"unknown argument '{k}'")
        expected = _TYPES[props[k]["type"]]
        if not isinstance(v, expected) or isinstance(v, bool):
            raise ToolError(f"argument '{k}' must be {props[k]['type']}")
    return args


def call_tool(tools: dict[str, ToolSpec], name: str, args_json: str, tracer: Tracer, step: str) -> str:
    start = time.perf_counter()
    ok = True
    try:
        if name not in tools:
            raise ToolError("unknown tool")
        args = _validate(tools[name], args_json)
        result = tools[name].fn(**args)
    except Exception as e:  # every failure becomes a message the model can act on
        ok = False
        reason = str(e) if isinstance(e, ToolError) else f"{type(e).__name__}: {e}"
        result = f"ERROR: {name}: {reason}. You can retry with different arguments or continue without this tool."
    tracer.event(step, "tool", tool=name, args=args_json, ok=ok, latency_ms=int((time.perf_counter() - start) * 1000),
                 result_chars=len(result), result_preview=result[:200])
    return result
