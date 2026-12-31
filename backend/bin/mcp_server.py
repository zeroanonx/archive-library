"""Stable plugin entry point for source checkouts and offline installations."""

import _runtime  # noqa: F401
from archive_desk.mcp.mcp_server import main

if __name__ == "__main__":
    main()
