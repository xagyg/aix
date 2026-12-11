"""``python -m aix``: the AIX command line. See :mod:`aix.shell.cli`."""

import sys

from .shell.cli import main

if __name__ == "__main__":
    sys.exit(main())
