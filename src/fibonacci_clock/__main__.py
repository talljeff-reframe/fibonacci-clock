"""Command-line entry point shared by console and module execution."""

import argparse
import sys


def main() -> int:
    """Parse launch arguments and report the application scaffold's status."""
    parser = argparse.ArgumentParser(
        prog="fibonacci-clock",
        description="Display a Fibonacci clock on the desktop.",
    )
    parser.parse_args()
    # Replace this diagnostic with application assembly during implementation.
    print("The clock GUI has not been implemented yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
