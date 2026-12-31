"""Failure cases for the checks shared by local runs and GitHub Actions."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check


class NotesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.board = self.root / 'board.md'
        (self.root / 'handoffs').mkdir()

    def links(self, text):
        self.board.write_text(text, encoding='utf-8')
        return list(check.check_links(self.root, {self.board: list(check.markdown(text))}))

    def test_anchors_and_code(self):
        text = ('## 实验 A！\n## 实验 A！\n[重复](board.md#%E5%AE%9E%E9%AA%8C-a-1)\n'
                '~~~md\n[示例](missing.md)\n## 示例\n~~~\n`[例](missing)`\n'
                '[外部](https://example.org/#no)\n')
        self.assertEqual(self.links(text), [])
        errors = self.links(text + '[标题](#示例)\n[路径](gone.md)\n')
        self.assertEqual(len(errors), 2)
        self.assertIn('#示例', errors[0])
        self.assertIn('gone.md', errors[1])

    def board_errors(self, rows):
        text = '| 编号 | 资料入口 |\n|---|---|\n' + rows
        return list(check.check_board(self.root, self.board, check.markdown(text)))

    def test_group_and_duplicates(self):
        self.assertEqual(self.board_errors('| P3–P5 | x |\n| T4 | y |'), [])
        for key in ('P3', 'P4', 'P5', 'P5-P7', 'P3–P5'):
            with self.subTest(key=key):
                self.assertTrue(self.board_errors('| P3–P5 | x |\n| ' + key + ' | y |'))

    def test_optional_handoff_matches_whole_row(self):
        (self.root / 'handoffs/P3–P5.md').touch()
        link = '[接手](handoffs/P3–P5.md)'
        self.assertEqual(self.board_errors('| P3–P5 | ' + link + ' |'), [])
        self.assertTrue(self.board_errors('| P3–P5 | x |'))
        self.assertTrue(self.board_errors('| P4 | ' + link + ' |'))
        self.assertTrue(self.board_errors('| P3–P5 | ' + link + ' |\n| T1 | ' + link + ' |'))

    def test_manifest(self):
        name = 'projects/a/b/explorations/demo/experiments/result.txt'
        file = self.root / name
        file.parent.mkdir(parents=True)
        manifest = self.root / 'SHA256SUMS'
        data = b'first\r\nsecond\r\n'
        row = hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
        file.write_bytes(data)
        manifest.write_bytes(row.encode())
        self.assertEqual(list(check.checksums(self.root, {name})), [])
        file.write_bytes(b'changed')
        self.assertTrue(list(check.checksums(self.root, {name})))
        self.assertEqual(file.read_bytes(), b'changed')
        file.write_bytes(data)
        for invalid in ('', 'invalid\n', row + row):
            manifest.write_bytes(invalid.encode())
            self.assertTrue(list(check.checksums(self.root, {name})))
        manifest.write_bytes(row.encode())
        file.unlink()
        self.assertTrue(list(check.checksums(self.root, {name})))

    def test_windows_checkout(self):
        name = 'probe.py'
        (self.root / name).write_bytes(b'pass\r\n')
        digest = hashlib.sha256(b'pass\n').hexdigest()
        (self.root / 'SHA256SUMS').write_bytes((digest + '  ' + name).encode())
        with patch.object(check.sys, 'platform', 'win32'):
            self.assertEqual(list(check.checksums(self.root, {name})), [])
        with patch.object(check.sys, 'platform', 'linux'):
            self.assertTrue(list(check.checksums(self.root, {name})))
