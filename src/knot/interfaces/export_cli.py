"""Select the offline Library or graph-only HTML exporter."""

from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog='knot export', add_help=False, allow_abbrev=False)
    parser.add_argument('--legacy', action='store_true')
    args, remaining = parser.parse_known_args(argv)
    if args.legacy:
        from knot.presentation.visualise import main as export
    else:
        from knot.presentation.library import main as export
    export(remaining)


if __name__ == '__main__':
    main()
