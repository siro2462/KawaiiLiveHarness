"""Explicit-path CLI for reference compilation, speech handoff and review."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sqlite3
import sys

from v5.memory_db.normalize import strict_json_loads

from . import session
from .plan import compile_reference, from_surface
from .report import render_comparison


def read(path):
    return strict_json_loads(Path(path).read_text(encoding="utf-8-sig"))


def emit(obj, path=None):
    text = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path is None:
        print(text, end="")
    else:
        with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    compile_cmd = subs.add_parser("compile-reference")
    compile_cmd.add_argument("memory")
    compile_cmd.add_argument("reference")
    compile_cmd.add_argument("output")
    surface_cmd = subs.add_parser("from-surface")
    surface_cmd.add_argument("surface")
    surface_cmd.add_argument("episode")
    surface_cmd.add_argument("output")
    report = subs.add_parser("compare")
    report.add_argument("manifest")
    report.add_argument("output")
    init = subs.add_parser("init")
    init.add_argument("plan")
    init.add_argument("session")
    for command in ("request", "result", "audit-history"):
        command_parser = subs.add_parser(command)
        command_parser.add_argument("session")
        command_parser.add_argument("--output")
    submit = subs.add_parser("submit")
    submit.add_argument("session")
    submit.add_argument("reply")
    event = subs.add_parser("record-event", help="Attach an external input after a committed utterance")
    event.add_argument("session")
    event.add_argument("event")
    run = subs.add_parser("advance", help="Run one explicitly selected local JSON worker")
    run.add_argument("session")
    run.add_argument("--timeout", type=float, default=120)
    run.add_argument("worker", nargs=argparse.REMAINDER, help="-- worker executable and arguments")
    args = parser.parse_args(argv)
    if args.command == "compile-reference":
        emit(compile_reference(read(args.memory), read(args.reference)), args.output)
    elif args.command == "from-surface":
        emit(from_surface(read(args.surface), args.episode), args.output)
    elif args.command == "compare":
        emit(render_comparison(read(args.manifest), Path(args.manifest).parent, args.output))
    elif args.command == "init":
        session.init(args.session, read(args.plan))
    elif args.command == "request":
        emit(session.request(args.session), args.output)
    elif args.command == "submit":
        emit(session.submit(args.session, read(args.reply)))
    elif args.command == "result":
        emit(session.result(args.session), args.output)
    elif args.command == "record-event":
        emit(session.record_event(args.session, read(args.event)))
    elif args.command == "audit-history":
        emit(session.audit_history(args.session), args.output)
    else:
        worker = args.worker[1:] if args.worker[:1] == ["--"] else args.worker
        if not worker or not math.isfinite(args.timeout) or args.timeout <= 0:
            parser.error("advance requires a local command and a positive, finite timeout")
        packet = session.request(args.session)
        if packet is None:
            emit({"complete": True})
            return
        command = subprocess.run(worker, input=json.dumps(packet, ensure_ascii=False).encode("utf-8"),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 timeout=args.timeout, check=False)
        if command.returncode:
            raise ValueError(f"Speech worker exited with status {command.returncode}")
        reply = strict_json_loads(command.stdout.decode("utf-8-sig"))
        emit(session.submit(args.session, reply))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
