"""Load-test the deployed ingest and decision path.

The command refuses to report throughput or latency unless ``--api-url`` is
set and the requests actually run. A local unit-test duration is not a
substitute for this measurement.
"""

import argparse
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile. ``fraction`` is between 0 and 1."""
    if not values:
        raise ValueError("no latency samples")
    if not 0 <= fraction <= 1:
        raise ValueError("fraction must be between 0 and 1")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summarize(latencies_ms: list[float], elapsed_seconds: float) -> dict[str, float]:
    return {
        "requests": float(len(latencies_ms)),
        "throughput_per_second": len(latencies_ms) / elapsed_seconds,
        "p50_ms": percentile(latencies_ms, 0.50),
        "p95_ms": percentile(latencies_ms, 0.95),
        "p99_ms": percentile(latencies_ms, 0.99),
        "mean_ms": statistics.fmean(latencies_ms),
    }


def post_event(api_url: str, api_key: str, payload: dict[str, Any]) -> float:
    request = urllib.request.Request(
        api_url.rstrip("/") + "/events",
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json", "x-api-key": api_key},
        method="POST",
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()
    return (time.perf_counter() - started) * 1000


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load-test a deployed POST /events endpoint.")
    parser.add_argument("--api-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--events", type=Path, default=None, help="NDJSON file of ingest bodies.")
    args = parser.parse_args(argv)
    if not args.api_url or not args.api_key or args.events is None:
        print(
            "Load test not run. Pass --api-url, --api-key, and --events for the deployed API. "
            "No throughput or latency percentile is available.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    payloads = [
        json.loads(line)
        for line in args.events.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    latencies: list[float] = []
    started = time.perf_counter()
    for payload in payloads:
        latencies.append(post_event(args.api_url, args.api_key, payload))
    summary = summarize(latencies, time.perf_counter() - started)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
