"""Command line: `python -m discovery run <bundle_dir>`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from discovery.config import load_settings
from discovery.documents import BundleError
from discovery.llm import ModelUnavailable
from discovery.stages import StageError


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles: never crash on a non-ASCII character
        stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="python -m discovery")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the agent on a bundle folder (with a docs/ subfolder)")
    run.add_argument("bundle_dir", type=Path)
    gen = sub.add_parser("gen", help="generate a synthetic eval case (documents + answer key)")
    gen.add_argument("--company", required=True, help="a real public company that is not a Techjays client")
    gen.add_argument("--scenario", required=True)
    gen.add_argument("--seed", type=int, default=1)
    gen.add_argument("--out", type=Path, default=Path("evals/cases"))
    args = parser.parse_args(argv)
    if args.command == "gen":
        return _gen(args)

    from discovery.pipeline import run_engagement  # keep `--help` fast
    try:
        result = run_engagement(args.bundle_dir, load_settings())
    except (ModelUnavailable, BundleError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except StageError as e:
        print(f"error: a step failed: {e}", file=sys.stderr)
        return 1
    print(result.report_path)
    print(f"steps={result.steps} tokens={result.total_tokens} cost=${result.cost_usd:.4f} "
          f"latency={result.latency_ms / 1000:.1f}s")
    return 0


def _gen(args) -> int:
    import time

    from discovery.llm import LLMClient
    from discovery.trace import Tracer, load_pricing
    from evals.generate import GenerationError, make_bundle

    settings = load_settings()
    tracer = Tracer(Path(settings.runs_dir) / f"gen-{time.strftime('%Y%m%d-%H%M%S')}", load_pricing())
    try:
        case = make_bundle(args.company, args.scenario, args.seed, LLMClient(settings, tracer), args.out)
    except ModelUnavailable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except GenerationError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    t = tracer.totals()
    print(case)
    print(f"tokens={t['tokens_in'] + t['tokens_out']} cost=${t['cost_usd']:.4f}")
    return 0
