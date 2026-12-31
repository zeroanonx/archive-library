"""Install a published Archive Desk release from the fixed upstream repository."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from contextlib import ExitStack
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from archive_desk.core import desk
from archive_desk.infrastructure import desktop
from archive_desk.infrastructure.bundle import PLUGIN, SKILL, archive_name, assemble
from archive_desk.infrastructure.worker import build_worker
from archive_desk.paths import BIN
from archive_desk.paths import SKILL as ACTIVE_SKILL

UPSTREAM = "https://github.com/zeroanonx/archive-library.git"
RELEASE = "https://api.github.com/repos/zeroanonx/archive-library/releases/latest"


class NoRelease(ValueError):
    """GitHub 暂无正式版时保留当前安装。"""


_cached_release = None


def release_info(timeout=15):
    global _cached_release
    cached = _cached_release
    headers = {"If-None-Match": cached[0]} if cached else {}
    etag = None
    # macOS 自带 curl 使用系统 TLS 配置，独立安装的 Python 可能无法连接 GitHub。
    if sys.platform == "darwin":
        result = subprocess.run(
            [
                "/usr/bin/curl",
                "--disable",
                "--silent",
                "--show-error",
                "--proto",
                "=https",
                "--max-time",
                str(timeout),
                *(["--header", "If-None-Match: " + cached[0]] if cached else []),
                "--write-out",
                "\n%header{etag}\n%{http_code}",
                RELEASE,
            ],
            capture_output=True,
            check=False,
            timeout=timeout + 1,
        )
        body, _, code = result.stdout.rpartition(b"\n")
        if b"\n" in body:
            body, _, raw = body.rpartition(b"\n")
        else:
            raw = b""
        etag = raw.decode("ascii", "ignore")
        if code == b"304" and cached:
            return cached[1]
        if code == b"404":
            raise NoRelease("暂未找到 GitHub 正式发布版，已保留当前版本")
        if result.returncode or code != b"200":
            raise ValueError("无法检查 GitHub 正式版，请检查网络或稍后再试")
        release = json.loads(body)
    else:
        try:
            with urlopen(
                Request(RELEASE, headers=headers), timeout=timeout
            ) as response:
                etag = response.headers.get("ETag")
                release = json.load(response)
        except HTTPError as exc:
            if exc.code == 304 and cached:
                return cached[1]
            if exc.code == 404:
                raise NoRelease("暂未找到 GitHub 正式发布版，已保留当前版本") from exc
            raise ValueError(f"无法检查 GitHub 发布版（HTTP {exc.code}）") from exc
    tag = release["tag_name"]
    if (
        release["draft"]
        or release["prerelease"]
        or not re.fullmatch(r"v?\d+\.\d+\.\d+", tag)
    ):
        raise ValueError("发布标签无效，需正式版本 v主版本.次版本.修订号")
    if etag and re.fullmatch(r'(?:W/)?"[a-zA-Z0-9._-]+"', etag):
        _cached_release = (etag, release)
    return release


def latest(timeout=15):
    return release_info(timeout)["tag_name"]


def run(folder, *args):
    if desktop.WINDOWS and args[0] == "pnpm":
        binary = shutil.which("pnpm.cmd") or shutil.which("pnpm.exe")
        if not binary:
            raise ValueError("请先安装 pnpm 并加入 PATH")
        args = (binary, *args[1:])
    try:
        return subprocess.run(
            args,
            cwd=folder,
            check=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=300,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        ).stdout.strip()
    except subprocess.SubprocessError as exc:
        raise ValueError(
            f"{args[0]} {args[1]} 失败，请检查网络、安装环境和分支状态"
        ) from exc


def clean(repo):
    if (
        not (repo / ".git").exists()
        or run(repo, "git", "branch", "--show-current") != "main"
    ):
        raise ValueError("仅支持从本地 archive-library 仓库的 main 分支更新")
    if run(repo, "git", "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(
            "本地仓库有未提交的改动，已停止更新。请先提交或暂存到 git stash。"
        )
    if run(repo, "git", "remote", "get-url", "origin") != UPSTREAM:
        raise ValueError("本地仓库来源与 Archive Desk 官方仓库不一致")
    return run(repo, "git", "rev-parse", "HEAD")


def version(plugin):
    data = json.loads(
        (plugin / ".codex-plugin/plugin.json").read_text(encoding="utf-8")
    )
    if data["name"] != "archive-desk" or not re.fullmatch(
        r"\d+\.\d+\.\d+", data["version"]
    ):
        raise ValueError("插件清单不匹配")
    return data["version"]


def installed_version(skill):
    plugin = skill.parent.parent
    if skill == plugin / SKILL and (plugin / ".codex-plugin/plugin.json").is_file():
        return version(plugin)
    manifest = skill / "plugin.json"
    return (
        json.loads(manifest.read_text(encoding="utf-8"))["version"]
        if manifest.is_file()
        else "1.4.0"
    )


def version_status(current, target):
    if tuple(map(int, current.split("."))) > tuple(map(int, target.split("."))):
        return f"本地版本 v{current} 高于最新正式版 v{target}，无需更新。"
    return f"已是最新版本 v{current}。"


def check(*, manual=False):
    """Read public release metadata only. Never send the task, path or query."""
    try:
        current = installed_version(ACTIVE_SKILL)
        target = latest(timeout=10).removeprefix("v")
        if tuple(map(int, target.split("."))) > tuple(map(int, current.split("."))):
            return f"Archive Desk 有新版 v{target}（当前 v{current}），可运行 archive-desk update 更新。"
        return version_status(current, target) if manual else ""
    except NoRelease:
        return "暂无正式版。" if manual else ""
    except (
        OSError,
        HTTPException,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
    ):
        return None


def install(repo):
    before = clean(repo)
    current = version(repo / PLUGIN)
    tag = latest()
    target = tag.removeprefix("v")
    if tuple(map(int, target.split("."))) <= tuple(map(int, current.split("."))):
        return version_status(current, target)
    run(repo, "git", "fetch", "--no-tags", UPSTREAM, "refs/tags/" + tag)
    commit = run(repo, "git", "rev-parse", "FETCH_HEAD^{commit}")
    run(repo, "git", "merge-base", "--is-ancestor", before, commit)
    cache = desk.ROOT / "plugins/cache/archive-library/archive-desk"
    # 在独立检出目录构建，下载或构建失败不会改动当前运行的代码。
    with tempfile.TemporaryDirectory(dir=repo.parent) as tmp:
        checkout = Path(tmp).resolve() / "release"
        run(repo, "git", "clone", "--no-checkout", "--local", str(repo), str(checkout))
        run(checkout, "git", "checkout", "--detach", commit)
        plugin = checkout / PLUGIN
        if version(plugin) != target:
            raise ValueError("发布标签与插件清单版本不一致")
        web = checkout / "frontend"
        package = checkout / "backend/src/archive_desk"
        scripts = checkout / "backend/bin"
        run(web, "pnpm", "install", "--frozen-lockfile")
        run(web, "pnpm", "build")
        out = web / "out"
        if (
            not (out / "index.html").is_file()
            or not (out / "404.html").is_file()
            or not (scripts / "archive-desk").is_file()
            or not (package / "core/desk.py").is_file()
        ):
            raise ValueError("发布版缺少网页或启动程序")
        if before != clean(repo):
            raise ValueError("构建期间本地分支已变更，请重试")
        with tempfile.TemporaryDirectory(dir=cache if cache.is_dir() else tmp) as stage:
            staged = Path(stage) / "plugin"
            if cache.is_dir():
                if (cache / target).exists():
                    raise ValueError("目标版本缓存已存在，已停止更新以避免覆盖")
                assemble(checkout, staged)
            if before != clean(repo):
                raise ValueError("本地分支已变更，请重试")
            run(repo, "git", "merge", "--ff-only", commit)
            try:
                live = repo / "frontend/out"
                # 先安装带哈希的静态资源，最后切换入口，旧标签页仍可访问旧资源。
                shutil.copytree(
                    out / "_next/static", live / "_next/static", dirs_exist_ok=True
                )
                if (out / "workspace").is_dir():
                    shutil.copytree(
                        out / "workspace", live / "workspace", dirs_exist_ok=True
                    )
                (out / "404.html").replace(live / "404.html")
                (out / "index.html").replace(live / "index.html")
                if cache.is_dir():
                    staged.rename(cache / target)
                if (desk.SUPPORT / "sync.py").is_file():
                    build_worker(package, desk.SUPPORT / "sync.py")
            except OSError as exc:
                raise ValueError(
                    f"源码已更新到 {tag}，安装未完成，请检查网页、插件缓存和同步脚本。{exc}"
                ) from exc
    return f"已更新至 v{target}。请运行 archive-desk close 和 archive-desk open，重启 Codex 后加载插件。"


def repository():
    # 插件缓存没有 Git 元数据，使用已安装专属命令指向的开发仓库。
    candidates = [BIN]
    if desktop.WINDOWS:
        launcher = shutil.which("archive-desk.cmd")
        if launcher:
            candidates.append(Path(launcher).resolve().parent)
    else:
        launcher = Path.home() / ".local/bin/archive-desk"
        if launcher.is_symlink():
            candidates.append(launcher.resolve().parent)
    for folder in candidates:
        if folder.name == "bin" and folder.parent.name == "backend":
            repo = folder.parent.parent
            if (repo / ".git").exists() and (
                repo / PLUGIN / SKILL / "SKILL.md"
            ).is_file():
                return repo
    return None


def download(url, path):
    """只下载固定上游的发布资源，macOS 沿用系统 TLS。"""
    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                [
                    "/usr/bin/curl",
                    "--disable",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--proto",
                    "=https",
                    "--max-time",
                    "120",
                    "--output",
                    str(path),
                    "--write-out",
                    "%{http_code}",
                    url,
                ],
                capture_output=True,
                timeout=125,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("下载正式版超时，请稍后重试") from exc
        if result.returncode or result.stdout != b"200":
            raise ValueError("下载正式版失败，请检查网络或稍后重试")
    else:
        with urlopen(url, timeout=120) as response, path.open("wb") as out:
            shutil.copyfileobj(response, out)


def extract_package(archive, checkout):
    # 只接收官方插件目录和随包文档，不把安装包中的路径直接用作本机目标。
    try:
        with zipfile.ZipFile(archive) as package:
            for item in package.infolist():
                if item.is_dir():
                    continue
                parts = item.filename.split("/")
                if any(
                    part in ("", ".", "..") or "\\" in part or ":" in part
                    for part in parts
                ):
                    raise ValueError("安装包包含无效路径")
                if parts[0].startswith("archive-library-"):
                    parts = parts[1:]
                rel = Path(*parts)
                if (
                    not any(
                        rel.is_relative_to(prefix)
                        for prefix in (
                            PLUGIN,
                            "frontend",
                            "backend/bin",
                            "backend/src/archive_desk",
                        )
                    )
                    and str(rel) not in DOCS
                ):
                    continue
                target = checkout / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with package.open(item) as src, target.open("xb") as out:
                    shutil.copyfileobj(src, out)
    except zipfile.BadZipFile as exc:
        raise ValueError("安装包损坏，未修改当前安装") from exc


DOCS = ("ARCHITECTURE.md", "README.md", "INSTALL.md", "CHANGELOG.md", "LICENSE")


def replace_files(files):
    """每个文件在目标目录内原子替换，后续失败时逆序恢复已写入的文件。"""
    saved = []
    with ExitStack() as stack:
        try:
            for src, dest in files:
                if dest.is_symlink() or dest.resolve() != dest:
                    raise ValueError("安装路径含符号链接，已停止更新")
                dest.parent.mkdir(parents=True, exist_ok=True)
                folder = Path(
                    stack.enter_context(tempfile.TemporaryDirectory(dir=dest.parent))
                )
                new = folder / "new"
                shutil.copy2(src, new)
                old = None
                if dest.exists():
                    old = folder / "old"
                    shutil.copy2(dest, old)
                new.replace(dest)
                saved.append((dest, old))
        except BaseException:
            for dest, old in reversed(saved):
                if old is None:
                    dest.unlink(missing_ok=True)
                else:
                    old.replace(dest)
            raise


def install_standalone(skill):
    plugin = skill.parent.parent
    bundled = (
        skill == plugin / SKILL and (plugin / ".codex-plugin/plugin.json").is_file()
    )
    current = installed_version(skill)
    release = release_info()
    tag = release["tag_name"]
    target = tag.removeprefix("v")
    if tuple(map(int, target.split("."))) <= tuple(map(int, current.split("."))):
        return version_status(current, target)
    filename = archive_name(desktop.WINDOWS)
    asset = next((a for a in release.get("assets", []) if a["name"] == filename), None)
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp).resolve() / "release"
        archive = Path(tmp) / "package.zip"
        if asset:
            download(
                f"https://github.com/zeroanonx/archive-library/releases/download/{tag}/{filename}",
                archive,
            )
            if (
                asset.get("digest")
                != "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
            ):
                raise ValueError("发布包校验失败，未修改当前安装")
        else:
            download(
                f"https://codeload.github.com/zeroanonx/archive-library/zip/refs/tags/{tag}",
                archive,
            )
        extract_package(archive, checkout)
        staged = checkout / PLUGIN
        if version(staged) != target:
            raise ValueError("发布标签与插件清单版本不一致")
        if not asset:
            if not shutil.which("pnpm") or not shutil.which("node"):
                raise ValueError(
                    "此正式版尚无预构建包，请稍后重试，或安装 Node.js 和 pnpm 后重试"
                )
            frontend = checkout / "frontend"
            run(frontend, "pnpm", "install", "--frozen-lockfile")
            run(frontend, "pnpm", "build")
            staged = checkout / "assembled"
            assemble(checkout, staged)
        scripts = staged / SKILL / "scripts"
        out = staged / SKILL / "web/out"
        if not all(
            p.is_file()
            for p in (
                staged / SKILL / "SKILL.md",
                scripts / "archive-desk",
                scripts / "archive-desk.cmd",
                scripts / "desk.py",
                scripts / "mcp_server.py",
                scripts / "_runtime.py",
                scripts / "archive_desk/core/desk.py",
                scripts / "archive_desk/mcp/mcp_server.py",
                staged / SKILL / "references/tasks.json",
                staged / SKILL / "references/annotation.md",
                out / "index.html",
            )
        ) or not any((out / "_next/static").rglob("*.js")):
            raise ValueError("发布版缺少网页或启动程序")
        (scripts / "archive-desk").chmod(0o755)
        run(scripts, sys.executable, "-B", "archive-desk", "--help")
        base, live = (staged, plugin) if bundled else (staged / SKILL, skill)
        files = []
        # 构建缓存和依赖不进入运行目录。
        for folder, dirs, names in os.walk(base):
            dirs[:] = [
                d for d in dirs if d not in ("node_modules", ".next", "__pycache__")
            ]
            for name in names:
                src = Path(folder) / name
                if src.resolve() != src:
                    raise ValueError("安装包包含无效链接")
                files.append((src, live / src.relative_to(base)))
        if not bundled:
            files.append((staged / ".codex-plugin/plugin.json", skill / "plugin.json"))

        if bundled and plugin.parent.name == "plugins":
            files.extend(
                (checkout / doc, plugin.parent.parent / doc)
                for doc in DOCS
                if (checkout / doc).is_file()
            )
        if (desk.SUPPORT / "sync.py").is_file():
            build_worker(scripts / "archive_desk", checkout / "sync.py")
            files.append((checkout / "sync.py", desk.SUPPORT / "sync.py"))
        # 旧页面继续使用原静态资源，入口和版本清单最后切换。
        files.sort(key=lambda pair: pair[0].name in ("index.html", "plugin.json"))
        replace_files(files)
    return f"已更新至 v{target}。重启 AI 客户端后加载新版 MCP。"


def update():
    repo = repository()
    try:
        desk.SUPPORT.mkdir(parents=True, exist_ok=True)
        with (desk.SUPPORT / "sync.lock").open("a") as lock:
            desktop.lock_file(lock)
            if repo is None:
                return install_standalone(ACTIVE_SKILL)
            return install(repo)
    except NoRelease as exc:
        return str(exc)
    except (HTTPException, subprocess.TimeoutExpired) as exc:
        raise ValueError("更新连接中断，请稍后重试") from exc


if __name__ == "__main__":
    print(check(manual=True) or "暂时无法检查更新")
