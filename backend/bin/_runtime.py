"""An offline plugin carries its own package. A checkout uses backend/src."""

import sys
from pathlib import Path

scripts = Path(__file__).resolve().parent
if scripts.name == "bin":
    sys.path.insert(0, str(scripts.parent / "src"))
elif not (scripts / "archive_desk").is_dir():
    raise ImportError("缺少 Archive Desk 后端，请安装完整插件包")
