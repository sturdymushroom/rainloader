"""rainloader — convert Rainmeter skins (.ini) into Übersicht .jsx widgets."""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback

from .colors import to_css  # re-export convenience
from .converter import convert
from .parser import RainmeterParseError, load_file, parse_ini

__version__ = "0.1.0"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_PARSE = 1


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", help="show full error traces")
    common.add_argument("-q", "--quiet", action="store_true", help="errors only, no progress output")
    common.add_argument("--json", action="store_true", help="machine-readable JSON output")
    common.add_argument("--no-color", action="store_true", help="disable colored output")
    p = argparse.ArgumentParser(
        prog="rainloader",
        description="Convert Rainmeter skins (.ini) into Übersicht .jsx widgets.",
        epilog="examples:\n"
               "  rainloader convert skin.ini                  # convert a skin\n"
               "  rainloader convert skin.ini --out ~/widgets  # write <Skin>.jsx into a directory\n"
               "  rainloader convert skin.ini --json | jq .    # machine-readable result\n"
               "  rainloader convert skin.ini --dry-run        # preview, write nothing\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    p.add_argument("--version", action="version", version=f"rainloader {__version__}")
    sub = p.add_subparsers(dest="command", required=False)

    conv = sub.add_parser("convert", help="convert a Rainmeter skin to an Übersicht widget", parents=[common])
    conv.add_argument("skin", help="path to the .ini skin file (use - to read stdin)")
    conv.add_argument(
        "-o",
        "--output",
        metavar="DIR_OR_FILE",
        help="write the .jsx here: a DIRECTORY receives <SkinName>.jsx (created if "
        "missing); a path ending in .jsx or an existing file is used directly "
        "(default: stdout)",
    )
    conv.add_argument("--name", help="widget name for the generated file (default: skin filename)")
    conv.add_argument("--dry-run", action="store_true", help="show what would be written; change nothing")
    conv.add_argument("--force", action="store_true", help="overwrite an existing output file without asking")
    conv.add_argument(
        "--strict",
        action="store_true",
        help="treat stray non-key lines in the skin as fatal errors instead of warnings",
    )
    conv.add_argument("--list-skins", action="store_true", help="(hint helper) list .ini files next to SKIN")

    sub.add_parser("init", help="print instructions for wiring the widget into Übersicht")

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "convert":
            return _cmd_convert(args)
        if args.command == "init":
            print(
                "To install a converted widget:\n"
                "  1. Save the .jsx into ~/Library/Application Support/Übersicht/widgets/\n"
                "  2. Übersicht reloads widgets automatically. If not, run `killall Übersicht`."
            )
            return EXIT_OK
        print(_build_parser().format_help())
        return EXIT_OK
    except RainmeterParseError as e:
        tb = traceback.format_exc() if args.verbose else None
        return _fail(str(e), exit_code=EXIT_PARSE, args=args, trace=tb)


def _cmd_convert(args: argparse.Namespace) -> int:
    # --list-skins: show .ini files next to SKIN (or in cwd) and exit.
    if args.list_skins:
        directory = os.path.dirname(args.skin or ".") or "."
        try:
            names = sorted(
                f for f in os.listdir(directory)
                if f.lower().endswith(".ini") and os.path.isfile(os.path.join(directory, f))
            )
        except OSError as e:
            return _fail(
                f"could not list skins in {directory} ({e}).\n"
                "Fix: check the directory exists and is readable.",
                exit_code=EXIT_USAGE,
                args=args,
            )
        if args.json:
            print(json.dumps({"directory": directory, "skins": names}))
        else:
            for n in names:
                print(os.path.join(directory, n))
            if not names and not args.quiet:
                print(f"no .ini files found in {directory}.", file=sys.stderr)
        return EXIT_OK

    # Read skin
    stdin_mode = args.skin == "-"
    if stdin_mode:
        skin = parse_ini(sys.stdin.read(), source="stdin", strict=args.strict)
    else:
        if not args.skin.lower().endswith(".ini"):
            print(f"warning: {args.skin} is not a .ini file; attempting to parse it anyway.")
        skin = load_file(args.skin, strict=args.strict)

    widget_name = args.name or os.path.splitext(
        os.path.basename("widget" if stdin_mode else args.skin)
    )[0] or "widget"
    if not widget_name.endswith(".jsx"):
        widget_name += ".jsx"

    # -o semantics: a DIRECTORY (or a non-.jsx path that isn't an existing file)
    # receives <SkinName>.jsx; an existing file or *.jsx path is written directly.
    output_path: str | None = None
    output_dir: str | None = None
    if args.output:
        out = args.output
        if os.path.isfile(out) or out.lower().endswith(".jsx"):
            output_path = out
        else:
            output_dir = out
            output_path = os.path.join(out, widget_name)

    result = convert(skin, widget_name)

    # Guard the output path before emitting anything, even in --json mode.
    output_blockers = None
    if output_path and os.path.exists(output_path) and not args.force:
        output_blockers = (
            f"{output_path} already exists.\n"
            f"Fix: re-run with --force to overwrite, or pass a different --output path."
        )
    if output_blockers:
        if args.json:
            print(json.dumps({"error": output_blockers, "exit_code": EXIT_USAGE}))
        else:
            print(f"error: {output_blockers}", file=sys.stderr)
        return EXIT_USAGE

    payload = {
        "widget": widget_name,
        "warnings": result.warnings,
        "state_keys": result.state_keys,
        "output": output_path,
        "dry_run": bool(args.dry_run),
    }

    if args.json:
        payload["jsx"] = result.jsx
        print(json.dumps(payload, ensure_ascii=False))
    else:
        for w in result.warnings:
            print(f"warning: {w}", file=sys.stderr)

    if args.dry_run:
        if not args.json and not args.quiet:
            print("dry run: no files written. Re-run without --dry-run to write.", file=sys.stderr)
        return EXIT_OK

    if output_path:
        try:
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.jsx)
        except OSError as e:
            return _fail(
                f"could not write {output_path} ({e}).\n"
                f"Fix: check the directory exists and is writable: `mkdir -p {os.path.dirname(output_path) or '.'}`",
                exit_code=EXIT_USAGE,
                args=args,
                trace=traceback.format_exc() if args.verbose else None,
            )
        if not args.json and not args.quiet:
            print(f"wrote {output_path}", file=sys.stderr)
    elif not args.json:
        sys.stdout.write(result.jsx)
    return EXIT_OK


def _fail(message: str, exit_code: int, args: argparse.Namespace, trace: str | None = None) -> int:
    if args.json:
        payload: dict = {"error": message, "exit_code": exit_code}
        if trace:
            payload["trace"] = trace
        print(json.dumps(payload))
        return exit_code
    if trace:
        print(trace, file=sys.stderr)
    print(message, file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
