"""Offline repository checks. Run from a Git checkout with Python 3.12."""
import hashlib
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+"[^"]*")?\s*\)')
SPAN = re.compile(r'([A-Z]+)(\d+)(?:[–—-](?:\1)?(\d+))?')


def markdown(text):
    """Read ordinary single-line Markdown outside fenced code."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            if re.fullmatch(fence, line.strip()):
                fence = None
            continue
        start = re.match(r"^ {0,3}(```+|~~~+)", line)
        if start:
            fence = start[1][0] + "{%d,}" % len(start[1])
            continue
        yield number, line


def anchors(lines):
    seen = set()
    for _, line in lines:
        title = re.match(r'^ {0,3}#{1,6}\s+(.+)', line)
        if not title:
            continue
        text = re.sub(r'\[([^]]*)\]\([^)]+\)', r'\1', title[1]).strip().lower()
        text = re.sub(r'\s+#+$', '', text)
        base = ''.join(c for c in text if c in ' -_' or
                       unicodedata.category(c)[0] in 'LMN').replace(' ', '-')
        name = base
        i = 0
        while name in seen:
            i += 1
            name = f'{base}-{i}'
        seen.add(name)
    return seen


def links(line):
    for match in LINK.finditer(re.sub(r'(`+).*?\1', '', line)):
        raw = match[1] or match[2]
        if not re.match(r'^[\w+.-]+:|^//', raw):
            yield raw


def check_links(root, docs):
    headings = {file: anchors(lines) for file, lines in docs.items()}
    for file, lines in docs.items():
        for number, line in lines:
            for raw in links(line):
                url = urlsplit(raw)
                path = unquote(url.path)
                dest = (file.parent / path).resolve() if path else file
                label = f'{file.relative_to(root)}:{number}'
                if (root not in dest.parents and dest != root) or not dest.exists():
                    yield f'{label} 无效路径 {raw}'
                elif url.fragment and dest.suffix.lower() == '.md':
                    if unquote(url.fragment) not in headings.get(dest, set()):
                        yield f'{label} 找不到标题 {raw}'


def check_board(root, board, lines):
    tasks = {}
    spans = []
    table = False
    for n, line in lines:
        line = line.strip()
        if not line.startswith('|'):
            table = False
            continue
        key = line.split('|', 2)[1].strip()
        if key == '编号':
            table = True
            continue
        if not table or re.fullmatch(r':?-+:?', key):
            continue
        label = f'{board.relative_to(root)}:{n}'
        if not key:
            yield f'{label} 缺少编号'
            continue
        if key in tasks:
            yield f'{label} 重复编号 {key}'
            continue
        tasks[key] = line
        span = SPAN.fullmatch(key)
        if span:
            prefix, left, right = span.groups()
            low, high = int(left), int(right or left)
            if low > high:
                yield f'{label} 编号范围倒置 {key}'
            for other, start, end, old in spans:
                if prefix == other and low <= end and start <= high:
                    yield f'{label} 编号重叠 {key} / {old}'
            spans.append((prefix, low, high, key))

    folder = board.parent / 'handoffs'
    for file in sorted(folder.glob('*.md')):
        if file.name == 'README.md':
            continue
        if file.stem not in tasks:
            yield f'{file.relative_to(root)} 无对应看板行'
        elif file not in targets(board, tasks[file.stem]):
            yield f'{file.relative_to(root)} 对应看板行缺少交接链接'
    for key, line in tasks.items():
        for dest in targets(board, line):
            if dest.parent == folder and dest.name not in ('README.md', key + '.md'):
                yield f'{board.relative_to(root)} {key} 交接编号不符 {dest.name}'


def targets(board, line):
    return {(board.parent / unquote(urlsplit(raw).path)).resolve() for raw in links(line)}


def checksums(root, files):
    seen = set()
    for n, row in enumerate((root / 'SHA256SUMS').read_text('utf-8').splitlines(), 1):
        match = re.fullmatch(r'([a-f0-9]{64})  (.+)', row)
        if not match:
            yield f'SHA256SUMS:{n} 格式错误'
            continue
        expected, name = match.groups()
        if name in seen:
            yield f'SHA256SUMS:{n} 重复记录 {name}'
        seen.add(name)
        file = root / name
        if name not in files or not file.is_file() or root not in file.resolve().parents:
            yield f'SHA256SUMS:{n} 无效文件 {name}'
            continue
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() == expected:
            continue
        # Git may expand LF to CRLF on checkout. Preserve original CRLF archives.
        if sys.platform == 'win32' and b'\0' not in data:
            if hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest() == expected:
                continue
        yield f'SHA256SUMS:{n} 校验失败 {name}'
    for name in sorted(files - seen):
        if '/experiments/' in name and not name.lower().endswith(('.md', '/.gitkeep')):
            yield f'SHA256SUMS 缺少 {name}'


def main():
    failed = False
    for command in (['scripts/check_projects.py'], ['-m', 'unittest', 'discover', '-s', 'tests']):
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', *command], cwd=ROOT)
        failed |= result.returncode != 0
    raw = subprocess.check_output(
        ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=ROOT)
    files = set(raw.decode('utf-8').split('\0')) - {''}
    docs = {}
    for name in sorted(files):
        file = ROOT / name
        if name.lower().endswith('.md') and file.is_file() and ROOT in file.resolve().parents:
            docs[file] = list(markdown(file.read_text('utf-8-sig')))
    errors = list(check_links(ROOT, docs))
    for board in ROOT.glob('projects/*/*/workspace/board.md'):
        if board in docs:
            errors.extend(check_board(ROOT, board, docs[board]))
    errors.extend(checksums(ROOT, files))
    for error in errors:
        print(error)
    print('FAIL' if failed or errors else 'OK', len(docs), 'Markdown files')
    return int(failed or bool(errors))


if __name__ == '__main__':
    from notes_runtime import require_python

    require_python()
    sys.exit(main())
