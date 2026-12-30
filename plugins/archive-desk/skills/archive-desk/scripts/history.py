"""Read local Git history only for a repository explicitly supplied by the caller."""

import re
import subprocess
from pathlib import Path


def history(args):
    repo = Path(args.repo).resolve()

    def git(*options):
        result = subprocess.run(
            ["git", "-C", str(repo), "-c", "core.quotePath=false", *options],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode:
            raise ValueError(result.stderr.strip() or "无法读取本地 Git 记录")
        return result.stdout

    if Path(git("rev-parse", "--show-toplevel").strip()).resolve() != repo:
        raise ValueError("--repo 需要指定仓库根目录")
    if args.keyword:
        rows = git(
            "log",
            "--all",
            "--no-merges",
            "--fixed-strings",
            "-i",
            "--grep=" + args.keyword,
            "--format=%H%x09%cs%x09%s",
            "--",
        )
        commits = []
        for row in rows.splitlines():
            sha, day, subject = row.split("\t", 2)
            if args.start <= day <= args.end:
                commits.append({"commit": sha, "date": day, "subject": subject})
        return {"repo": str(repo), "commits": commits}
    if not args.commit or not re.fullmatch(r"[0-9a-fA-F]{7,40}", args.commit):
        raise ValueError("需要本地 Git 提交哈希")
    sha = git("rev-parse", "--verify", args.commit + "^{commit}").strip()
    diff = git(
        "show",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--format=",
        "--no-renames",
        "--diff-merges=first-parent",
        "-U0",
        sha,
        "--",
    )
    # Only parse file headers before hunks. A source line may itself begin with +++.
    files = []
    header = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            header = True
            old = None
        elif header and line.startswith("--- a/"):
            old = line[6:].rstrip("\t")
        elif header and line.startswith("+++ "):
            header = False
            path = old if line == "+++ /dev/null" else line[6:].rstrip("\t")
            files.append({"path": path, "changes": []})
        elif line.startswith("@@ "):
            match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if match and files:
                before, removed, after, added = map(int, match.groups("1"))
                files[-1]["changes"].append(
                    {
                        "old_line": before if removed else None,
                        "removed": removed,
                        "line": after if added else None,
                        "added": added,
                    }
                )
    return {"repo": str(repo), "commit": sha, "files": files}
