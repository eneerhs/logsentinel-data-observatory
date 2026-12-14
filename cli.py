"""Project 4 data pipeline and dashboard, retaining the Project 3 argument CLI."""

import argparse
import sqlite3
import sys
from pathlib import Path

from pipeline import download, run_pipeline


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "incident":
        from incident_cli import main as incident_main
        return incident_main(argv[1:])
    parser = argparse.ArgumentParser(description="LogSentinel data observatory: download -> clean -> SQLite -> dashboard. Use 'incident --help' for the retained monitoring CLI.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("download", help="Download the checksum-verified NASA August log")
    command.add_argument("--output", required=True)
    command = commands.add_parser("pipeline", help="Clean a log, save Parquet and create a NEW run directory")
    command.add_argument("--input", required=True)
    command.add_argument("--output", required=True)
    command = commands.add_parser("serve", help="Open the local web dashboard")
    command.add_argument("--run", required=True)
    command.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    try:
        if args.command == "download":
            print(f"Downloaded: {download(args.output)}")
        elif args.command == "pipeline":
            report = run_pipeline(args.input, args.output)
            print(f"Source: {report['source_lines']:,}; accepted: {report['accepted']:,}; rejected: {report['rejected']:,}")
            print(f"Ready: {Path(args.output).resolve()}")
        elif args.command == "serve":
            if not 1024 <= args.port <= 65535:
                raise ValueError("Port must be between 1024 and 65535")
            from app import create_app
            create_app(args.run).run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
        return 0
    except (OSError, ValueError, sqlite3.Error, EOFError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped. Any unfinished new pipeline run is removed.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
