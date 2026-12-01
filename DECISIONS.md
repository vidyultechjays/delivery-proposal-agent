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
