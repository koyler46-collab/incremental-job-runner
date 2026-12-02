import argparse
import json
import sys
from pathlib import Path

from .runner import run_workflow


def main():
    parser = argparse.ArgumentParser(description="Run a dependency graph with cached results")
    parser.add_argument("workflow", type=Path, help="Path to the JSON workflow")
    parser.add_argument("--cache", type=Path, help="Cache directory (defaults to .jobcache beside the workflow)")
    args = parser.parse_args()
    cache = args.cache if args.cache is not None else args.workflow.resolve().parent / ".jobcache"
    try:
        results = run_workflow(args.workflow, cache)
    except (OSError, ValueError) as error:
        print(f"jobrunner: {error}", file=sys.stderr)
        return 2
    print(json.dumps(results, indent=2))
    return int(any(item["status"] in {"failed", "blocked"} for item in results.values()))


if __name__ == "__main__":
    sys.exit(main())
