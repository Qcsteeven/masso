"""Сопоставление печатных объектов PDF с исходной пояснительной запиской."""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from zipfile import ZipFile

import pdfplumber
from lxml import etree
from pdfminer.pdftypes import resolve1


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MM = 72 / 25.4
TOL = 1 * MM  # допуск на координаты глифов, толщину линий и округление при экспорте
NUM = r"(?:[А-ЯЁA-Z]\.)?\d+(?:\.\d+)*"
TABLE = re.compile(rf"^(Таблица|Продолжение\s+таблицы)\s+({NUM})(?![\w.])", re.I)
FIGURE = re.compile(rf"^Рисунок\s+({NUM})(?![\w.])\s*(?=[-–—]|\(\s*лист\b|$)", re.I)
SHEET = re.compile(r"\bлист\s+(\d+)(?:\s+из\s+(\d+))?\b", re.I)
TOC_TITLE = {"содержание", "оглавление"}
STRUCTURAL = {"введение", "заключение", "списокиспользованныхисточников",
              "определенияобозначенияисокращения"}
RULES = {
    "match": "PDF.MATCH · Соответствие DOCX и PDF",
    "size": "PDF.SIZE · Формат листов, СТО 5.4.1",
    "bounds": "PDF.BOUNDS · Границы печатного содержания, СТО 5.4.1.3",
    "numbers": "PDF.NUMBERS · Сквозные номера страниц, СТО 5.4.3",
    "toc": "PDF.TOC · Страницы в содержании, СТО 5.4.2",
    "sections": "PDF.SECTIONS · Начало разделов, СТО 5.4.2",
    "tables": "PDF.TABLES · Части, строки и заголовки таблиц, СТО 5.7.1–5.7.8",
    "figures": "PDF.FIGURES · Рисунок и подпись на листе, СТО 5.5.3",
}


def norm(value):
    """Игнорируем пробелы, мягкие переносы и вариант типографского знака."""
    text = unicodedata.normalize("NFKC", value or "").casefold()
    return re.sub(r"[\s\u00ad\u200b]+", "", text).translate(str.maketrans("‑–—", "---"))


def letters(value):
    return "".join(c for c in norm(value) if c.isalnum())


def paragraph(node):
    return "".join("\t" if item.tag == W + "tab" else item.text or ""
                   for item in node.iter(W + "t", W + "tab")
                   if item.tag != W + "tab" or item.getparent().tag == W + "r").strip()


def attr(node, path, default=""):
    child = node.find(path.replace("w:", W))
    return child.get(W + "val", default) if child is not None else default


def body_blocks(node):
    for child in node:
        if child.tag in (W + "p", W + "tbl"):
            yield child
        elif child.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
            yield from body_blocks(child)


def source_rows(table):
    result = []
    nhead = 0
    for i, row in enumerate(table.findall(W + "tr")):
        cells = []
        for cell in row.findall(W + "tc"):
            value = " ".join(paragraph(p) for p in cell.iter(W + "p"))
            cells.append(norm(value))
            span = int(attr(cell, "w:tcPr/w:gridSpan", "1"))
            cells.extend([""] * max(0, span - 1))
        result.append(tuple(cells))
        flag = row.find(f"{W}trPr/{W}tblHeader")
        if i == nhead and flag is not None and flag.get(W + "val", "1") not in ("false", "off", "0"):
            nhead += 1
    return result, nhead or 1


@dataclass
class SourceTable:
    title: str
    header: list
    rows: list = field(default_factory=list)
    parts: list = field(default_factory=list)


@dataclass
class Source:
    full_text: str = ""
    paragraphs: list = field(default_factory=list)
    headings: list = field(default_factory=list)
    toc: list = field(default_factory=list)
    tables: dict = field(default_factory=dict)
    figures: list = field(default_factory=list)
    mirror: bool = False


def source_document(docx):
    with ZipFile(docx) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        styles = {}
        if "word/styles.xml" in package.namelist():
            for st in etree.fromstring(package.read("word/styles.xml")).findall(W + "style"):
                styles[st.get(W + "styleId")] = st
        src = Source(full_text="".join(letters(paragraph(p)) for p in document.iter(W + "p")))
        if "word/settings.xml" in package.namelist():
            setting = etree.fromstring(package.read("word/settings.xml")).find(W + "mirrorMargins")
            src.mirror = setting is not None and setting.get(W + "val", "1") not in ("false", "off", "0")
    pending_table = None
    drawing_sizes = []
    in_toc = False
    for node in body_blocks(document.find(W + "body")):
        if node.tag == W + "tbl":
            if pending_table:
                kind, number, title = pending_table
                rows, nhead = source_rows(node)
                if rows:
                    table = src.tables.setdefault(number, SourceTable(title, rows[:nhead]))
                    table.parts.append((kind, rows[:nhead]))
                    table.rows.extend(rows[nhead:] if rows[:nhead] == table.header
                                      or kind.casefold() == "таблица" else rows)
            pending_table = None
            drawing_sizes = []
            continue
        txt = paragraph(node)
        for extent in node.xpath('.//*[local-name()="drawing"]/*/*[local-name()="extent"]'):
            drawing_sizes.append((int(extent.get("cx")) / 12700, int(extent.get("cy")) / 12700))
        if not txt:
            continue
        key = letters(txt)
        sid = attr(node, "w:pPr/w:pStyle")
        style = styles.get(sid)
        name = attr(style, "w:name").casefold() if style is not None else ""
        level = attr(node, "w:pPr/w:outlineLvl")
        seen = set()
        while style is not None and not level and sid not in seen:
            seen.add(sid)
            level = attr(style, "w:pPr/w:outlineLvl")
            sid = attr(style, "w:basedOn")
            style = styles.get(sid)
        if key in TOC_TITLE:
            in_toc = True
            src.headings.append((txt, 0))
            continue
        toc_line = re.match(r"^(.*?)(?:\t+|[.…·]{2,}|\s+)(\d+)\s*$", txt, re.S)
        if toc_line and (in_toc or re.match(r"(toc|оглавление)\s*\d", name)):
            src.toc.append((toc_line[1].strip(" .…\t"), int(toc_line[2])))
            continue
        in_toc = False
        m = TABLE.match(txt)
        if m and (m[1].casefold().startswith("продолжение") or not txt[m.end():].strip() or
                  re.match(r"\s*[-–—]", txt[m.end():])):
            pending_table = (m[1], m[2].upper(), txt)
            drawing_sizes = []
            continue
        pending_table = None
        if FIGURE.match(txt):
            src.figures.append((txt, drawing_sizes))
        elif ((level.isdigit() and int(level) < 9) or key in STRUCTURAL
              or re.fullmatch(r"приложение[а-я]", key)):
            src.headings.append((txt, int(level) if level.isdigit() and int(level) < 9 else 0))
        elif len(key) >= 12:
            src.paragraphs.append(txt)
        drawing_sizes = []
    return src


def box(obj):
    return tuple(obj[key] for key in ("x0", "top", "x1", "bottom"))


@dataclass
class PrintedTable:
    page: int
    box: tuple
    rows: list


@dataclass
class Page:
    n: int
    w: float
    h: float
    lines: list
    footers: list
    images: list
    tables: list
    bounds: list


def printed_page(page, n):
    # ONLYOFFICE также рисует растры заливкой Pattern, содержащей Image XObject.
    patterns = resolve1(page.page_obj.resources.get("Pattern", {})) or {}
    named_images = set()
    for name, ref in patterns.items():
        pattern = resolve1(ref)
        resources = resolve1(pattern.get("Resources", {})) or {}
        objects = resolve1(resources.get("XObject", {})) or {}
        if any(str(resolve1(obj).get("Subtype")) == "/'Image'" for obj in objects.values()):
            named_images.add(name)
    images = [box(x) for x in page.images]
    images.extend(box(r) for r in page.rects if r.get("fill") and
                  isinstance(r.get("non_stroking_color"), str) and r["non_stroking_color"] in named_images)
    images = sorted(set(images), key=lambda b: b[1])
    lines = page.extract_text_lines(return_chars=False)
    footers = [line for line in lines if line["text"].strip().isdigit() and
               line["top"] > page.height - 20 * MM - TOL]
    body = [line for line in lines if line not in footers]
    tables = []
    for table in page.find_tables():
        rows = [tuple(norm(c) for c in r) for r in table.extract()]
        if rows:
            tables.append(PrintedTable(n, table.bbox, rows))
    bounds = [(box(x), "текст") for x in body]
    bounds += [(b, "изображение") for b in images]
    for obj in page.lines + page.rects + page.curves:
        # Белая подложка страницы не задаёт границу напечатанного содержимого.
        white = (1, (1, 1, 1), (0, 0, 0, 0))
        if ((obj.get("stroke") and obj.get("stroking_color") not in white) or
                (obj.get("fill") and obj.get("non_stroking_color") not in white)):
            bounds.append((box(obj), "графика"))
    return Page(n, page.width, page.height, body, footers, images, tables, bounds)


def where(p):
    return f"PDF, с. {p}"


def skipped(report, reason):
    report.add(RULES["match"], "review", "DOCX / PDF", reason,
               "Экспортируйте окончательную версию DOCX в PDF с текстовым слоем.")
    for key in RULES:
        if key == "match":
            continue
        report.add(RULES[key], "review", "PDF", "Проверка отложена. " + reason)


def same_document(src, pages):
    if not pages:
        return "В PDF нет страниц."
    page_texts = [letters(" ".join(l["text"] for l in p.lines)) for p in pages]
    for p, txt in zip(pages, page_texts):
        if not txt:
            return f"На с. {p.n} отсутствует распознаваемый основной текст. Возможен скан или пустой лист."
    # Проверяем каждое доступное повествовательное предложение/абзац по порядку.
    # Выносим отдельно подписи, ТОС и ячейки: их искажения диагностируются по координатам ниже.
    text = "".join(page_texts)
    anchors = src.paragraphs
    if not anchors:
        anchors = [title for title, _ in src.headings] or [title for title, _ in src.figures]
    if not anchors:
        anchors = [table.title for table in src.tables.values()]
    if not anchors:
        return "В DOCX не найдены текстовые фрагменты для надёжного сопоставления."
    cursor = 0
    for value in anchors:
        anchor = letters(value)
        pos = text.find(anchor, cursor)
        if pos < 0:
            return f"В PDF не подтверждён текст DOCX в исходном порядке: «{value[:105]}». Возможна другая редакция или ошибка извлечения."
        cursor = pos + len(anchor)
    seen = {}
    for p, txt in zip(pages, page_texts):
        if len(txt) >= 100 and txt in seen:
            return f"С. {p.n} повторяет весь печатный текст с. {seen[txt]}. Соответствие необходимо подтвердить."
        seen[txt] = p.n
        for line in p.lines:
            raw = line["text"]
            value = re.sub(r"^\d+", "", letters(raw))
            if (len(value) < 25 or value in src.full_text or FIGURE.match(raw) or
                    TABLE.match(raw) or re.search(r"[.·…]{2,}\s*\d+$", raw)):
                continue
            # В таблице строки разных ячеек часто перемежаются при извлечении.
            if any(t.box[1] <= baseline_center(line) <= t.box[3] and
                   t.box[0] <= line["x0"]+TOL <= t.box[2] for t in p.tables):
                continue
            return (f"На с. {p.n} найден текст, отсутствующий в DOCX: «{raw[:105]}». "
                    "Возможна другая редакция или сложный порядок чтения.")
    return None


def margins(page, src, masso):
    left, right = (10, 30) if src.mirror and not masso and page.n % 2 == 0 else (30, 10)
    return left * MM, 15 * MM, page.w - right * MM, page.h - 20 * MM


def record(report, key, issues, success, condition=True):
    for status, location, detail, fix in issues:
        report.add(RULES[key], status, location, detail, fix)
    if not issues:
        report.add(RULES[key], "pass" if condition else "na", "PDF", success)


def geometry(src, pages, report):
    size, bounds, numbers = [], [], []
    toc_page = next((p.n for p in pages if any(letters(l["text"]) in TOC_TITLE for l in p.lines)), None)
    for p in pages:
        if any(abs(real / MM - want) > 1 for real, want in zip(sorted((p.w, p.h)), (210, 297))):
            a3 = all(abs(real / MM - want) <= 1 for real, want in zip(sorted((p.w, p.h)), (297, 420)))
            optional = a3 and not report.masso
            fix = ("Сверьте назначение материала и возможность складывания листа до А4."
                   if optional else "Задайте А4 в этом разделе и проверьте параметры экспорта.")
            size.append(("review" if optional else "fail", where(p.n),
                         f"Размер листа {p.w/MM:.1f} × {p.h/MM:.1f} мм.", fix))
        m = margins(p, src, report.masso)
        for i, side in enumerate(("слева", "сверху", "справа", "снизу")):
            outside, item = max((((m[i] - b[i]) if i < 2 else (b[i] - m[i]), kind)
                                 for b, kind in p.bounds), default=(0, ""))
            if outside > TOL:
                form = item == "графика" and (p.n == 1 or
                         (toc_page is not None and p.n < toc_page and
                          any("задание" in l["text"].casefold() for l in p.lines)))
                fix = ("Сверьте линии бланка с утверждённой формой."
                       if form else "Сверьте смещение объекта, ширину таблицы и поля раздела.")
                bounds.append(("review" if form else "fail", where(p.n),
                               f"{item.capitalize()} выходит за границу {side} на {outside/MM:.1f} мм.", fix))
        f = p.footers
        if p.n == 1 and f:
            numbers.append(("fail", where(1), "Внизу титула напечатан номер " + f[0]["text"] + ".",
                            "Скройте номер на титульном листе."))
        if p.n > 1:
            if len(f) != 1 or f[0]["text"] != str(p.n):
                actual = ", ".join(line["text"] for line in f) or "отсутствует"
                numbers.append(("fail", where(p.n), f"Ожидается номер {p.n} в нижнем поле, обнаружено: {actual}.",
                                "Проверьте поле PAGE и продолжение нумерации раздела."))
            elif abs((f[0]["x0"] + f[0]["x1"] - p.w) / 2) > TOL:
                numbers.append(("fail", where(p.n), "Номер смещён от центра физического листа.",
                                "Выровняйте номер относительно ширины листа."))
    record(report, "size", size, f"Измерены все {len(pages)} листов, формат А4.")
    record(report, "bounds", bounds, f"На {len(pages)} листах измерены границы текста и графики с допуском 1 мм.")
    record(report, "numbers", numbers, f"Проверены сквозной счёт с титула и центрирование номеров на {len(pages)} листах.")


def positions(pages, title, *, toc=False, excluded=(), numbered=False):
    """Находим полную подпись или заголовок, в том числе в нескольких строках."""
    want = norm(title)
    result = []
    for p in pages:
        for i, line in enumerate(p.lines):
            if (p.n, i) in excluded:
                continue
            value = ""
            for j in range(i, len(p.lines)):
                if (p.n, j) in excluded:
                    break
                value += norm(p.lines[j]["text"])
                # Word может добавить номер раздела автоматически из numPr.
                test = re.sub(r"^\d+(?:\.\d+)*\.?", "", value) if numbered and not want[:1].isdigit() else value
                if toc:
                    m = re.fullmatch(re.escape(want) + r"[.…·]*(\d+)", test)
                    if m:
                        result.append((p, i, j, int(m[1])))
                        break
                elif test == want:
                    result.append((p, i, j, None))
                    break
                if not want.startswith(test) and not (toc and test.startswith(want)):
                    break
                if len(test) > len(want) + 300:
                    break
    return result


def headings(src, pages, report):
    toc_issues, section_issues = [], []
    occupied = set()
    toc_positions = {}
    title_pages = [p.n for p in pages if any(letters(l["text"]) in TOC_TITLE for l in p.lines)]
    lookup_pages = [p for p in pages if title_pages and p.n >= title_pages[0]]
    last_page = title_pages[0] if title_pages else 0
    for title, cached in src.toc:
        hits = positions([p for p in lookup_pages if p.n in (last_page, last_page+1)], title,
                         toc=True, excluded=occupied, numbered=True)
        if len(hits) != 1:
            toc_issues.append(("review", where(last_page) if last_page else "PDF",
                               f"Не распознана однозначно строка содержания «{title}».",
                               "Сверьте печатную формулировку, перенос и номер вручную."))
            continue
        page, i, j, printed = hits[0]
        last_page = page.n
        occupied.update((page.n, line) for line in range(i, j + 1))
        toc_positions[norm(title)] = (page, printed)
        if cached != printed:
            toc_issues.append(("fail", where(page.n), f"«{title}»: в DOCX стоит {cached}, в PDF напечатано {printed}.",
                               "Обновите содержание и повторите экспорт."))
    for p in lookup_pages:
        if p.n > last_page:
            break
        for i, line in enumerate(p.lines):
            if (p.n, i) not in occupied and re.search(r"[.·…]{2,}\s*\d+\s*$", line["text"]):
                toc_issues.append(("review", where(p.n), f"Не сопоставлена строка содержания «{line['text'][:90]}».",
                                   "Сверьте её с заголовком в исходнике."))
    # Раздел/подраздел после содержания должен иметь собственную запись.
    toc_keys = {norm(title) for title, _ in src.toc}
    in_body = False
    for title, level in src.headings:
        if letters(title) in TOC_TITLE:
            in_body = True
        elif in_body and level in (0, 1) and src.toc and norm(title) not in toc_keys:
            matches = positions(pages, title, excluded=occupied, numbered=True)
            loc = where(matches[0][0].n) if matches else "DOCX / PDF"
            toc_issues.append(("fail", loc, f"«{title}»: для заголовка не найдена строка в содержании.",
                               "Добавьте раздел или подраздел в содержание и обновите номера страниц."))
    all_titles = dict.fromkeys(title for title, _ in src.toc + src.headings)
    main_sections = {norm(t) for t, level in src.headings if level == 0}
    main_sections.update(norm(t) for t, _ in src.toc if re.match(r"^\d+\s+\D", t)
                         or letters(t) in STRUCTURAL)
    for title in all_titles:
        key = norm(title)
        hits = positions(pages, title, excluded=occupied, numbered=True)
        check_toc = key in toc_positions
        check_section = key in main_sections
        if not (check_toc or check_section):
            continue
        if len(hits) != 1:
            loc = where(toc_positions[key][0].n) if check_toc else "PDF"
            issue = ("review", loc, f"Для заголовка «{title}» найдено мест в основном тексте: {len(hits)}.",
                     "Сверьте полный заголовок и его фактическую страницу.")
            if check_toc:
                toc_issues.append(issue)
            if check_section:
                section_issues.append(issue)
            continue
        p, i, _, _ = hits[0]
        if check_toc and toc_positions[key][1] != p.n:
            source_page, printed = toc_positions[key]
            toc_issues.append(("fail", where(source_page.n),
                               f"«{title}»: в содержании {printed}, фактическая страница {p.n}.",
                               "Обновите поля содержания после окончательной вёрстки."))
        if check_section and (i > 0 or any(b[3] <= p.lines[i]["top"] for b in p.images)):
            section_issues.append(("fail", where(p.n), f"Перед началом раздела «{title}» на этом листе есть материал.",
                                   "Начните раздел с нового листа."))
    if not src.toc:
        toc_issues.append(("review", "DOCX / PDF", "Не распознаны строки содержания с номерами страниц.",
                           "Сверьте содержание с фактическими страницами."))
    if not main_sections:
        section_issues.append(("review", "DOCX / PDF", "Не распознаны заголовки основных разделов.",
                               "Проверьте уровни структуры и начало каждого раздела."))
    record(report, "toc", toc_issues, f"Сверены формулировки и фактические страницы {len(src.toc)} строк содержания.")
    record(report, "sections", section_issues, f"На новом листе начинаются разделы: {len(main_sections)}.")



def baseline_center(line):
    return (line["top"] + line["bottom"]) / 2


def table_captions(page):
    result = []
    for i, line in enumerate(page.lines):
        text = line["text"]
        m = TABLE.match(text)
        if m and (m[1].casefold().startswith("продолжение") or
                  not text[m.end():].strip() or re.match(r"\s*[-–—]", text[m.end():])):
            result.append((i, m[1], m[2].upper()))
    return result


def row_differences(expected, printed, num, pages, issues):
    if expected == printed:
        return
    matcher = SequenceMatcher(a=expected, b=printed, autojunk=False)
    for change, i, j, k, l in matcher.get_opcodes():
        if change == "equal":
            continue
        at = pages[min(k, len(pages) - 1)] if pages else "?"
        end = pages[l - 1] if l > k and pages else at
        loc = where(at) if at == end else where(f"{at}–{end}")
        sample = expected[i] if i < j else printed[k]
        value = " | ".join(sample)[:90]
        issues.append(("review", loc, f"Таблица {num}, строка данных {i+1} («{value}»). "
                       f"DOCX: {j-i} строк, распознано в PDF: {l-k}. Возможны перенос строки или сложные ячейки.",
                       "Сверьте содержимое и границы строк в печатной таблице."))
        if i + 1 == j and l - k == 2 and pages[k] != pages[k+1]:
            first, second = printed[k:k+2]
            if len(first) == len(second) == len(sample) and tuple(a+b for a,b in zip(first,second)) == sample:
                issues[-1] = ("fail", loc, f"Строка данных {i+1} таблицы {num} разорвана между страницами.",
                              "Перенесите строку целиком на следующий лист.")


def tables(src, pages, report):
    issues = []
    assigned = defaultdict(list)
    # Идентичность строк важнее номера ближайшей подписи: неверная надпись
    # над продолжением не должна менять принадлежность самой таблицы.
    votes = defaultdict(set)
    for number, spec in src.tables.items():
        for row in spec.rows + spec.header:
            votes[row].add(number)
    for page in pages:
        labels = table_captions(page)
        used = set()
        for table in sorted(page.tables, key=lambda t: t.box[1]):
            nearby = [lab for lab in labels if lab[0] not in used and
                      0 <= table.box[1] - baseline_center(page.lines[lab[0]]) < 110]
            label = max(nearby, key=lambda lab: lab[0], default=None)
            counts = Counter(number for row in table.rows for number in votes.get(row, ()))
            top = max(counts.values(), default=0)
            candidates = [number for number, count in counts.items() if count == top]
            if len(candidates) == 1:
                number = candidates[0]
            elif label and label[2] in src.tables and (not candidates or label[2] in candidates):
                number = label[2]
            elif candidates:
                issues.append(("review", where(page.n), f"Строки физической таблицы совпали с таблицами {', '.join(candidates)}.",
                               "Сверьте принадлежность этой части и надпись над ней."))
                continue
            else:
                continue  # ненумерованные формы и служебные сетки не считаются таблицами основной части
            if label:
                used.add(label[0])
            assigned[number].append((page, table, label))
        for i, _, num in labels:
            if i not in used:
                issues.append(("review", where(page.n),
                               f"Под надписью «{page.lines[i]['text']}» не сопоставлена сетка таблицы.",
                               "Сверьте страницу начала таблицы и её границы."))
    for num, spec in src.tables.items():
        parts = assigned[num]
        if not parts:
            issues.append(("review", "DOCX / PDF", f"Не распознаны строки таблицы {num}.",
                           "Сверьте в PDF физические строки, заголовок и расположение подписи."))
            continue
        printed, row_pages = [], []
        first_rows = parts[0][1].rows
        number_rows = [r for r in first_rows[:len(spec.header)+1]
                       if r and all(c.isdigit() for c in r) and list(map(int, r)) == list(range(1, len(r)+1))]
        for idx, (p, table, label) in enumerate(parts):
            kind = "Продолжение таблицы" if idx else "Таблица"
            target = f"{kind} {num}"
            if not label or (norm(label[1]), label[2]) != (norm(kind), num):
                found = p.lines[label[0]]["text"] if label else "надпись отсутствует"
                issues.append(("fail", where(p.n), f"Над частью таблицы {num} ожидается «{target}», обнаружено: {found}.",
                               "Поставьте над этой частью надпись с исходным номером на том же листе."))
            else:
                i = label[0]
                between = [l for l in p.lines[i:] if baseline_center(l) <= table.box[1]]
                actual = norm("".join(l["text"] for l in between))
                expected = norm(target if idx else spec.title)
                if actual != expected:
                    issues.append(("fail", where(p.n), f"Название или текст между надписью «{target}» и таблицей отличается от ожидаемого.",
                                   "Расположите полную подпись непосредственно над таблицей."))
                if abs(p.lines[i]["x0"] - margins(p, src, report.masso)[0]) > TOL:
                    issues.append(("fail", where(p.n), f"Надпись «{target}» смещена от левого поля.",
                                   "Уберите красную строку и выровняйте подпись слева."))
            if table.rows[:len(spec.header)] == spec.header:
                data = table.rows[len(spec.header):]
            elif idx and not report.masso and table.rows[:1] and table.rows[0] in number_rows:
                data = table.rows[1:]
            else:
                data = table.rows
                issues.append(("fail", where(p.n), f"В начале части таблицы {num} не найдена исходная головка.",
                               "Повторите строки заголовков над данными этой части."))
            printed.extend(data)
            row_pages.extend([p.n] * len(data))
        row_differences(spec.rows, printed, num, row_pages, issues)
    record(report, "tables", issues,
           (f"Таблиц: {len(src.tables)}, печатных частей: {sum(map(len, assigned.values()))}. "
            "Сопоставлены строки, головки и надписи над каждой частью.")
           if src.tables else "В DOCX не распознаны нумерованные таблицы.", bool(src.tables))


def figures(src, pages, report):
    issues, used = [], set()
    sheets = defaultdict(list)
    sheet_counts = Counter((FIGURE.match(t)[1].upper(), int(m[1])) for t, _ in src.figures
                           if (m := SHEET.search(t)))
    report.figure_pages = {}
    for title, sizes in src.figures:
        hits = positions(pages, title)
        if len(hits) != 1:
            alternatives = [p.n for p in pages if any(l["text"].startswith(title.split(" – ")[0] + " ")
                                                       for l in p.lines)]
            loc = where(", ".join(map(str, alternatives))) if alternatives else "DOCX / PDF"
            issues.append(("review", loc, f"Для полной подписи «{title}» найдено совпадений: {len(hits)}.",
                           "Сверьте номер, наименование и обозначение листа с DOCX."))
            continue
        p, i, j, _ = hits[0]
        first = p.lines[i]
        sheet = SHEET.search(title)
        if sheet:
            num = FIGURE.match(title)[1].upper()
            if sheet_counts[(num, int(sheet[1]))] == 1:
                report.figure_pages[(num, int(sheet[1]))] = p.n
            sheets[num].append(
                (p.n, int(sheet[1]), int(sheet[2]) if sheet[2] else None))
        # Не используем повторно картинку под другой подписью на том же листе.
        above = [b for b in p.images if (p.n, b) not in used and b[3] <= first["top"] + 1
                 and not any(l["top"] >= b[3]+1 and l["bottom"] <= first["top"]-1 for l in p.lines[:i])]
        if not above:
            if p.images or any(q.images for q in pages[max(0,p.n-2):p.n+1]):
                status = "fail"
                detail = "Над подписью на этом листе нет отдельного изображения."
            else:
                status = "review"
                detail = "Не извлечён графический объект. Возможна векторная схема."
            issues.append((status, where(p.n), f"«{title}». {detail}",
                           "Проверьте наличие изображения непосредственно над подписью на том же листе."))
            continue
        if len(sizes) > 1 or len(above) > 1:
            issues.append(("review", where(p.n), f"«{title}». Подпись относится к группе графических объектов.",
                           "Сверьте состав группы, её границы и общий центр."))
            continue
        image = above[0]
        used.add((p.n, image))
        if sizes and any(abs(a-b) > TOL for a,b in zip(sizes[0], (image[2]-image[0], image[3]-image[1]))):
            issues.append(("review", where(p.n), f"«{title}». Печатные размеры изображения расходятся с размерами в DOCX.",
                           "Сверьте содержимое и масштаб изображения этого листа."))
        center = (image[0] + image[2]) / 2
        left, _, right, _ = margins(p, src, report.masso)
        if abs(center - (left + right)/2) > TOL:
            issues.append(("fail", where(p.n), f"«{title}». Рисунок и ось подписи смещены от центра полосы набора.",
                           "Проверьте горизонтальное положение изображения и подписи относительно полей."))
        for line in p.lines[i:j+1]:
            if abs((line["x0"] + line["x1"])/2 - center) > TOL:
                issues.append(("fail", where(p.n), f"«{title}». Строка подписи смещена относительно центра рисунка.",
                               "Выровняйте подпись по центру под рисунком."))
                break
    for num, parts in sheets.items():
        ordered = sorted(parts)
        numbers = [part for _, part, _ in ordered]
        totals = {total for _, _, total in parts if total is not None}
        if numbers != list(range(1, len(parts)+1)) or (totals and totals != {len(parts)}):
            issues.append(("fail", where(", ".join(str(n) for n, _, _ in ordered)),
                           f"У рисунка {num} нарушена нумерация листов: {numbers}; указано всего {sorted(totals)}.",
                           "Сверьте порядок и общее число листов рисунка."))
    caption_count = sum(bool(FIGURE.match(l["text"])) for p in pages for l in p.lines)
    if caption_count != len(src.figures):
        issues.append(("review", "PDF", f"Подписей с номерами в DOCX: {len(src.figures)}, в PDF: {caption_count}.",
                       "Проверьте лишние и пропущенные подписи."))
    record(report, "figures", issues,
           (f"Сопоставлены {len(used)} изображений и их полные подписи, включая обозначения отдельных листов.")
           if src.figures else "В DOCX не распознаны подписи рисунков.", bool(src.figures))


def check(docx: Path, pdf: Path | None, report):
    report.figure_pages = {}
    if pdf is None or not pdf.is_file():
        skipped(report, "Итоговый PDF отсутствует.")
        return
    try:
        src = source_document(docx)
        pages = []
        with pdfplumber.open(pdf) as printed:
            for n, page in enumerate(printed.pages, 1):
                pages.append(printed_page(page, n))
                page.close()
        mismatch = same_document(src, pages)
    except Exception as exc:
        skipped(report, f"Не удалось прочитать DOCX или PDF: {type(exc).__name__}: {exc}")
        return
    if mismatch:
        skipped(report, mismatch)
        return
    report.add(RULES["match"], "pass", "DOCX / PDF",
               f"Текстовые ориентиры DOCX найдены в PDF в исходном порядке. Проверено листов: {len(pages)}. "
               "Совпадение содержимого иллюстраций и происхождение экспорта требуют отдельной сверки.")
    geometry(src, pages, report)
    headings(src, pages, report)
    tables(src, pages, report)
    figures(src, pages, report)
