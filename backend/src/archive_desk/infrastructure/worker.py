"""Install a standalone scheduled worker without depending on the source checkout."""

import tempfile
from pathlib import Path
from zipfile import ZipFile


def build_worker(package: Path, target: Path):
    """Keep the scheduled filename stable and atomically replace all Python dependencies."""
    if not (package / "core/desk.py").is_file():
        raise ValueError("缺少同步程序")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        with ZipFile(staged, "w") as worker:
            worker.writestr(
                "__main__.py",
                "from archive_desk.cli.commands import scheduled\nscheduled()\n",
            )
            for file in sorted(package.rglob("*.py")):
                worker.write(file, file.relative_to(package.parent))
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)
