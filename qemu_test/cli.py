import argparse
import json
from pathlib import Path

from .profiles import profile, profiles
from .session import open_guest


def main(argv=None):
    parser = argparse.ArgumentParser(prog="qemu-test")
    parser.add_argument(
        "--config", type=Path, help="guest inventory (or QEMU_TEST_CONFIG)"
    )
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="list configured profiles without starting guests")
    for action in ("start", "status", "stop"):
        commands.add_parser(
            action, help=f"{action} a configured persistent container"
        ).add_argument("guest")
    run = commands.add_parser("run", help="upload, verify and run a guest executable")
    run.add_argument("--timeout", type=int, default=90)
    run.add_argument("--sudo", action="store_true")
    run.add_argument(
        "--shutdown", action="store_true", help="stop an attached guest after the run"
    )
    run.add_argument("--results", type=Path)
    run.add_argument("guest")
    run.add_argument("binary", type=Path)
    run.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.action == "list":
        for name, item in profiles(args.config).items():
            print(name, item.backend)
        return 0
    target = profile(args.guest, args.config)
    if args.action != "run":
        print(json.dumps(target.power(args.action)))
        return 0
    with open_guest(target, results=args.results, shutdown=args.shutdown) as guest:
        print(guest.work, flush=True)
        result = guest.run_binary(
            args.binary, args.arguments, args.timeout, sudo=args.sudo
        )
        (guest.work / "result.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(result["output"])
        return result["exitcode"]


if __name__ == "__main__":
    raise SystemExit(main())
