"""Create one new study project. Existing project directories are never merged."""
import argparse
import sys
from pathlib import Path

from check_projects import DIRS, ROOT, check, project_path


def create(name):
    path = project_path(name)
    if path.exists():
        raise ValueError("项目已存在，未覆盖。请运行 check_projects.py " + name)
    owner, repo = name.split("/")
    source = ROOT / "templates" / "project"
    pages = {}
    for file in sorted(source.rglob("*.md")):
        text = file.read_text(encoding="utf-8-sig")
        rel = file.relative_to(source)
        # Render root links one level deeper under projects/owner/repo.
        prefix = "](" + "../" * (len(rel.parts) + 1)
        text = text.replace(prefix, prefix + "../")
        pages[rel] = text.replace("{{owner}}", owner).replace("{{repo}}", repo)
    # Claim the directory exclusively. Roll back only files created by this run.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()
    created = []
    folders = [path]
    try:
        for folder in DIRS:
            pages[Path(folder) / ".gitkeep"] = ""
        for rel, content in pages.items():
            dest = path / rel
            for parent in reversed(dest.parents):
                if path in parent.parents and parent not in folders:
                    parent.mkdir()
                    folders.append(parent)
            with dest.open("x", encoding="utf-8", newline="\n") as out:
                created.append(dest)
                out.write(content)
        issues = list(check(path))
        if issues:
            raise ValueError("\n".join(issues))
    except BaseException:
        for file in created:
            file.unlink(missing_ok=True)
        for folder in reversed(folders):
            if folder.is_dir():
                try:
                    folder.rmdir()
                except OSError:
                    pass
        raise
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="GitHub owner/repo")
    args = parser.parse_args()
    try:
        result = create(args.project)
    except (ValueError, OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("已创建", result)
    print("核对上游资料，补充项目定位和阅读入口。只有明确开工时才登记任务。")
    return 0


if __name__ == "__main__":
    from notes_runtime import require_python

    require_python()
    sys.exit(main())
