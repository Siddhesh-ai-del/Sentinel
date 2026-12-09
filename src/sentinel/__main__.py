"""Allow ``python -m sentinel`` to run the command-line interface."""

from sentinel.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
