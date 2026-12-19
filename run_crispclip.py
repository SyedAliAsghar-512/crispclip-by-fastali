"""Entry point for running from source and for PyInstaller builds."""

import multiprocessing
import sys

from crispclip.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
