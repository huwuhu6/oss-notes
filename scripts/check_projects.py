"""Read-only checks for oss-notes project layouts and local Markdown links."""
import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("README.md", "workspace/PROJECT.md", "workspace/board.md",
         "workspace/environment.md", "workspace/review-lessons.md",
         "workspace/handoffs/README.md")
DIRS = ("explorations", "knowledge", "case-studies")
LINK = re.compile(r"\]\(([^()\s]+)(?:\s+\"[^\" ]*\")?\)")
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", re.I)


def project_path(name):
    parts = name.split("/")
    if len(parts) != 2 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", parts[0]):
        raise ValueError("使用 owner/repo 格式")
    if (not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", parts[1])
            or parts[1].endswith(".") or parts[1].lower().endswith(".git")
            or any(RESERVED.match(p) for p in parts)):
        raise ValueError("请使用可跨平台保存的仓库名，不带 .git")
    path = ROOT
    for part in ["projects"] + parts:
        if path.is_dir():
            for child in path.iterdir():
                if child.name.casefold() == part.casefold() and child.name != part:
                    raise ValueError("请沿用已有目录的大小写 " + child.name)
        path = path / part
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("项目路径包含重定向 " + str(path))
    return path


def check(path):
    if not path.is_dir():
        yield "缺少项目目录"
        return
    for folder in DIRS:
        if not (path / folder).is_dir():
            yield "缺少目录 " + folder
    for page in PAGES:
        if not (path / page).is_file():
            yield "缺少文件 " + page
    # Check navigation and handoffs, not archived experiments or article bodies.
    for file in [path / "README.md", *sorted((path / "workspace").rglob("*.md"))]:
        if not file.is_file():
            continue
        if ROOT not in file.resolve().parents:
            yield "文件指向仓库外 " + str(file)
            continue
        text = file.read_text(encoding="utf-8-sig")
        label = file.relative_to(path).as_posix()
        if not text.strip() or re.search(r"\{\{(?:owner|repo)\}\}", text):
            yield label + " 内容为空或仍有模板变量"
        if label == "workspace/board.md" and not any(
            all(key in line for key in ("编号", "状态", "负责会话", "下一步", "资料入口"))
            for line in text.splitlines() if line.startswith("|")
        ):
            yield label + " 缺少任务表头"
        fence = None
        for line_no, line in enumerate(text.splitlines(), 1):
            mark = line.lstrip()[:3]
            if mark in ("~~~", "```"):
                if fence in (None, mark):
                    fence = None if fence else mark
                continue
            if fence:
                continue
            for raw in LINK.findall(re.sub(r"`[^`]+`", "", line)):
                target = unquote(re.split("[?#]", raw, 1)[0])
                if not target or re.match(r"^[\w+.-]+:|^//", target):
                    continue
                dest = (file.parent / target).resolve()
                if (ROOT not in dest.parents and dest != ROOT) or not dest.exists():
                    yield f"{label}:{line_no} 无效路径 {raw}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", help="owner/repo，省略时检查所有项目")
    args = parser.parse_args()
    base = ROOT / "projects"
    names = [args.project] if args.project else [
        p.relative_to(base).as_posix() for p in sorted(base.glob("*/*")) if p.is_dir()
    ]
    if not names:
        print("未发现项目")
        return 1
    failed = False
    for name in names:
        try:
            errors = list(check(project_path(name)))
        except (ValueError, OSError, RuntimeError) as exc:
            errors = [str(exc)]
        print("[WARN]" if errors else "[OK]", name)
        for error in errors:
            print("  ", error)
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    from notes_runtime import require_python

    require_python()
    sys.exit(main())
