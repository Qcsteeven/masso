from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import check_coursework as checker
from reporting import Report


DOC = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p/></w:body></w:document>'


class RunnerTests(unittest.TestCase):
    def test_report_shows_most_severe_result_per_rule_and_all_issues(self):
        r = Report()
        r.add("Нумерация", "pass", "Оглавление", "Есть ссылки")
        r.add("Нумерация", "fail", "С. 4", "<script>в тексте</script>")
        r.add("Нумерация", "fail", "С. 5", "Отсутствует лист")
        self.assertEqual(r.summary()["fail"], 1)
        self.assertEqual(r.summary()["pass"], 0)
        self.assertIn("&lt;script&gt;", r.as_html())
        self.assertIn("Отсутствует лист", r.as_html())

    def test_pdf_export_failure_preserves_docx_checks(self):
        with TemporaryDirectory() as folder:
            source = Path(folder, "Записка.docx")
            with ZipFile(source, "w") as z:
                z.writestr("word/document.xml", DOC)
            original = source.read_bytes()
            with patch.object(checker, "export_copy", return_value=(None, "Редактор недоступен")):
                r = checker.verify(source)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(r.inputs["Печатная версия"], "Редактор недоступен")
            self.assertTrue(any(f.status=="review" and "PDF" in f.rule for f in r.findings))
            self.assertTrue(any(f.status=="fail" for f in r.findings))

    def test_report_path_cannot_overwrite_coursework(self):
        with TemporaryDirectory() as directory:
            f = Path(directory, "Курсовая.docx")
            f.touch()
            with self.assertRaises(ValueError):
                checker.paths_ok(f, None, f, None)

    def test_invalid_input_does_not_create_report(self):
        with TemporaryDirectory() as directory:
            f = Path(directory, "Повреждённый.docx")
            f.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                checker.verify(f)
            self.assertEqual(list(Path(directory).iterdir()), [f])
