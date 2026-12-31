"""Private, replaceable diagnostic results. No source text, paths or titles on disk."""

import hashlib
import json
import tempfile
from pathlib import Path

from archive_desk.core import desk


def key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class ScanCache:
    """Publish only complete scans. A failed write must not change the archive."""

    def __init__(self, db, kind, full):
        database = db.execute("PRAGMA database_list").fetchone()[2]
        self.path = desk.SUPPORT / ("scan-" + key(database, kind, 1) + ".json")
        self.persist = bool(database) and desk.SUPPORT.is_dir()
        self.full = full
        self.old = {}
        self.current = {}
        self.reused = 0
        if self.persist and not full and not self.path.is_symlink():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.old = data
            except (OSError, ValueError):
                pass

    def get(self, version, compute):
        if version in self.old:
            self.reused += 1
            value = self.old[version]
        else:
            value = compute()
        self.current[version] = value
        return value

    def finish(self):
        if self.persist and (self.full or self.current != self.old):
            try:
                with tempfile.NamedTemporaryFile(
                    dir=self.path.parent, delete=False
                ) as file:
                    tmp = Path(file.name)
                    file.write(json.dumps(self.current).encode())
                try:
                    tmp.replace(self.path)
                finally:
                    tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return {"checked": len(self.current) - self.reused, "reused": self.reused}
