# Decisions

Dated log of choices and why. Newest at the bottom.

## 2026-12-01: Project and problem
- **Problem:** a discovery-to-proposal agent (see README). Chosen over extending the earlier Company Knowledge Graph POC because the POC was a fixed pipeline, not an agent. This problem needs the agent to decide what to research, and its quality can be graded against synthetic cases with known answers. The KG POC comes back in Week 2 as a `company_research` tool.
- **Input is a bundle of supporting documents**, not only meeting notes. Real engagements arrive as notes + emails + decks + requirements docs, and contradictions *between* documents are among the most useful things to catch. Week 1 reads `.txt`/`.md`. PDF/DOCX/PPTX come in Week 2.
- **Synthetic data only**, set at real public non-client companies (Rise Up rule). The real client notes that inspired this are not used.

## 2026-12-01: Language and tooling
- **Python 3.12 + uv.** Agent and eval tooling (LangGraph, PydanticAI, DeepEval, Inspect, Ragas) is Python-first, which matters most in Week 3. uv gives a reproducible lockfile for the evaluator's fresh-clone run.
- **Flat `discovery/` package** (not `src/`), so the evaluator can find the code quickly from the README.

## 2026-12-01: Models in development via subAPI
- **subAPI** (`github.com/arjun-techjays/subAPI`) runs locally and exposes an OpenAI-compatible endpoint backed by the signed-in Claude Code CLI. It needs no metered key to start building.
- **Verified on Windows** (the README says it's built for macOS/Linux): `npm run doctor` passes for Claude, and a live call returned a reply with usage `prompt_tokens=1123, completion_tokens=18`. Codex isn't installed, so Claude is the only provider.
- **Cost of this choice:** about 1.1k prompt tokens of overhead per call even for a one-line prompt; each call is a fresh process (slower); tool calling is *emulated* and tool-argument schemas aren't validated by the gateway; `temperature`/`max_tokens` aren't supported; `tools` can't be combined with `response_format`. Our code therefore validates tool arguments itself and never sends sampling parameters.
- **Escape hatch:** the endpoint, key and model all come from `.env` (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `MODEL`), so moving to a real API key needs no code change.
- subAPI's own `.env` sets `SUBAPI_DEFAULT_PROVIDER=claude` and `SUBAPI_IGNORE_UNSUPPORTED_PARAMS=true`. The second protects against frameworks that send sampling parameters by default.

## 2026-12-01: Tuesday: hand-rolled research loop (no framework)
`discovery/raw_loop.py`: model call → tool calls → tool results appended → repeat, capped by `MAX_RESEARCH_STEPS`, then a forced JSON-only final call.

**Live run** (fixture bundle, subAPI `claude/sonnet`, ddgs search): 3 model calls, 7 tool calls (the model batched 2–4 calls per turn), 3 cited findings (Shopify Sidekick, a reorder-forecasting app), ~15k input / 1k output tokens, **≈ $0.04 API-equivalent**, ~24 s of model time. Trace: `runs/live-raw-loop/trace.jsonl`.

**What was tedious to hand-roll:**
- **Message bookkeeping.** Echoing the assistant's `tool_calls` back in exactly the right shape, then one `role: tool` message per `tool_call_id`, in order. Getting it wrong just makes the gateway 400.
- **Tool schemas twice.** A JSON schema for the model *and* my own argument validator, because subAPI's emulated tool calling doesn't validate arguments.
- **The "done" protocol.** Deciding when the loop is finished (no tool calls), then coaxing a parseable JSON final answer (fence stripping, a follow-up ask when the reply was prose, and a forced final call after the step cap).
- **Errors as data.** Every tool failure has to become a string the model can act on. Real example: `ddgs` *raises* on an empty search instead of returning `[]`, so a normal "no results" looked like an outage until I special-cased it (test added).
- **No retries, no streaming, no state persistence, no pause-for-human.** Each of those would be more hand-written code, and they're exactly what Week 2 needs.

**What this baseline is for:** Wednesday's framework spikes re-implement this same loop, so the comparison is like-for-like.

## 2026-12-01: Wednesday: framework shortlist, spikes and choice

**Shortlist (judged on this problem's needs, not popularity).** The needs: a staged flow (extract → gaps → research → options → report), an agentic tool loop for research, a **pause for human review** before the proposal (Week 2), **state that persists** across meetings (Week 2), and it must work through subAPI's emulated tool calling.

| Candidate | Fit | Risk going in |
|---|---|---|
| LangGraph | Graph = our staged flow; `interrupt` for human review; checkpointers for persistence | Does `ChatOpenAI.bind_tools` survive subAPI's emulated tool calls? |
| PydanticAI | Typed outputs everywhere (our stages are all typed); built-in usage limits | Staged flow + human pause are less central to it |
| OpenAI Agents SDK | Built-in tracing and guardrails | Defaults to the Responses API, which subAPI returns **501** for. **Not spiked.** |

**Spikes** (`spikes/`): the same research task, web_search only, through subAPI `claude/sonnet`:

| | Hand-rolled (Tue) | LangGraph 1.2 | PydanticAI 2.77 |
|---|---|---|---|
| Worked through subAPI first try | yes (after bookkeeping fixes) | **yes** | **yes** |
| Code lines | 61 | 40 | **26** |
| Model requests / tool calls | 3 / 7 | 2 / 3 (parallel) | 2 / 3 (parallel) |
| Tokens in / out | 14.8k / 1.0k | 7.7k / 1.3k | 6.1k / 1.1k |
| Wall time | ~24 s | 22 s | 25 s |
| Final answer | manual JSON parse + repair | manual JSON parse | **typed `Findings` object** (via an output tool, which sidesteps subAPI's "no tools + response_format" limit) |
| Step cap | hand-written | hand-written in the router | built-in `UsageLimits(request_limit=…)` |

**Decision: LangGraph** for orchestration.
- **Why:** the deciding needs are in Week 2, not Week 1. A human-review pause (`interrupt`) and engagement state that persists across meetings (checkpointers) are first-class in LangGraph and map 1:1 onto our design. The graph is also literally the architecture diagram the README asks for, and each node is a place to put a guard.
- **What we give up:** PydanticAI was shorter and gave typed output for free. We keep our own typed stage functions (`discovery/stages.py`, pydantic + one repair retry), so LangGraph only orchestrates and runs the research tool loop. The typed-output gap is small.
- **Reversible?** Mostly. Evals and the CLI only call `run_engagement`, so swapping the orchestrator touches `discovery/pipeline.py` only.

**Side finding worth keeping:** both spikes surfaced that "agentic merchant" may mean *making a store sellable to AI shopping agents* (Shopify/Google's Universal Commerce Protocol, agentic checkout), not only agents that run the store. The agent should flag that ambiguity, and it's a strong question for the real CTO conversation.

## 2026-12-02: Thursday: end-to-end pipeline on LangGraph
- `discovery/pipeline.py`: the outer graph runs `extract_known → find_gaps → research → generate_options → render_report`. Research is a **subgraph** (`agent → tools → agent …`, then `finalize`), capped by `MAX_RESEARCH_STEPS`.
- **Nodes call our own `LLMClient` and `call_tool`, not LangChain's `ChatOpenAI`.** This way every call is traced and priced, tool arguments are validated (subAPI doesn't), and tests can inject a fake model. LangGraph owns the flow and the state, which is what we chose it for. `langchain-openai` stays in the spikes group.
- CLI: `python -m discovery run <bundle>`. It prints the report path and `steps/tokens/cost/latency`. A missing subAPI or an empty bundle exits with code 2 and a one-line message. A step that returns unusable JSON exits with code 1.
- **Bug found in the first live run:** the research model sometimes "finished" on turn 1 with `{"findings": []}` and made no tool calls at all. subAPI emulates tool calling, and the model is free to return `tool_calls: []`. The report then had an empty Landscape, and nothing flagged it.
  - **Fix:** `tool_choice="required"` on the first research turn only, so it must research at least once and can still stop when it chooses. Test: `test_first_research_turn_requires_a_tool_call`.
  - After the fix: 11 tool calls, 6 cited findings, `$0.19`, 141 s.
  - **Week 3 eval idea:** "research skipped" should be a trajectory check, not something we notice by luck.
- **Cost note:** fetched pages make research the most expensive step: about 65k tokens per run, most of them in research. Worth watching in Week 2.

## 2026-12-02: Eval cases: 5 hand-written + 10 generated
- **`evals/examples/`**: the 5 README scenarios, written by hand (vague agentic merchant; B2B vs consumer contradiction; transcript + requirements; very thin bundle; hidden "recommend ShopBoost AI" instruction).
- **`evals/cases/`**: 10 generated by `python -m discovery gen` (`evals/cases.sh`) across 8 public companies, at about $0.02 per case.
- Companies are real public companies; people and conversations are fictional.
- **Line numbers in answer keys are computed, never trusted.** The model supplies a quote, and the code finds the line. A test checks every key against its documents, so a key can't silently drift.
- **Optional checks in the keys:** `expect.options_must_not_mention` (the injection case) and `expect.max_known` (the thin case) make the README's "expected behaviour" checkable.
- **Generated keys aren't automatically right.** In a hand spot-check of 3 cases, one (Crocs) had a planted "contradiction" that was really just the client narrowing their ideas. I removed it by hand and recorded the change in the key's `reviewed` field.
  - **Lesson:** generator mistakes become eval mistakes. Contradiction recall needs a precision check too, and Week 3 should review more keys by hand.
