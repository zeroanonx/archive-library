"""Install a published Archive Desk release from the fixed upstream repository."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import desk
import desktop

UPSTREAM = "https://github.com/zeroanonx/archive-library.git"
RELEASE = "https://api.github.com/repos/zeroanonx/archive-library/releases/latest"
PLUGIN = Path("plugins/archive-desk")
SKILL = Path("skills/archive-desk")


def latest(timeout=15):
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
                "--write-out",
                "\n%{http_code}",
                RELEASE,
            ],
            capture_output=True,
            check=False,
            timeout=timeout + 1,
        )
        body, _, code = result.stdout.rpartition(b"\n")
        if code == b"404":
            raise ValueError("未找到可用的 GitHub 正式发布版")
        if result.returncode or code != b"200":
            raise ValueError("无法检查 GitHub 正式版，请检查网络或稍后再试")
        release = json.loads(body)
    else:
        try:
            with urlopen(RELEASE, timeout=timeout) as response:
                release = json.load(response)
        except HTTPError as exc:
            if exc.code == 404:
                raise ValueError("未找到可用的 GitHub 正式发布版") from exc
            raise ValueError(f"无法检查 GitHub 发布版（HTTP {exc.code}）") from exc
    tag = release["tag_name"]
    if (
        release["draft"]
        or release["prerelease"]
        or not re.fullmatch(r"v?\d+\.\d+\.\d+", tag)
    ):
        raise ValueError("发布标签无效，需正式版本 v主版本.次版本.修订号")
    return tag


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


def check():
    """Read public release metadata only. Never send the task, path or query."""
    try:
        plugin = Path(__file__).resolve().parents[3]
        current = (
            version(plugin)
            if (plugin / ".codex-plugin/plugin.json").is_file()
            else "1.1.0"
        )
        target = latest(timeout=10).removeprefix("v")
        if tuple(map(int, target.split("."))) > tuple(map(int, current.split("."))):
            return f"Archive Desk 有新版 v{target}（当前 v{current}），可运行 archive-desk update 更新。"
        return ""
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
        return f"当前版本 v{current} 已是最新或高于发布版"
    run(repo, "git", "fetch", "--no-tags", UPSTREAM, "refs/tags/" + tag)
    commit = run(repo, "git", "rev-parse", "FETCH_HEAD^{commit}")
    run(repo, "git", "merge-base", "--is-ancestor", before, commit)
    cache = desk.ROOT / "plugins/cache/archive-library/archive-desk"
    # 在独立检出目录构建，下载或构建失败不会改动当前运行的代码。
    with tempfile.TemporaryDirectory(dir=repo.parent) as tmp:
        checkout = Path(tmp) / "release"
        run(repo, "git", "clone", "--no-checkout", "--local", str(repo), str(checkout))
        run(checkout, "git", "checkout", "--detach", commit)
        plugin = checkout / PLUGIN
        if version(plugin) != target:
            raise ValueError("发布标签与插件清单版本不一致")
        web = plugin / SKILL / "web"
        scripts = plugin / SKILL / "scripts"
        run(web, "pnpm", "install", "--frozen-lockfile")
        run(web, "pnpm", "build")
        out = web / "out"
        if (
            not (out / "index.html").is_file()
            or not (scripts / "archive-desk").is_file()
        ):
            raise ValueError("发布版缺少网页或启动程序")
        if before != clean(repo):
            raise ValueError("构建期间本地分支已变更，请重试")
        with tempfile.TemporaryDirectory(dir=cache if cache.is_dir() else tmp) as stage:
            staged = Path(stage) / "plugin"
            if cache.is_dir():
                if (cache / target).exists():
                    raise ValueError("目标版本缓存已存在，已停止更新以避免覆盖")
                shutil.copytree(
                    plugin,
                    staged,
                    ignore=shutil.ignore_patterns(
                        "node_modules", ".next", "web", "__pycache__"
                    ),
                )
                shutil.copytree(out, staged / SKILL / "web/out")
            if before != clean(repo):
                raise ValueError("本地分支已变更，请重试")
            run(repo, "git", "merge", "--ff-only", commit)
            try:
                live = repo / PLUGIN / SKILL / "web/out"
                # 先安装带哈希的静态资源，最后切换入口，旧标签页仍可访问旧资源。
                shutil.copytree(
                    out / "_next/static", live / "_next/static", dirs_exist_ok=True
                )
                (out / "index.html").replace(live / "index.html")
                if cache.is_dir():
                    staged.rename(cache / target)
                for src, dest in [
                    ("desktop.py", "desktop.py"),
                    ("clients.py", "clients.py"),
                    ("transcripts.py", "transcripts.py"),
                    ("retrieval.py", "retrieval.py"),
                    ("sources.py", "sources.py"),
                    ("desk.py", "sync.py"),
                ]:
                    path = desk.SUPPORT / dest
                    if path.is_file() or (
                        dest
                        in (
                            "desktop.py",
                            "clients.py",
                            "transcripts.py",
                            "retrieval.py",
                        )
                        and (desk.SUPPORT / "sync.py").is_file()
                    ):
                        shutil.copyfile(scripts / src, path)
            except OSError as exc:
                raise ValueError(
                    f"源码已更新到 {tag}，安装未完成，请检查网页、插件缓存和同步脚本。{exc}"
                ) from exc
    return f"已更新至 v{target}。请运行 archive-desk close 和 archive-desk open，重启 Codex 后加载插件。"


def update():
    # 插件缓存没有 Git 元数据，使用已安装专属命令指向的开发仓库。
    candidates = [Path(__file__).resolve().parent]
    if desktop.WINDOWS:
        launcher = shutil.which("archive-desk.cmd")
        if launcher:
            candidates.append(Path(launcher).resolve().parent)
    else:
        launcher = Path.home() / ".local/bin/archive-desk"
        if launcher.is_symlink():
            candidates.append(launcher.resolve().parent)
    # 独立压缩包可能被解压到盘符根目录，只接受仓库中完整的插件层级。
    for folder in candidates:
        if len(folder.parents) >= 5:
            repo = folder.parents[4]
            if folder == repo / PLUGIN / SKILL / "scripts" and (repo / ".git").exists():
                break
    else:
        raise ValueError("在线更新需要 Git 源码安装，独立压缩包请下载新版替换")
    with (desk.SUPPORT / "sync.lock").open("a") as lock:
        desktop.lock_file(lock)
        return install(repo)


if __name__ == "__main__":
    notice = check()
    print(
        "暂时无法检查更新"
        if notice is None
        else notice or "当前版本已是最新或高于正式版"
    )
