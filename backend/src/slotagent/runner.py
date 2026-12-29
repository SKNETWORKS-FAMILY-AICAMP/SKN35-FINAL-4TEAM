"""Runner CLI entry point: login, doctor, run and opt-in customer CLI pilot."""

import argparse
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(prog="python -m slotagent.runner", description=__doc__)
    parser.add_argument("command", choices=("login", "doctor", "run", "cli"))
    args = parser.parse_args(argv[:1])
    if args.command == "login":
        from slotagent.runner_login import main as command
    elif args.command == "doctor":
        from slotagent.runner_doctor import main as command
    elif args.command == "run":
        from slotagent.runner_run import main as command
    else:
        from slotagent.runner_cli import main as command
    return command(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
