import sys

if sys.version_info < (3, 11):
    raise SystemExit("HarnessDNA needs Python 3.11 or newer; this is Python " + sys.version.split()[0] + ".")

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
