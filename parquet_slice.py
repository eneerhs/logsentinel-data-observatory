"""Bonus: independent column projection and predicate-filtered Parquet reader."""

import argparse
import sys
from datetime import date

import pandas as pd


def select_requests(path, start, end):
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    if start > end:
        raise ValueError("Start date must be on or before end date")
    return pd.read_parquet(path, engine="pyarrow", columns=["day_utc", "status", "bytes"],
                           filters=[("day_utc", ">=", start.isoformat()), ("day_utc", "<=", end.isoformat())])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    args = parser.parse_args(argv)
    try:
        frame = select_requests(args.input, args.start, args.end)
        print(f"Selected {len(frame):,} rows and {len(frame.columns)} columns.")
        print(frame.groupby("status").size().to_string())
        return 0
    except (OSError, ValueError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
