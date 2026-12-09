"""Structural acceptance criteria, separate from behavioral HTTP/UI tests."""

import ast
from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / 'pages'


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class ArtifactTests(unittest.TestCase):
    def test_all_four_pages_have_semantic_structure_and_pinned_bootstrap(self):
        for name in ('index.html', 'catalog.html', 'category.html', 'contacts.html'):
            with self.subTest(page=name):
                document = Document()
                document.feed((PAGES / name).read_text(encoding='utf-8'))
                tags = [tag for tag, _ in document.tags]
                for tag in ('html', 'head', 'body', 'header', 'main', 'footer', 'h1'):
                    self.assertEqual(tags.count(tag), 1, tag)
                attrs = [attrs for tag, attrs in document.tags if tag == 'html'][0]
                self.assertEqual(attrs.get('lang'), 'ru')
                stylesheet = [attrs for tag, attrs in document.tags if tag == 'link' and attrs.get('rel') == 'stylesheet'][0]
                self.assertEqual(stylesheet['href'], 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.9/dist/css/bootstrap.min.css')
                self.assertEqual(stylesheet['integrity'], 'sha384-yEPZ7jP9S0QKiUQ0m3jjsO4ProIW7wvR9gXkI7JOGa2XVsw53Yke2bsdkBbjmmiX')
                self.assertEqual(stylesheet['crossorigin'], 'anonymous')
                ids = [attrs['id'] for _, attrs in document.tags if 'id' in attrs]
                self.assertEqual(len(ids), len(set(ids)), 'unique element IDs')

    def test_local_navigation_targets_exist(self):
        for path in PAGES.glob('*.html'):
            document = Document()
            document.feed(path.read_text(encoding='utf-8'))
            for tag, attrs in document.tags:
                if tag == 'a':
                    href = attrs['href']
                    self.assertNotEqual(href, '#', 'no empty action links')
                    target = urlsplit(href)
                    if not target.scheme and target.path:
                        self.assertTrue((PAGES / target.path.lstrip('/')).is_file(), href)

    def test_html_reads_use_context_manager(self):
        tree = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
        opens = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'open']
        managed = [item.context_expr for node in ast.walk(tree) if isinstance(node, ast.With) for item in node.items]
        self.assertTrue(opens)
        self.assertTrue(all(node in managed for node in opens))

    def test_gitignore_contains_every_required_pattern(self):
        patterns = set((ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())
        self.assertTrue({'.idea', 'venv/', '__pycache__/', 'env/', '*.sqlite*'} <= patterns)


if __name__ == '__main__':
    unittest.main()
