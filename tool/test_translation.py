"""Regression checks for lossless generation and stale-translation detection."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from generate_language_data import ROOT, PREFIX, snapshot
from translation import code_fragments, export_translation


ENGLISH = '''<!doctype html><html lang="en"><head><title>Fixture</title></head>
<body><h1>A fixture</h1><p>We <em>must not</em> change <code>foo("a b")</code>.</p>
<pre><code>var text = "a  b";
print text;</code></pre><img src="image.png" alt="A figure" title="Figure" />
<nav><a href="contents.html" title="Contents">Up</a></nav></body></html>'''
CHINESE = '''<!doctype html><html lang="zh-CN"><head><title>测试页</title></head>
<body><h1>一个测试页</h1><p>我们<em>不能</em>更改 <code>foo("a b")</code>。</p>
<pre><code>var text = "a  b";
print text;</code></pre><img src="image.png" alt="一幅图" title="图" />
<nav><a href="contents.html" title="目录">目录</a></nav></body></html>'''


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ci-translation-test-")
        self.base = Path(self.temporary.name).resolve()
        self.assertEqual(self.base.parent, Path(tempfile.gettempdir()).resolve())
        self.site = self.base / "site"
        self.translations = self.base / "translations"
        self.english = self.base / "english"
        for directory in [self.site, self.translations, self.english]:
            directory.mkdir()
        self.record = export_translation("fixture.html", ENGLISH, CHINESE, "test")
        self.write_record()
        (self.english / "fixture.html").write_text(ENGLISH, encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def write_record(self):
        (self.translations / "fixture.json").write_text(
            json.dumps(self.record, ensure_ascii=False), encoding="utf-8")

    def generate(self, *arguments):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "tool" / "generate_language_data.py"),
             "--site-dir", str(self.site), "--translations-dir", str(self.translations),
             *arguments], text=True, encoding="utf-8", capture_output=True)

    def build(self):
        result = self.generate("--english-dir", str(self.english))
        self.assertEqual(result.returncode, 0, result.stderr)

    def output_bytes(self):
        return {path.relative_to(self.site): path.read_bytes()
                for path in self.site.rglob("*") if path.is_file()}

    def test_fresh_generation_preserves_code_labels_and_navigation(self):
        self.build()
        actual = (self.site / "fixture.html").read_text(encoding="utf-8")
        self.assertEqual(code_fragments(actual), code_fragments(ENGLISH))
        self.assertIn('<em>不能</em>', actual)
        self.assertIn('alt="一幅图" title="图"', actual)
        self.assertIn('href="contents.html" title="目录">目录</a>', actual)
        self.assertEqual(actual.count('src="language.js"'), 1)
        self.assertIn('lang="zh-CN"', actual)
        data = (self.site / "language-data" / "fixture.js").read_text(encoding="utf-8")
        versions = json.loads(data[len(PREFIX):].rstrip().removesuffix(";"))
        self.assertEqual(versions["en"]["title"], "Fixture")
        self.assertEqual(versions["zh"]["title"], "测试页")

    def test_default_generation_is_idempotent_and_reads_source_edits(self):
        self.build()
        before = self.output_bytes()
        self.assertEqual(self.generate().returncode, 0)
        self.assertEqual(self.output_bytes(), before)
        self.record["units"][1]["translation"] = "已审校的测试页"
        self.record["units"][0]["translation"] = "更新后的标题"
        self.write_record()
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('<h1>已审校的测试页</h1>', (self.site / "fixture.html").read_text(encoding="utf-8"))
        self.assertIn('<title>更新后的标题</title>', (self.site / "fixture.html").read_text(encoding="utf-8"))

    def test_changed_english_negation_fails_without_overwriting_outputs(self):
        self.build()
        before = self.output_bytes()
        (self.english / "fixture.html").write_text(ENGLISH.replace("must not", "must"), encoding="utf-8")
        result = self.generate("--english-dir", str(self.english))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("English unit 2 changed", result.stderr)
        self.assertEqual(self.output_bytes(), before)

    def test_changed_example_code_fails_without_overwriting_outputs(self):
        self.build()
        before = self.output_bytes()
        (self.english / "fixture.html").write_text(ENGLISH.replace('"a  b"', '"a b"'), encoding="utf-8")
        result = self.generate("--english-dir", str(self.english))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("code examples changed", result.stderr)
        self.assertEqual(self.output_bytes(), before)

    def test_removed_or_reordered_placeholders_fail(self):
        self.build()
        before = self.output_bytes()
        original = self.record["units"][2]["translation"]
        for changed in [original.replace("§2§", ""),
                        original.replace("§0§", "REPLACE").replace("§1§", "§0§").replace("REPLACE", "§1§")]:
            self.record["units"][2]["translation"] = changed
            self.write_record()
            result = self.generate()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Placeholders", result.stderr)
            self.assertEqual(self.output_bytes(), before)

    def test_empty_translation_fails(self):
        self.build()
        before = self.output_bytes()
        self.record["units"][2]["translation"] = ""
        self.write_record()
        result = self.generate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("empty translation", result.stderr)
        self.assertEqual(self.output_bytes(), before)

    def test_changed_tooltip_fails(self):
        self.build()
        before = self.output_bytes()
        (self.english / "fixture.html").write_text(ENGLISH.replace('title="Figure"', 'title="New figure"'), encoding="utf-8")
        result = self.generate("--english-dir", str(self.english))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("English label", result.stderr)
        self.assertEqual(self.output_bytes(), before)

    def test_every_page_is_validated_before_any_is_written(self):
        self.build()
        before = self.output_bytes()
        bad = dict(self.record, page="z-invalid.html")
        (self.translations / "z-invalid.json").write_text(json.dumps(bad), encoding="utf-8")
        (self.english / "z-invalid.html").write_text(ENGLISH.replace("A fixture", "Different fixture"), encoding="utf-8")
        result = self.generate("--english-dir", str(self.english))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output_bytes(), before)

    def test_full_book_regenerates_from_english_and_handles_mixed_rebuilds(self):
        # The checked-in original English revision is an independent baseline.
        sources = sorted((ROOT / "translation" / "zh-CN").glob("*.json"))
        revision = json.loads(sources[0].read_text(encoding="utf-8"))["source_revision"]
        if subprocess.run(["git", "cat-file", "-e", revision], cwd=ROOT, capture_output=True).returncode:
            self.skipTest("Original English revision is unavailable in this checkout")
        records = self.base / "book-translations"
        english = self.base / "book-english"
        site = self.base / "book-site"
        for directory in [records, english, site]: directory.mkdir()
        for path in sources:
            record = json.loads(path.read_text(encoding="utf-8"))
            (records / path.name).write_bytes(path.read_bytes())
            original = subprocess.check_output(["git", "show", f"{revision}:site/{record['page']}"], cwd=ROOT).decode("utf-8")
            (english / record["page"]).write_text(original, encoding="utf-8", newline="\n")
            self.assertEqual(code_fragments(original), code_fragments(
                (ROOT / "site" / record["page"]).read_text(encoding="utf-8")), record["page"])
        self.site, self.translations = site, records
        result = self.generate("--english-dir", str(english))
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in sources:
            name = path.stem + ".html"
            self.assertEqual(snapshot((site / name).read_text(encoding="utf-8")),
                             snapshot((ROOT / "site" / name).read_text(encoding="utf-8")), name)
        before = self.output_bytes()
        # Simulate an incremental Dart build: one English page, all others Chinese.
        (site / "scanning.html").write_bytes((english / "scanning.html").read_bytes())
        result = self.generate("--rebuilt-site")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output_bytes(), before)
        self.assertEqual(len(list(site.glob("*.html"))), 41)


if __name__ == "__main__":
    unittest.main(verbosity=2)
