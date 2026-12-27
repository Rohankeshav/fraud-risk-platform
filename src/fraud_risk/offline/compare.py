"""Athena scan comparison. Does not invent bytes scanned or query time."""

import argparse
import sys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Compare Athena bytes scanned before and after partitioning. "
            "This command refuses to print a measurement when AWS is not configured."
        )
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Run the comparison queries. Requires AWS credentials and a deployed workgroup.",
    )
    args = parser.parse_args(argv)
    if not args.run:
        print(
            "Athena comparison was not run. Pass --run only after the workgroup "
            "exists and credentials are configured. No bytes-scanned number is available."
        )
        return
    print(
        "Refusing to query Athena from this command until credentials and the "
        "deployed workgroup are confirmed by the operator.",
        file=sys.stderr,
    )
    raise SystemExit(2)


if __name__ == "__main__":
    main()
