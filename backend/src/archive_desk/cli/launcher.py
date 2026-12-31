"""Control the local viewer through a private socket, independently of sync."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import webbrowser
from contextlib import contextmanager
from multiprocessing import AuthenticationError
from pathlib import Path

from archive_desk.api import viewer
from archive_desk.cli import commands
from archive_desk.core import desk
from archive_desk.infrastructure import desktop
from archive_desk.integrations import sources
from archive_desk.paths import BIN

LAUNCHER = BIN / "archive-desk"

# macOS limits AF_UNIX paths even when HOME is a long temporary directory.
CONTROL = "viewer.pipe" if desktop.WINDOWS else "viewer.sock"


@contextmanager
def listen():
    """Windows uses an authenticated local pipe. Only exchange bytes, never pickle."""
    if desktop.WINDOWS:
        from multiprocessing.connection import Listener

        name = r"\\.\pipe\archive-desk-" + secrets.token_hex(16)
        key = secrets.token_bytes(32)
        with Listener(name, family="AF_PIPE", authkey=key) as listener:
            Path(CONTROL).write_text(json.dumps([name, key.hex()]), encoding="utf-8")
            try:
                yield listener
            except BaseException:
                Path(CONTROL).unlink(missing_ok=True)
                raise
    else:
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(CONTROL)
            listener.listen()
            try:
                yield listener
            except BaseException:
                Path(CONTROL).unlink(missing_ok=True)
                raise


def connect(action):
    if desktop.WINDOWS:
        from multiprocessing.connection import Client

        name, key = json.loads(Path(CONTROL).read_text(encoding="utf-8"))
        if not name.startswith(r"\\.\pipe\archive-desk-"):
            raise ValueError("无效的本机控制管道")
        return Client(name, family="AF_PIPE", authkey=bytes.fromhex(key))
    client = socket.socket(socket.AF_UNIX)
    try:
        client.settimeout(None if action == "close" else 5)
        client.connect(CONTROL)
        return client
    except BaseException:
        client.close()
        raise


def run():
    """The child owns both listeners. Only the local control socket accepts close."""
    config = json.loads(desk.CONFIG.read_text(encoding="utf-8"))
    path = Path(config["directory"]) / desk.DB
    server = viewer.create_server(path, config["name"])
    with server, listen() as control:
        # 更新后由独立进程等旧服务退出，再使用新版脚本和新访问凭证打开网页。
        def restart():
            subprocess.Popen(
                [sys.executable, str(LAUNCHER), "restart"],
                start_new_session=not desktop.WINDOWS,
                creationflags=subprocess.CREATE_NO_WINDOW if desktop.WINDOWS else 0,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        server.restart = restart
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print("ready", flush=True)
        while True:
            try:
                conn = control.accept() if desktop.WINDOWS else control.accept()[0]
                with conn:
                    if desktop.WINDOWS:
                        if not conn.poll(2):
                            continue
                        action = conn.recv_bytes(32)
                        send = conn.send_bytes
                    else:
                        conn.settimeout(2)
                        action = conn.recv(32)
                        send = conn.sendall
                    if action == b"close":
                        server.shutdown()
                        server.server_close()
                        Path(CONTROL).unlink(missing_ok=True)
                        if desktop.WINDOWS:
                            try:
                                send(b"closed")
                            except OSError:
                                pass
                        break
                    if action == b"open":
                        send(
                            f"http://127.0.0.1:{server.server_port}/#{server.token}".encode()
                        )
                    elif action == b"status":
                        send(b"running")
            except (AuthenticationError, EOFError, OSError):
                continue


def command(action):
    """Serialize launches and start a detached viewer only on open."""
    try:
        client = connect(action)
    except (FileNotFoundError, ConnectionRefusedError):
        if action != "open":
            return print("Archive Desk 未运行")
        if not desk.CONFIG.is_file() or not (viewer.WEB / "index.html").is_file():
            raise SystemExit("请先使用 archive-desk setup 初始化知识库并安装网页文件")
        if not desktop.WINDOWS and Path(CONTROL).is_socket():
            Path(CONTROL).unlink()
        child = subprocess.Popen(
            [sys.executable, str(LAUNCHER), "--serve"],
            start_new_session=not desktop.WINDOWS,
            creationflags=subprocess.CREATE_NO_WINDOW if desktop.WINDOWS else 0,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        with child.stdout:
            if child.stdout.readline().strip() != b"ready":
                raise SystemExit("启动失败，请检查归档索引及配置")
        client = connect(action)
    with client:
        if desktop.WINDOWS:
            client.send_bytes(action.encode())
            result = client.recv_bytes(512).decode()
        else:
            client.sendall(action.encode())
            result = client.recv(512).decode()
        if action == "open":
            if not result.startswith("http://127.0.0.1:") or not webbrowser.open(
                result
            ):
                raise SystemExit("无法打开默认浏览器")
            print("已打开 Archive Desk")
        elif action == "close":
            print("已关闭 Archive Desk 网页服务")
        else:
            print("Archive Desk 运行中")


def main():
    if sys.argv[1:2] == ["mcp"]:
        from archive_desk.mcp import mcp_server

        sys.argv.pop(1)
        mcp_server.main()
        sys.exit(0)
    desk.SUPPORT.mkdir(parents=True, exist_ok=True)
    # 在切换到服务目录之前处理归档命令，保留用户传入的相对项目路径。
    if sys.argv[1:2] == ["info"]:
        sys.argv[1] = "status"
        commands.main()
        sys.exit(0)
    if sys.argv[1:] and sys.argv[1] in {
        "detect",
        "adapt",
        "setup",
        "sync",
        "watch",
        "stop",
        "index",
        "alias",
        "sessions",
        "archive",
        "unarchive",
        "search",
        "source",
    }:
        commands.main()
        sys.exit(0)
    os.chdir(desk.SUPPORT)
    if sys.argv[1:] == ["--serve"]:
        run()
    else:
        parser = argparse.ArgumentParser(
            description="Archive Desk 本机归档管理",
            epilog="知识库命令: mcp detect adapt info setup sync watch stop index alias sessions archive unarchive search source。使用子命令 --help 查看参数。",
        )
        parser.add_argument(
            "action",
            choices=["open", "close", "restart", "status", "check-update", "update"],
            nargs="?",
            default="open",
        )
        args = parser.parse_args()
        if args.action == "check-update":
            from archive_desk.infrastructure import upgrade

            print(upgrade.check(manual=True) or "暂时无法检查更新")
            sys.exit(0)
        if args.action == "update":
            from archive_desk.infrastructure import upgrade

            try:
                print(upgrade.update())
            except BlockingIOError:
                raise SystemExit("已有操作正在执行，请稍后重试")
            except sources.ERRORS as exc:
                raise SystemExit(str(exc))
            sys.exit(0)
        with (desk.SUPPORT / "viewer.lock").open("a") as lock:
            desktop.lock_file(lock, wait=True)
            if args.action == "restart":
                command("close")
                command("open")
            else:
                command(args.action)
