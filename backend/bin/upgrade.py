"""Stable plugin entry point for source checkouts and offline installations."""

import _runtime  # noqa: F401
from archive_desk.infrastructure.upgrade import check

if __name__ == "__main__":
    print(check(manual=True) or "暂时无法检查更新")
