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
    args = parser.parse_args(argv)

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
