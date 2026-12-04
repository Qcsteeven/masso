"""Read-only checks for the structure and cross-references of a Russian coursework DOCX."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ID = r"(?:[А-ЯЁ]\.)?\d+(?:\.\d+)*"
DASH = r"[-–—−]"
TOC, INTRO, END, ABBR, SOURCES = (
    "Содержание", "Введение", "Заключение", "Определения, обозначения и сокращения",
    "Список использованных источников",
)
APP = re.compile(r"Приложение\s+([А-ЯЁ])(?:\s*[(].*?[)])?", re.I)

NUM_HEADING = re.compile(r"^(\d+(?:\.\d+)*)(\.?)\s+(.+)$")
SECTIONS = ["Характеристика объекта автоматизации",
            "Формирование требований к автоматизированной системе",
            "Общесистемные проектные решения"]
SHEET = re.compile(r"\(\s*лист\s+(\d+)\s+из\s+(\d+)\s*\)", re.I)
CAPTION = re.compile(rf"^(Рисунок|Таблица|Продолжение таблицы)\s+({ID})(?![\w.]|\.\d)(.*)$", re.I)
OBJECT_WORD = r"(?:рисун(?:ок|ка|ке|ку|ком|ки|ков|кам|ками|ках)|таблиц(?:а|ы|е|у|ей|ею|ам|ами|ах)?|рис\.|табл\.)"
ITEM_TAIL = rf"(?:\s*(?:{DASH}|,|;|\b(?:и|по|до)\b)\s*(?:№\s*)?{ID})*"
OBJECT_REF = re.compile(rf"(?<!\w)({OBJECT_WORD})\s*(?:(?:от|с)\s+)?(?:№\s*)?({ID}{ITEM_TAIL})(?!\w)", re.I)
SHEET_RULE = "ГОСТ Р 2.105–2019, п. 6.9.7 — название на первом листе рисунка"


def clean(s):
    return " ".join(s.replace("\u00ad", "").split())


def value(element, path, default=None):
    item = element.find(path)
    return item.get(W + "val", default) if item is not None else default


def visible(p):
    """Preserve run adjacency, explicit spacing and cached results of Word fields."""
    if p.tag == W + "tbl":
        return "\n".join(visible(n) for n in p.iter(W + "p"))
    return "".join(n.text or "" if n.tag == W + "t" else "\t" if n.tag == W + "tab" else "\n"
                   for n in p.iter() if n.tag in (W + "t", W + "tab", W + "br", W + "cr"))


def body_blocks(container):
    for node in container:
        if node.tag in (W + "p", W + "tbl"):
            yield node
        elif node.tag in (W + "sdt", W + "sdtContent", W + "ins", W + "customXml", W + "moveTo"):
            yield from body_blocks(node)


@dataclass
class Block:
    i: int
    el: ET.Element
    text: str
    raw: str
    level: int | None
    style: str
    number: str
    art: bool

    @property
    def where(self):
        return f"DOCX, блок {self.i + 1}"

    @property
    def table(self):
        return self.el.tag == W + "tbl"


class WordLists:
    """Decimal list labels, which Word stores separately from paragraph text."""
    def __init__(self, root):
        abstracts = {a.get(W + "abstractNumId"): a for a in root.findall(W + "abstractNum")}
        self.levels = {}
        self.counts = defaultdict(dict)
        for num in root.findall(W + "num"):
            ident = num.get(W + "numId")
            abstract = abstracts.get(value(num, W + "abstractNumId"))
            if abstract is None:
                continue
            levels = {int(l.get(W + "ilvl")): l for l in abstract.findall(W + "lvl")}
            overrides = {int(o.get(W + "ilvl")): o for o in num.findall(W + "lvlOverride")}
            for depth in levels.keys() | overrides.keys():
                override = overrides.get(depth)
                level = override.find(W + "lvl") if override is not None else None
                if level is None:
                    level = levels.get(depth)
                if level is None:
                    continue
                start = value(level, W + "start", "1")
                if override is not None:
                    start = value(override, W + "startOverride", start)
                self.levels[ident, depth] = (int(start), value(level, W + "numFmt"),
                                              value(level, W + "lvlText", ""),
                                              int(value(level, W + "lvlRestart", str(depth))))

    def label(self, ident, depth):
        if (ident, depth) not in self.levels:
            return ""
        start, form, fmt, _ = self.levels[ident, depth]
        counts = self.counts[ident]
        for lvl in list(counts):
            if lvl > depth and 0 < self.levels[ident, lvl][3] and depth < self.levels[ident, lvl][3]:
                del counts[lvl]
        counts[depth] = counts.get(depth, start - 1) + 1
        if form != "decimal":
            return ""
        def field(m):
            level = int(m[1]) - 1
            return str(counts.get(level, self.levels.get((ident, level), (1,))[0]))
        return re.sub(r"%([1-9])", field, fmt)


def read_blocks(path):
    with ZipFile(path) as z:
        def xml(name):
            key = "word/" + name + ".xml"
            return ET.fromstring(z.read(key)) if key in z.namelist() else ET.Element("empty")
        styles = {s.get(W + "styleId"): s for s in xml("styles").findall(W + "style")}
        numbering = WordLists(xml("numbering"))
        body = xml("document").find(W + "body")
        if body is None:
            raise ValueError("В DOCX отсутствует word/document.xml или элемент w:body")
        blocks = []
        for i, el in enumerate(body_blocks(body)):
            raw = visible(el)
            sty = value(el, W + "pPr/" + W + "pStyle")
            chain, seen = [el], set()
            while sty in styles and sty not in seen:
                seen.add(sty)
                chain.append(styles[sty])
                sty = value(styles[sty], W + "basedOn")
            def prop(name):
                key = W + "pPr/" + name
                return next((v for x in chain if (v := value(x, key)) is not None), None)
            lev = prop(W + "outlineLvl")
            ident = prop(W + "numPr/" + W + "numId")
            depth = int(prop(W + "numPr/" + W + "ilvl") or 0)
            style_name = " ".join(value(x, W + "name", "") for x in chain[1:])
            art = any(n.tag in (W + "drawing", W + "pict", W + "object") for n in el.iter())
            blocks.append(Block(i, el, clean(raw), raw, int(lev) if lev is not None else None,
                                style_name, numbering.label(ident, depth), art))
    return blocks


def heading_text(b):
    if b.table:
        return ""
    return f"{b.number} {b.text}" if b.number else b.text


def structural(text):
    label = text.strip().rstrip(".").casefold()
    return next((h for h in (TOC, INTRO, END, ABBR, SOURCES) if h.casefold() == label), None)


def toc_line(b):
    if b.table:
        return None
    s = b.raw.strip()
    m = re.match(r"(.+?)(?:\t+|[.·…]{2,}\s*|\s+)(\d+)$", s, re.S)
    if m:
        return clean(m[1].rstrip(".·… \t")), int(m[2])
    instr = " ".join(n.text or "" for n in b.el.iter(W + "instrText"))
    if re.search(r"\bPAGEREF\b", instr, re.I) or re.search(r"\b(?:TOC|Оглавление)\s*\d", b.style, re.I):
        return b.text, None
    return None


def check_structure(blocks, report):
    positions = {}
    for b in blocks:
        if not b.table and (h := structural(heading_text(b))):
            positions.setdefault(h, b.i)
    titles = [b.i for b in blocks if re.fullmatch(r"пояснительная записка", b.text, re.I)]
    tasks = [b.i for b in blocks if re.fullmatch(r"(?:техническое\s+)?задание(?: на .{1,85})?", b.text, re.I)]
    milestones = {"Титульный лист": titles[0] if titles else None,
                  "Задание": tasks[0] if tasks else None,
                  **{h: positions.get(h) for h in (TOC, INTRO, END, SOURCES)}}
    found = -1
    for name, idx in milestones.items():
        rule = "СТО 5.4.2.1 — состав и порядок частей"
        if idx is None:
            report.add(rule, "review" if name in ("Титульный лист", "Задание") else "fail",
                       name, "Не найдено название в редактируемом тексте DOCX.",
                       "Проверить наличие части, в том числе в скане формы.")
        elif idx <= found:
            report.add(rule, "fail", blocks[idx].where, f"Нарушен порядок частей, «{name}» стоит раньше предыдущей.")
        else:
            report.add(rule, "pass", blocks[idx].where, name)
        if idx is not None:
            found = max(idx, found)
    if ABBR in positions and not positions.get(END, -1) < positions[ABBR] < positions.get(SOURCES, len(blocks)):
        report.add(rule, "fail", blocks[positions[ABBR]].where, "Список сокращений расположен вне установленного порядка.")
    toc = positions.get(TOC)
    toc_rows = []
    body_start = positions.get(INTRO)
    if toc is not None:
        for b in blocks[toc + 1:]:
            if not b.text:
                continue
            row = toc_line(b)
            if row is None:
                break
            toc_rows.append((b, *row))
    if body_start is None:
        body_start = toc_rows[-1][0].i + 1 if toc_rows else (toc + 1 if toc is not None else 0)
    headings, chapters, contexts, apps = [], [], {}, []
    chapter, appendix, current_heading = None, None, ()
    for b in blocks[body_start:]:
        h = heading_text(b)
        part = structural(h)
        app = APP.fullmatch(h)
        if app:
            appendix = app[1].upper()
            apps.append((b, appendix))
            headings.append((b, h))
        elif part:
            if part != TOC:
                headings.append((b, h))
            if part in (END, ABBR, SOURCES):
                chapter = None
        elif b.i < positions.get(END, positions.get(SOURCES, len(blocks))) and not appendix:
            m = NUM_HEADING.fullmatch(h)
            styled = b.level is not None and b.level < 9
            # Short numbered paragraphs with manually formatted headings are common.
            if m and (styled or (m[3][0].isupper() and len(h) <= 200 and not h.endswith((".", ";")))):
                seq = tuple(map(int, m[1].split(".")))
                if len(seq) == 1:
                    chapter = m[1]
                    chapters.append(m[3])
                if len(seq) <= 2:
                    headings.append((b, h))
                parent = seq[:-1]
                expected = (*parent, (current_heading[len(parent)] + 1
                                      if len(current_heading) > len(parent) and current_heading[:len(parent)] == parent else 1))
                if seq != expected or (parent and current_heading[:len(parent)] != parent):
                    report.add("СТО 5.4.2.6 — нумерация заголовков", "fail", b.where,
                               f"После {'.'.join(map(str, current_heading)) or 'начала'} следует {m[1]}.")
                current_heading = seq
                if m[2] or h.endswith("."):
                    report.add("СТО 5.4.2.6, 5.4.2.8 — точки в заголовке", "fail", b.where, h)
            elif styled and h:
                report.add("СТО 5.4.2.6 — номер заголовка", "review", b.where,
                           f"Распознан уровень структуры, не распознан десятичный номер: {h[:145]}.")
        if part and h != part:
            report.add("СТО 5.4.2.5 — запись структурного заголовка", "fail", b.where, f"«{h}», образец «{part}».")
        contexts[b.i] = (chapter, appendix)
    report.add("СТО 5.4.2.1 — основная часть", "pass" if chapters else "review", "Основная часть",
               f"Распознано нумерованных разделов: {len(chapters)}.")
    if report.masso:
        report.add("МАССО, задание по АСОИУ — три раздела", "pass" if chapters == SECTIONS else "fail",
                   "Основная часть", "Разделы по порядку: " + " | ".join(chapters))
        check_front(blocks, tasks[0] if tasks else None, toc, report)
    if toc is not None:
        check_toc(toc_rows, headings, report)
    for b, letter in apps:
        if SOURCES in positions and b.i < positions[SOURCES]:
            report.add("СТО 5.4.2.1 — порядок приложений", "fail", b.where,
                       f"Приложение {letter} стоит перед списком источников.")
    return body_start, positions.get(SOURCES), contexts


def check_front(blocks, task, toc, report):
    title_text = clean(" ".join(b.text for b in blocks[:task if task is not None else toc]))
    assignment = clean(" ".join(b.text for b in blocks[task:toc])) if task is not None else ""
    bounds = [("Титульный лист", title_text), ("Задание", assignment)]
    patterns = [
        ("Дисциплина «Проектирование АСОИУ»", r"\bПроектирование\s+АСОИУ\b"),
        ("Группа ИСИб-23-1", r"(?<!\w)ИСИб[-‑–]23[-‑–]1(?!\w)"),
        ("Руководитель Д. С. Шипицин", r"\b(?:Д\.\s*С\.\s*Шипицин|Шипицин\s+Д\.\s*С\.|Даниил Сергеевич Шипицин)(?!\w)"),
        ("Автор Л. А. Демонов", r"\b(?:Л\.\s*А\.\s*Демонов|Демонов\s+Л\.\s*А\.|Лев Алексеевич Демонов)(?!\w)"),
        ("Тема индивидуального задания", r"предпроектное обследование объекта автоматизации и основные проектные решения для мультиагентной системы ситуативного обучения"),
    ]
    for where, s in bounds:
        for name, rx in patterns:
            field = s
            if name.startswith("Руководитель"):
                # Нормоконтролёр и руководитель могут оказаться разными людьми.
                field = " ".join(re.split(r"\b(?:нормоконтроль|выполнил|наименование темы|тема проекта)\b",
                                          s[m.end():m.end() + 160], maxsplit=1, flags=re.I)[0]
                                 for m in re.finditer(r"\bруководитель\b", s, re.I))
            report.add("МАССО — реквизиты индивидуальной работы", "pass" if re.search(rx, field, re.I) else "fail",
                       where, name)
    variant = r"Вариант\s*(?:№|N)?\s*4\b"
    code = r"\b1\.004\.00\.00\s+ПЗ\b"
    if re.search(variant, title_text, re.I):
        report.add("МАССО — титульный лист", "pass", "Титульный лист", "Вариант № 4 указан явно.")
    elif (not re.search(r"Вариант\s*(?:№|N)?\s*\d+", title_text, re.I)
          and re.search(code, title_text, re.I) and re.search(variant, assignment, re.I)):
        report.add("МАССО — титульный лист", "review", "Титульный лист",
                   "Вариант 4 подтверждают обозначение 1.004.00.00 ПЗ и задание. "
                   "Отдельная строка «Вариант № 4» на титуле отсутствует.",
                   "Сверить с принятой формой и индивидуальным указанием об отдельной строке.")
    else:
        report.add("МАССО — титульный лист", "fail", "Титульный лист",
                   "Не подтверждён вариант № 4 на титуле и по сочетанию его обозначения с заданием.")
    for name, rx in [("Обозначение 1.004.00.00 ПЗ", code),
                     ("Иркутск, 2026 г.", r"Иркутск\s*[,–-]?\s*2026\b")]:
        report.add("МАССО — титульный лист", "pass" if re.search(rx, title_text, re.I) else "fail",
                   "Титульный лист", name)


def check_toc(entries, headings, report):
    rule = "СТО 5.4.2.2 — состав и формулировки содержания"
    labels = [label for _, label, _ in entries]
    expected = [label for _, label in headings]
    if not entries:
        report.add(rule, "review", TOC, "Нет распознанных записей содержания с номерами страниц.",
                   "Обновить поле содержания или сверить оглавление по PDF.")
        return
    if labels == expected:
        report.add(rule, "pass", TOC, f"Совпали названия и порядок {len(labels)} записей.")
    else:
        for label, n in (Counter(expected) - Counter(labels)).items():
            report.add(rule, "fail", TOC, f"Нет точной записи «{label}» ({n}).")
        for label, n in (Counter(labels) - Counter(expected)).items():
            report.add(rule, "fail", TOC, f"Нет соответствующего заголовка «{label}» ({n}).")
        if Counter(labels) == Counter(expected):
            report.add(rule, "fail", TOC, "Порядок записей отличается от порядка заголовков в тексте.")
    last = 0
    for b, label, page in entries:
        if page is None or page < 1 or page < last:
            report.add("СТО 5.4.2.2 — номера страниц в содержании", "fail", b.where,
                       f"«{label}», страница {page if page is not None else 'не указана'}, предыдущая {last}.")
        if page is not None:
            last = page


@dataclass
class Object:
    block: Block
    kind: str
    num: str
    title: str
    sheet: tuple[int, int] | None
    continuation: bool

    @property
    def name(self):
        return f"{self.kind} {self.num}"


def range_ids(expression):
    """IDs linked by dash or 'по/до' form ranges, commas and 'и' enumerate IDs."""
    last = None
    cursor = 0
    for m in re.finditer(ID, expression, re.I):
        n = m[0].upper()
        if last and re.fullmatch(rf"\s*(?:{DASH}|до|по)\s*", expression[cursor:m.start()], re.I):
            prefix, _, left = last.rpartition(".")
            new_prefix, _, right = n.rpartition(".")
            if new_prefix == prefix and int(left) < int(right) <= int(left) + 10000:
                yield from ((prefix + "." if prefix else "") + str(j) for j in range(int(left) + 1, int(right)))
        yield n
        last, cursor = n, m.end()


def parse_caption(b, before, after):
    if b.table:
        return None
    m = CAPTION.fullmatch(b.text)
    if not m:
        return None
    name, num, tail = m[1].capitalize(), m[2].upper(), m[3].strip()
    continuation = name.startswith("Продолжение")
    kind = "Таблица" if continuation else name
    sheet = SHEET.search(tail)
    # A sentence beginning «Рисунок 1 показывает...» is a reference, not a caption.
    if tail and not (re.match(DASH, tail) or sheet or continuation):
        adjacency = (kind == "Таблица" and after and after.table) or (kind == "Рисунок" and before and before.art)
        if not (adjacency and (re.search(r"caption|подпис|название таблиц", b.style, re.I)
                                or tail[:1].isupper() or tail.startswith((".", ":")))):
            return None
    title = SHEET.sub("", tail).strip()
    return Object(b, kind, num, re.sub(rf"^{DASH}\s*", "", title),
                  (int(sheet[1]), int(sheet[2])) if sheet else None, continuation)


def rows(table):
    return [[clean(" ".join(visible(p) for p in c.findall(W + "p")))
             for c in row.findall(W + "tc")] for row in table.el.findall(W + "tr")]


def header_depth(table):
    n = 0
    for tr in table.el.findall(W + "tr"):
        prop = tr.find(W + "trPr/" + W + "tblHeader")
        if prop is None or prop.get(W + "val", "1") in ("0", "false", "off"):
            break
        n += 1
    return max(1, n)


def check_table_header(first, continued, name, report):
    orig, following = rows(first), rows(continued)
    depth = header_depth(first)
    shared = bool(orig and following and orig[:depth] == following[:depth])
    if not report.masso and not shared and following and orig:
        # STO 5.7.8 allows numbered columns if they were numbered in the first part.
        nums = following[0]
        shared = bool(nums and all(x.isdecimal() for x in nums) and nums in orig[:depth + 1])
        # A horizontally split table may repeat the row labels instead.
        labels = [r[0] for r in orig[depth:] if r]
        other = [r[0] for r in following[header_depth(continued):] if r]
        shared |= bool(labels and labels == other and len(set(labels)) > 1)
    report.add("СТО 5.7.8 — повтор заголовков продолжения", "pass" if shared else "fail",
               continued.where, f"{name}: " + ("заголовки совпадают." if shared else
               f"первая часть {orig[:depth]}, продолжение {following[:depth]}."),
               "" if shared else "Повторить головку или применимое обозначение строк и граф.")


def check_sheets(group, report):
    first = group[0]
    if not any(c.sheet for c in group):
        for copy in group[1:]:
            report.add("СТО 5.5.1 — повтор номера рисунка", "fail", copy.block.where,
                       f"{copy.name}: повторный номер без обозначения листа.")
        return
    expected_total = next(c.sheet[1] for c in group if c.sheet)
    numbers = []
    for c in group:
        if not c.sheet:
            report.add("Многостраничный рисунок — номер листа", "fail", c.block.where,
                       f"{c.name}: пропущено обозначение листа в серии.")
            continue
        number, total = c.sheet
        numbers.append(number)
        if not 1 <= number <= total or total != expected_total:
            report.add("Многостраничный рисунок — число листов", "fail", c.block.where,
                       f"{c.name}: лист {number} из {total}, заявленное число листов серии {expected_total}.")
        if number > 1 and c.title:
            report.add(SHEET_RULE, "fail" if getattr(report, "eskd", False) else "review", c.block.where,
                       f"{c.name} (лист {number} из {total}): отдельное наименование «{c.title}».",
                       f"При оформлении по ЕСКД оставить «{c.name} (лист {number} из {total})».")
    rule = "Многостраничный рисунок — последовательность листов"
    duplicates = [k for k, v in Counter(numbers).items() if v > 1]
    if duplicates:
        report.add(rule, "fail", first.block.where, f"{first.name}: повторены листы {duplicates}.")
    if 0 < expected_total <= 10000:
        missing = sorted(set(range(1, expected_total + 1)) - set(numbers))
        if missing:
            report.add(rule, "fail", first.block.where, f"{first.name}: отсутствуют листы {missing}.")
    if numbers != sorted(numbers) or len(numbers) != expected_total:
        report.add(rule, "fail", first.block.where,
                   f"{first.name}: листы в документе {numbers}, всего заявлено {expected_total}.")
    elif numbers == list(range(1, len(numbers) + 1)):
        report.add(rule, "pass", first.block.where, f"{first.name}: последовательность 1–{expected_total}.")


def check_object_numbers(captions, contexts, report):
    groups, last, counts, schemes = defaultdict(list), {}, {}, {}
    for c in captions:
        if c.continuation:
            continue
        kind = c.kind
        chapter, appendix = contexts.get(c.block.i, (None, None))
        prefix, _, tail = c.num.rpartition(".")
        key = (kind, c.num)
        group = groups[key]
        rule = "СТО 5.5.1, 5.7.3, 5.9.5 — нумерация объектов"
        if group:
            if kind == "Таблица" or last.get(kind) != c.num:
                report.add(rule, "fail", c.block.where, f"{c.name}: уже был такой номер, проверьте порядок частей.")
        else:
            scheme = "раздел" if prefix else "сквозная"
            if appendix:
                if prefix != appendix:
                    report.add(rule, "fail", c.block.where, f"{c.name}: требуется обозначение приложения {appendix}.")
            else:
                if prefix and prefix != chapter:
                    report.add(rule, "fail" if chapter else "review", c.block.where,
                               f"{c.name}: префикс {prefix} при номере раздела {chapter or 'не распознан'}.")
                if schemes.setdefault(kind, scheme) != scheme or (report.masso and prefix):
                    report.add(rule, "fail", c.block.where, f"{c.name}: нарушена единая схема нумерации.")
            counter_key = (kind, prefix)
            expected = counts.get(counter_key, 0) + 1
            if int(tail) != expected:
                report.add(rule, "fail", c.block.where, f"{c.name}: ожидается порядковый номер {expected} в этой серии.")
            counts[counter_key] = int(tail)
        group.append(c)
        last[kind] = c.num
    for (kind, _), group in groups.items():
        if kind == "Рисунок":
            check_sheets(group, report)
    return groups


def check_objects(blocks, start, bib, contexts, report):
    work = [b for b in blocks[start:] if (bib is None or b.i < bib or contexts[b.i][1])
            and (b.text or b.table or b.art)]
    captions, refs, bound_tables, bound_images = [], defaultdict(list), set(), set()
    first_tables, last_table = {}, None
    for i, b in enumerate(work):
        before = work[i - 1] if i else None
        after = work[i + 1] if i + 1 < len(work) else None
        c = parse_caption(b, before, after)
        if c is None:
            for m in OBJECT_REF.finditer(b.text):
                kind = "Таблица" if m[1].lower().startswith("таб") else "Рисунок"
                for num in range_ids(m[2]):
                    refs[kind, num].append(b)
                if m[1].lower() == "табл.":
                    report.add("СТО 5.7.4 — полная запись ссылки на таблицу", "fail", b.where, m[0])
            continue
        captions.append(c)
        if c.kind == "Рисунок":
            if not c.title and (not c.sheet or c.sheet[0] == 1):
                report.add("СТО 5.5.3 — наименование рисунка", "fail", b.where, c.name)
            elif c.title and not re.match(rf"^Рисунок\s+{re.escape(c.num)}\s+{DASH}\s+\S", b.text, re.I):
                report.add("СТО 5.5.3 — запись подписи рисунка", "fail", b.where, b.text,
                           "Разделить номер и наименование пробелами и тире.")
            if b.art:
                bound_images.add(b.i)
            elif before and before.art:
                bound_images.add(before.i)
            else:
                report.add("СТО 5.5.3 — расположение подписи", "review", b.where,
                           f"{c.name}: непосредственно перед подписью не обнаружен объект изображения DOCX.",
                           "Сверить иллюстрацию и подпись в PDF.")
        else:
            table = after
            if after and not after.table and i + 2 < len(work) and work[i + 2].table and len(after.text) < 80:
                table = work[i + 2]  # The common unit may stand between caption and table (5.7.6).
            if not table or not table.table:
                report.add("СТО 5.7.1–5.7.3 — надпись над таблицей", "review", b.where,
                           f"{c.name}: после надписи нет таблицы Word.", "Проверить положение подписи в PDF.")
            else:
                bound_tables.add(table.i)
            if c.continuation:
                if c.num not in first_tables or c.num != last_table or c.title:
                    report.add("СТО 5.7.8 — надпись о продолжении", "fail", b.where,
                               f"«{b.text}», предыдущая таблица {last_table or 'не обнаружена'}.")
                if c.num in first_tables and table and table.table:
                    check_table_header(first_tables[c.num], table, c.name, report)
            else:
                last_table = c.num
                if table and table.table:
                    first_tables[c.num] = table
    for b in work:
        if b.table and b.i not in bound_tables:
            report.add("СТО 5.7.3, 5.7.8 — таблица без надписи", "review" if b.art else "fail", b.where,
                       f"Не найдена предыдущая надпись с номером или продолжением. Первые ячейки: {b.text[:95]}.",
                       "Проверить назначение таблицы и указать её номер или продолжение.")
        if b.art and b.i not in bound_images and not b.table:
            report.add("СТО 5.5.3 — подпись под иллюстрацией", "review", b.where,
                       "После графического объекта не обнаружена подпись рисунка. Проверить назначение объекта в PDF.")
    groups = check_object_numbers(captions, contexts, report)
    for (kind, num), group in groups.items():
        first = group[0]
        mentions = refs.get((kind, num), [])
        rule = "СТО 5.7.1, 5.7.4 — первая ссылка на таблицу" if kind == "Таблица" else "СТО 5.5.2 — ссылка на рисунок"
        if not mentions:
            report.add(rule, "fail", first.block.where, f"{first.name}: в тексте нет ссылки.")
        elif mentions[0].i >= first.block.i:
            report.add(rule, "fail" if kind == "Таблица" else "review", first.block.where,
                       f"{first.name}: первое упоминание стоит после объекта ({mentions[0].where}).")
    for key in refs.keys() - groups.keys():
        report.add("СТО 5.5.2, 5.7.4 — адрес ссылки", "fail", refs[key][0].where,
                   f"Ссылка на отсутствующий объект «{key[0]} {key[1]}».")
    for kind in ("Рисунок", "Таблица"):
        firsts = [g[0] for (k, _), g in groups.items() if k == kind]
        linked_before = sum(bool(refs[kind, f.num] and refs[kind, f.num][0].i < f.block.i) for f in firsts)
        if firsts:
            status = "pass" if linked_before == len(firsts) else "review"
            report.add("Перекрёстные ссылки — итоги по объектам", status, kind,
                       f"Номеров {len(firsts)}, надписей {sum(c.kind == kind for c in captions)}, "
                       f"ссылка до первого объекта {linked_before} из {len(firsts)}.")
        else:
            report.add("Перекрёстные ссылки — итоги по объектам", "na", kind, "Нумерованные объекты не обнаружены.")


CITATION = re.compile(r"\[([^\[\]\n]{1,240})\]|(?<![\w/:.])/(\d(?:[^/\n]{0,100})?)/(?![\w/])")
PAGE_ITEM = rf"\d+(?:\s*{DASH}\s*\d+)?"
PAGE = re.compile(rf"[,;]?\s*(?:стр\.?|[сc]\.|pp?\.)\s*({PAGE_ITEM}(?:\s*(?:,|и)\s*{PAGE_ITEM})*)", re.I)
BIB_NUM = re.compile(r"^(?:\[(\d+)\]|(\d+)[.)]?)\s+(.+)$")
SOURCE_RANGE = re.compile(rf"(\d+)(?:\s*{DASH}\s*(\d+))?")


def citations(b, report):
    for m in CITATION.finditer(b.text):
        inner = (m[1] if m[1] is not None else m[2]).strip()
        if not re.match(r"^\d", inner):
            continue
        # Dates, formulas, paths and other bracketed expressions are not source references.
        without_pages = PAGE.sub("", inner)
        if not re.fullmatch(r"[\d\s,;–—−-]+", without_pages):
            continue
        if m[2] and report.masso:
            report.add("МАССО — квадратные скобки у ссылок", "fail", b.where, m[0])
        cursor, mention = 0, []
        for field in re.finditer(rf"(?P<page>{PAGE.pattern})|(?P<source>{SOURCE_RANGE.pattern})",
                                 inner, re.I):
            sep = inner[cursor:field.start()].strip()
            if sep not in ("", ",", ";"):
                report.add("СТО 5.8.1 — запись ссылки", "review", b.where, m[0])
                break
            cursor = field.end()
            if field["page"]:
                pg = PAGE.fullmatch(field["page"])
                for limits in SOURCE_RANGE.finditer(pg[1]):
                    p1, p2 = int(limits[1]), int(limits[2] or limits[1])
                    if not 1 <= p1 <= p2 or not mention:
                        report.add("СТО 5.8.1 — страницы источника", "fail", b.where,
                                   f"Некорректные страницы в ссылке {m[0]}.")
                    else:
                        mention[-1][1].append(p2)
            else:
                ref = SOURCE_RANGE.fullmatch(field["source"])
                n1, n2 = int(ref[1]), int(ref[2] or ref[1])
                if not 1 <= n1 <= n2 <= n1 + 10000:
                    report.add("СТО 5.8.1 — диапазон источников", "fail", b.where, m[0])
                    continue
                mention.extend((n, []) for n in range(n1, n2 + 1))
        for n, pages in mention:
            yield n, pages, m[0]


BOOK_PAGES = re.compile(r"(?:^|[.–—]\s*)(\d+)\s+(?:с|p|pp)\.(?:\s|$)", re.I)
BOOK_KIND = re.compile(r"\b(?:учебн(?:ое|ые|о-методическое)\s+пособи[ея]|учебник|монография|"
                       r"ISBN|textbook|monograph|handbook)\b", re.I)
NOT_BOOK = re.compile(r"\b(?:диссертация|статья|презентация|периодическое издание|отчёт|журнал|"
                      r"стандарт|ГОСТ|conference proceedings)\b", re.I)
PUBLISHER = re.compile(r"\b(?:press|издательство|изд-во|springer|wiley|elsevier|pearson|"
                       r"юрайт|питер|лань|infra-m|инфра-м)\b", re.I)


def local_books(entries, report):
    books = set()
    for n, (b, text) in entries.items():
        definite = BOOK_KIND.search(text) or (BOOK_PAGES.search(text) and PUBLISHER.search(text))
        rule = "МАССО, указание автора — ссылки на книжные источники"
        if NOT_BOOK.search(text) and not BOOK_KIND.search(text):
            continue
        if definite:
            books.add(n)
            if re.search(r"\bhttps?://[^\s<>]+", text, re.I):
                report.add(rule, "pass", b.where, f"Книжный источник [{n}]: указан URL.")
            else:
                doi = re.search(r"\b10\.\d{4,9}/[^\s<>]+", text, re.I)
                detail = f" Указан DOI {doi[0].rstrip('.')}." if doi else ""
                report.add(rule, "fail", b.where, f"Книжный источник [{n}]: отсутствует URL." + detail,
                           "Добавить проверенный URL издания или https://doi.org/ с указанным DOI.")
        elif BOOK_PAGES.search(text):
            report.add(rule, "review", b.where,
                       f"У источника [{n}] указан объём, однако тип издания не установлен. "
                       "Если это книга, сверить URL в списке и страницы в ссылках.")
    return books


def check_sources(blocks, start, bib, contexts, report):
    if bib is None:
        return
    entries, used, page_hits = {}, {}, []
    for b in blocks[bib + 1:]:
        if contexts.get(b.i, (None, None))[1]:
            break
        if not b.text:
            continue
        m = BIB_NUM.fullmatch(heading_text(b))
        if not m:
            report.add("СТО 5.8.1 — нумерация источников", "review", b.where,
                       f"Абзац без номера записи: {b.text[:120]}.", "Сверить номер или продолжение записи.")
            continue
        n = int(m[1] or m[2])
        if n in entries or n != len(entries) + 1:
            report.add("СТО 5.8.1 — нумерация источников", "fail", b.where,
                       f"Запись {n}, ожидается {len(entries) + 1}.")
        entries[n] = (b, m[3])
    books = local_books(entries, report) if report.masso else set()
    book_counts, book_missing = Counter(), set()
    for b in blocks[start:]:
        if b.i >= bib and not contexts.get(b.i, (None, None))[1]:
            continue
        for n, pages, raw in citations(b, report):
            used.setdefault(n, b)
            if n in books:
                book_counts[n] += 1
            if n in books and not pages:
                book_missing.add(n)
                report.add("МАССО, указание автора — страница в ссылке на книгу", "fail", b.where,
                           f"В ссылке {raw} на книжный источник [{n}] не указана печатная страница.",
                           "Указать страницу или диапазон страниц, подтверждающих конкретное утверждение.")
            if pages:
                page_hits.append((n, max(pages), b))
    for n in sorted(books - book_missing):
        if book_counts[n]:
            report.add("МАССО, указание автора — страница в ссылке на книгу", "pass", entries[n][0].where,
                       f"Книга [{n}]: ссылки с печатными страницами или диапазонами — {book_counts[n]} из {book_counts[n]}.")
    if not entries:
        report.add("СТО 5.8.1 — список источников", "fail", SOURCES, "В списке нет распознанных записей.")
    for n in sorted(used.keys() - entries.keys()):
        report.add("СТО 5.8.1 — адрес библиографической ссылки", "fail", used[n].where,
                   f"На источник [{n}] есть ссылка, а в списке нет записи {n}.")
    for n in sorted(entries.keys() - used.keys()):
        report.add("СТО 5.8.1 — использование источника", "fail", entries[n][0].where,
                   f"В тексте не найдена ссылка на источник [{n}].")
    for n, page, b in page_hits:
        if n in entries:
            volume = BOOK_PAGES.search(entries[n][1])
            if volume and page > int(volume[1]):
                report.add("СТО 5.8.1 — страницы источника", "review", b.where,
                           f"В ссылке [{n}] страница {page} превышает объём {volume[1]} из записи.")
    if entries:
        titles = [t.casefold() for _, t in entries.values()]
        first_order = list(used) == list(entries)
        # Bibliographies may place Russian and foreign works in separate alphabetical groups.
        def alpha_key(t):
            return (bool(re.match(r"[а-яё]", t)), t.replace("ё", "е"))
        alphabetic = any(titles == sorted(titles, key=lambda t: (alpha_key(t)[0] ^ rev, alpha_key(t)[1]))
                         for rev in (True, False))
        if report.masso or not alphabetic:
            order = "pass" if first_order else ("fail" if report.masso else "review")
        else:
            order = "pass"
        report.add("СТО 5.8.1 — порядок источников", order, SOURCES,
                   f"Номера в порядке первого упоминания: {', '.join(map(str, used)) or 'нет'}. "
                   f"Записей {len(entries)}, ссылок с номерами страниц {len(page_hits)}.")
        report.add("СТО 5.8.2 — библиографическое описание", "review", SOURCES,
                   "Проверена связь номеров с текстом. Полноту и достоверность описаний сверить по ГОСТ Р 7.0.5–2008.")


def check(docx: Path, pdf: Path | None, report):
    blocks = read_blocks(docx)
    start, bib, contexts = check_structure(blocks, report)
    check_objects(blocks, start, bib, contexts, report)
    check_sources(blocks, start, bib, contexts, report)
