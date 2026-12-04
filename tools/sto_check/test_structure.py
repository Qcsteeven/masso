"""Regression tests for DOCX structure and references. No Word, PDF or external files needed."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from xml.etree import ElementTree as ET
from zipfile import ZipFile

if __package__:
    from . import structure as st
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import structure as st

W = st.W


def para(text="", drawing=False):
    p = ET.Element(W + "p")
    r = ET.SubElement(p, W + "r")
    ET.SubElement(r, W + "t").text = text
    if drawing:
        ET.SubElement(r, W + "drawing")
    return p


def table(header, body=("1", "2")):
    tbl = ET.Element(W + "tbl")
    for cells in (header, body):
        tr = ET.SubElement(tbl, W + "tr")
        for cell in cells:
            ET.SubElement(tr, W + "tc").append(para(cell))
    return tbl


class StructureTest(unittest.TestCase):
    def audit(self, content, books=("1 Автор. Труд. – 80 с.",), eskd=False,
              overview="1 Метод\t4", masso=False):
        document = ET.Element(W + "document")
        body = ET.SubElement(document, W + "body")
        blocks = ["Пояснительная записка", "Задание", "Содержание", "Введение\t4",
                  overview, "Заключение\t5", "Список использованных источников\t5",
                  "Введение", "1 Метод", *content, "Заключение", "Список использованных источников", *books]
        for x in blocks:
            body.append(para(x) if isinstance(x, str) else x)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.docx"
            with ZipFile(path, "w") as z:
                z.writestr("word/document.xml", ET.tostring(document))
            records = []
            report = SimpleNamespace(masso=masso, eskd=eskd, add=lambda *r: records.append(r))
            st.check(path, None, report)
        return records

    def test_valid_sheets_references_ranges_and_headers(self):
        sections = ["Из таблиц 1–2 и по рисунку 1 можно установить сведения [1; стр. 37–38].",
                    "Таблица 1", table(("Имя", "Роль")), "Продолжение таблицы 1",
                    table(("Имя", "Роль")), "Таблица 2 – Состав", table(("A", "B"))]
        for i in range(1, 4):
            sections.extend([para(drawing=True), "Рисунок 1" + (" – Эскиз" if i == 1 else "") + f" (лист {i} из 3)"])
        r = self.audit(sections, eskd=True)
        self.assertFalse([a for a in r if a[1] == "fail" or a[0] == st.SHEET_RULE], r)

    def test_standalone_title_changes_severity_with_document_profile(self):
        blocks = ["По рисунку 1 [1].", para(drawing=True), "Рисунок 1 – Схема (лист 1 из 2)",
                  para(drawing=True), "Рисунок 1 – Второе название (лист 2 из 2)"]
        for eskd, status in [(False, "review"), (True, "fail")]:
            with self.subTest(eskd=eskd):
                findings = [r for r in self.audit(blocks, eskd=eskd) if r[0] == st.SHEET_RULE]
                self.assertEqual([r[1] for r in findings], [status])
                self.assertIn("лист 2 из 2", findings[0][3])

    def test_duplicate_skipped_and_reordered_sheets(self):
        r = self.audit(["На рисунке 1 [1].", para(drawing=True), "Рисунок 1 – Схема (лист 1 из 4)",
                        para(drawing=True), "Рисунок 1 (лист 4 из 4)",
                        para(drawing=True), "Рисунок 1 (лист 2 из 4)",
                        para(drawing=True), "Рисунок 1 (лист 2 из 4)"])
        errors = [v[3] for v in r if "последовательность листов" in v[0] and v[1] == "fail"]
        self.assertTrue(any("повторены листы [2]" in s for s in errors))
        self.assertTrue(any("отсутствуют листы [3]" in s for s in errors))
        self.assertTrue(any("[1, 4, 2, 2]" in s for s in errors))

    def test_corrupt_reference_header_table_continuation_and_toc(self):
        r = self.audit(["В таблицах 1–2 указаны источники [1–2; стр. 12–14].",
                        "Таблица 1", table(("Name", "Date")), "Продолжение таблицы 1",
                        table(("X", "Y")), "Продолжение таблицы 9", table(("X", "Y"))],
                       overview="1 Методика\t4")
        errors = "\n".join(" ".join(a) for a in r if a[1] == "fail")
        for s in ("1 Методика", "Таблица 2", "Продолжение таблицы 9", "первая часть", "источник [2]"):
            self.assertIn(s, errors)
        self.assertNotIn("источник [14]", errors)

    def test_refs_in_cells_alphabetical_order_and_optional_numeric_headers(self):
        r = self.audit(["Сведения в таблице 1 приведены по /2/.", "Таблица 1",
                        table(("Имя", "Дата"), ("1", "2")), "Продолжение таблицы 1",
                        table(("1", "2"), ("[1, с. 13–17]", "тест"))],
                       books=["1 Антонов А. Текст.", "2 Борисов Б. Текст."])
        self.assertFalse([a for a in r if a[1] == "fail"], r)
        self.assertFalse([a for a in r if "порядок источников" in a[0] and a[1] != "pass"])

    def test_later_table_reference_is_not_a_preceding_mention(self):
        r = self.audit(["Таблица 1", table(("Код", "Имя")), "В таблице 1 указано значение [1]."])
        self.assertTrue(any("первая ссылка на таблицу" in a[0] and a[1] == "fail" for a in r))

    def test_book_link_and_page_requirements_apply_only_to_masso(self):
        books = ["1 И. Автор. Введение : учебное пособие. – 60 с. – DOI 10.1000/example.",
                 "2 М. Автор. Рукопись. – 15 с.", "3 Серия заданий : учебная презентация. – 20 с."]
        text = ["Абзац с книгой [1, с. 10, 12–14], затем та же книга без страницы [1].",
                "Иная работа [2] и презентация [3]."]
        for mode in (True, False):
            with self.subTest(masso=mode):
                records = self.audit(text, books, masso=mode)
                book_rules = [r for r in records if r[0].startswith("МАССО, указание автора")]
                if mode:
                    violations = [r for r in book_rules if r[1] == "fail"]
                    self.assertEqual(len(violations), 2, violations)
                    self.assertTrue(any("URL" in r[3] and "DOI" in r[3] for r in violations))
                    self.assertTrue(any("В ссылке [1]" in r[3] for r in violations))
                    self.assertTrue(any(r[1] == "review" and "[2]" in r[3] for r in book_rules))
                    self.assertFalse(any("[3]" in r[3] for r in book_rules))
                else:
                    self.assertFalse(book_rules)
                self.assertFalse(any("источник [14]" in r[3] for r in records))

    def test_word_list_start_override(self):
        numbering = ET.fromstring(f'''<w:numbering xmlns:w="{W[1:-1]}">
          <w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/>
          <w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
          <w:num w:numId="2"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0">
          <w:startOverride w:val="4"/></w:lvlOverride></w:num></w:numbering>''')
        word_lists = st.WordLists(numbering)
        self.assertEqual([word_lists.label("2", 0) for _ in range(2)], ["4.", "5."])


if __name__ == "__main__":
    unittest.main()
