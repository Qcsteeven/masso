import unittest

import print_layout as layout


class Report:
    masso = True

    def __init__(self):
        self.items = []

    def add(self, rule, status, where, detail, fix=""):
        self.items.append((status, where, detail))


def line(text, top=40, x0=85, x1=560):
    return dict(text=text, top=top, bottom=top + 14, x0=x0, x1=x1)


def page(n, lines=(), tables=(), images=()):
    return layout.Page(n, 595, 842, list(lines), [], list(images), list(tables), [])


class PrintLayoutTests(unittest.TestCase):
    def test_native_split_requires_caption_and_header_on_actual_second_page(self):
        header = [("код", "значение")]
        rows = [("а", "первая"), ("б", "вторая")]
        title = "Таблица 2 – Код"
        src = layout.Source(tables={"2": layout.SourceTable(title, header, rows)})
        first = page(4, [line(title)], [layout.PrintedTable(4, (85, 51, 560, 300), header + rows[:1])])
        second = page(5, [line("Продолжение таблицы 2")],
                      [layout.PrintedTable(5, (85, 51, 560, 300), header + rows[1:])])
        report = Report()
        layout.tables(src, [first, second], report)
        self.assertEqual(["pass"], [s for s, _, _ in report.items])

        second.lines[0]["text"] = "Продолжение таблицы 1"
        second.tables[0].rows = rows[1:]
        report = Report()
        layout.tables(src, [first, second], report)
        failures = [d for s, loc, d in report.items if s == "fail" and "с. 5" in loc]
        self.assertTrue(any("Продолжение таблицы 2" in d for d in failures))
        self.assertTrue(any("головка" in d for d in failures))

    def test_printed_cells_split_across_pages(self):
        issues = []
        layout.row_differences([("1", "опыт")], [("1", "оп"), ("", "ыт")], "7", [2, 3], issues)
        self.assertEqual(("fail", "PDF, с. 2–3"), issues[0][:2])

    def test_multisheet_caption_with_or_without_repeated_name(self):
        first = "Рисунок 7 – Общая схема (лист 1 из 2)"
        for second in ("Рисунок 7 (лист 2 из 2)", "Рисунок 7 – Подробная схема (лист 2 из 2)"):
            with self.subTest(second=second):
                src = layout.Source(figures=[(t, [(200, 100)]) for t in (first, second)])
                pages = [page(n, [line(t, 153, 225.85, 425.85)], images=[(225.85, 42, 425.85, 142)])
                         for n, t in [(8, first), (9, second)]]
                report = Report()
                layout.figures(src, pages, report)
                self.assertEqual(["pass"], [s for s, _, _ in report.items])
                self.assertEqual({("7", 1): 8, ("7", 2): 9}, report.figure_pages)
                pages[1].images = []
                report = Report()
                # Передаём документ с полной физической последовательностью страниц.
                all_pages = [page(n) for n in range(1, 8)] + pages
                layout.figures(src, all_pages, report)
                self.assertTrue(any(s == "fail" and loc == "PDF, с. 9" for s, loc, _ in report.items))

    def test_reverse_match_and_scan(self):
        prose = "Исходный содержательный абзац записки"
        src = layout.Source(full_text=layout.letters(prose), paragraphs=[prose])
        self.assertIsNone(layout.same_document(src, [page(1, [line(prose)])]))
        extra = "Фрагмент другой редакции без совпадения с запиской"
        self.assertIn("с. 2", layout.same_document(src, [page(1, [line(prose)]), page(2, [line(extra)])]))
        self.assertIn("скан", layout.same_document(src, [page(1, [line(prose)]), page(2)]))

    def test_toc_printed_number_and_section_break(self):
        title = "1 Объект автоматизации"
        src = layout.Source(toc=[(title, 2)], headings=[("Содержание", 0), (title, 0)])
        pages = [page(1, [line("Содержание"), line(title+"...2", 70)]), page(2),
                 page(3, [line("Завершение предыдущего раздела"), line(title, 140)])]
        report = Report()
        layout.headings(src, pages, report)
        self.assertTrue(any(s == "fail" and "фактическая страница 3" in d for s, _, d in report.items))
        self.assertTrue(any(s == "fail" and "Перед началом" in d for s, _, d in report.items))


if __name__ == "__main__":
    unittest.main()
