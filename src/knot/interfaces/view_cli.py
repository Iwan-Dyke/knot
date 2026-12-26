"""Dispatch HTML exports. Only the local app can launch a browser."""

from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog='knot export', add_help=False, allow_abbrev=False)
    parser.add_argument('--legacy', action='store_true')
    parser.add_argument('--open', action='store_true', help=argparse.SUPPRESS)
    args, remaining = parser.parse_known_args(argv)
    if args.open:
        parser.exit(
            2, 'Use knot serve to open the app or knot export without --open to save a file.\n'
        )
    if args.legacy:
        from knot.presentation.visualise import main as export
    else:
        from knot.presentation.library import main as export
    export(remaining)


if __name__ == '__main__':
    main()
