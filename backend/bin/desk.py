"""Stable plugin entry point for source checkouts and offline installations."""

import _runtime  # noqa: F401
from archive_desk.cli.commands import main

if __name__ == "__main__":
    main()
