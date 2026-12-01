import json
from pathlib import Path

import pytest

from discovery import tools as T
from discovery.config import Settings
from discovery.documents import load_bundle
from discovery.trace import Tracer

BUNDLE = load_bundle(Path(__file__).parent / "fixtures" / "bundle_basic")


@pytest.fixture
def env(tmp_path):
    return T.build_tools(BUNDLE, Settings()), Tracer(tmp_path / "r", {})


def call(env, name, args):
    tools, tracer = env
    return T.call_tool(tools, name, json.dumps(args) if not isinstance(args, str) else args, tracer, "research")


def test_openai_tool_defs_shape(env):
    defs = T.openai_tool_defs(env[0])
    names = {d["function"]["name"] for d in defs}
    assert names == {"web_search", "fetch_page", "list_documents", "read_document"}
    assert all(d["type"] == "function" and "parameters" in d["function"] for d in defs)


def test_list_documents_shows_ids_types(env):
    out = call(env, "list_documents", {})
    assert "01-notes" in out and "02-email" in out and "email" in out


def test_read_document_wraps_untrusted(env):
    out = call(env, "read_document", {"doc_id": "01-notes", "start": 5, "end": 5})
    assert out.startswith('<untrusted source="01-notes">') and "5: Current storefront" in out


def test_read_document_unknown_doc_is_error(env):
    assert call(env, "read_document", {"doc_id": "nope"}).startswith("ERROR: read_document")


def test_unknown_tool_returns_error_string(env):
    assert call(env, "delete_everything", {}).startswith("ERROR: delete_everything: unknown tool")


@pytest.mark.parametrize("args", [{}, {"query": "x", "max_results": "five"}, "not json"])
def test_bad_args_return_error_string(env, args):
    out = call(env, "web_search", args)
    assert out.startswith("ERROR: web_search") and "retry" in out


def test_search_failure_returns_error_not_raise(env, monkeypatch):
    def boom(query, max_results):
        raise RuntimeError("rate limited")
    monkeypatch.setattr(T, "_search_ddgs", boom)
    assert call(env, "web_search", {"query": "agentic commerce"}).startswith("ERROR: web_search")


def test_empty_search_result_says_no_results(env, monkeypatch):
    monkeypatch.setattr(T, "_search_ddgs", lambda query, max_results: [])
    assert "no results" in call(env, "web_search", {"query": "zzz"})


def test_search_results_wrapped_untrusted(env, monkeypatch):
    monkeypatch.setattr(T, "_search_ddgs", lambda query, max_results: [
        {"title": "A", "href": "https://a.example", "body": "about A"}])
    out = call(env, "web_search", {"query": "a"})
    assert '<untrusted source="https://a.example">' in out and "about A" in out


def test_fetch_page_truncates_and_wraps(env, monkeypatch):
    monkeypatch.setattr(T, "_fetch_text", lambda url: "x" * 10_000)
    out = call(env, "fetch_page", {"url": "https://a.example"})
    assert out.startswith('<untrusted source="https://a.example">')
    assert "x" * T.FETCH_MAX_CHARS in out and "x" * (T.FETCH_MAX_CHARS + 1) not in out
    assert "[truncated]" in out


def test_every_call_traced(env, monkeypatch):
    monkeypatch.setattr(T, "_search_ddgs", lambda query, max_results: [])
    call(env, "list_documents", {})
    call(env, "web_search", {})
    evs = env[1].events
    assert [e["tool"] for e in evs] == ["list_documents", "web_search"]
    assert evs[0]["ok"] is True and evs[1]["ok"] is False and "latency_ms" in evs[0] and "args" in evs[0]


def test_ddgs_no_results_exception_is_empty_not_error(env, monkeypatch):
    class DDGSException(Exception):
        pass

    def raise_empty(query, max_results):
        raise DDGSException("No results found.")
    monkeypatch.setattr(T, "_search_ddgs", raise_empty)
    out = call(env, "web_search", {"query": "zzz"})
    assert out.startswith("no results") and env[1].events[-1]["ok"] is True
