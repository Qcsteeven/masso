"""Semantic checks of the formatting actually applied to WordprocessingML content."""
from __future__ import annotations

from pathlib import Path
import posixpath
import re
import unicodedata
from zipfile import ZipFile

from lxml import etree as ET


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
V = "{urn:schemas-microsoft-com:vml}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
FONT = "СТО 5.4.1.5 · Гарнитура видимого текста"
SIZE = "СТО 5.4.1.5 · Размер видимого текста"
CELL_SIZE = "МАССО · Размер текста таблиц"
LINE = "СТО 5.4.1.5 · Одинарный межстрочный интервал"
BODY = "СТО 5.4.1.6 · Выравнивание и отступ основного текста"
STRUCT = "СТО 5.4.2.5 · Оформление структурных заголовков"
HEAD = "СТО 5.4.2.8 · Оформление нумерованных заголовков"
HEAD_LEVEL = "СТО 5.4.2.6 · Уровень нумерованного заголовка"
HEAD_GAP = "СТО 5.4.2.9 · Интервал между заголовком и текстом"
HEAD_NEXT = "СТО 5.4.2.9 · Связь подраздела с последующим текстом"
SECTION_BREAK = "СТО 5.4.2.7 · Новая страница раздела"
TOC = "СТО 5.4.2.2 · Начертание записей содержания"
TABLE_GAP = "СТО 5.7.1 · Интервал над названием и после таблицы"
TABLE_CAP = "СТО 5.7.2 · Выравнивание названия таблицы"
FIG_CAP = "СТО 5.5.3 · Выравнивание подписи рисунка"
CELL = "СТО 5.7.5 · Выравнивание ячеек"
WHITE = "МАССО · Белая шапка таблиц"
CELL_CENTER = "МАССО · Центрирование заголовков граф и вертикальное выравнивание"
FRAME = "МАССО · Сплошная чёрная рамка рисунка 0,75 пт"
MIRROR = "МАССО · Одинаковые поля чётных и нечётных страниц"
LIST = "СТО 5.4.2.10 · Оформление перечислений"
PAPER = "СТО 5.4.1.2 · Формат листа"
MARGINS = "СТО 5.4.1.3 · Поля при оформлении по ГОСТ 7.32"
PICTURE_CENTER = "МАССО · Центрирование иллюстраций"
STYLES = "DOCX · Разрешение ссылок на стили"
STRUCT_WORD = (r"(?:содержание|введение|заключение|список использованных источников|"
               r"определения,? обозначения и сокращения|приложени[ея](?:\s+[А-ЯA-Z])?)")
STRUCT_RX = re.compile(r"^(?:(\d+(?:\.\d+)*\.?)\s+)?(" + STRUCT_WORD + r")\s*([.]?)$", re.I)
HEAD_RX = re.compile(r"^(\d+(?:\.\d+)*)(\.?)[\s\u00a0]+(.+)$")
ITEM_RX = re.compile(r"^(?P<marker>[-–—•]|[а-яёa-z\d]+\))\s+(?P<body>.+)$", re.I)
ID_RX = r"(?:[А-ЯA-Z]\.)?\d+(?:\.\d+)*"
FALSE = {"0", "false", "off", "no"}
SEQ = "word/document.xml"


def child(node, path):
    return None if node is None else node.find("/".join(W + k for k in path.split("/")))


def attr(node, key="val", default=None):
    return default if node is None else node.get(W + key, default)


def on(node):
    return node is not None and attr(node, default="true").lower() not in FALSE


def integer(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def twips(value):
    if value is None:
        return None
    if integer(value) is not None:
        return float(value)
    measure = re.fullmatch(r"(-?[\d.]+)(mm|cm|in|pt)", value)
    if not measure:
        return None
    try:
        return float(measure[1]) * {"mm": 1440 / 25.4, "cm": 1440 / 2.54,
                                   "in": 1440, "pt": 20}[measure[2]]
    except ValueError:
        return None


def text_of(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def children(node, tags):
    """Flatten block containers such as a generated table of contents in w:sdt."""
    for x in node:
        if x.tag in tags:
            yield x
        elif x.tag in {W + "sdt", W + "sdtContent", W + "customXml", W + "ins",
                       W + "moveTo", W + "smartTag", W + "hyperlink"}:
            yield from children(x, tags)


def xml_part(archive, path):
    if not path or path not in archive.namelist():
        return None
    return ET.fromstring(archive.read(path), ET.XMLParser(resolve_entities=False, no_network=True))


def related(archive):
    rels = xml_part(archive, "word/_rels/document.xml.rels")
    if rels is None:
        return {}
    return {r.get("Type", "").rsplit("/", 1)[-1]:
            posixpath.normpath(posixpath.join("word", r.get("Target", ""))).lstrip("/")
            for r in rels if r.get("TargetMode") != "External"}


class Findings:
    def __init__(self, report):
        self.report = report
        self.rules = {}
        self.bad = set()

    def expect(self, *rules):
        for rule in rules:
            self.rules.setdefault(rule, 0)

    def put(self, rule, where, problems=(), uncertain=False, fix=""):
        self.rules[rule] = self.rules.get(rule, 0) + 1
        if problems:
            self.bad.add(rule)
            detail = problems if isinstance(problems, str) else ". ".join(dict.fromkeys(problems))
            self.report.add(rule, "review" if uncertain else "fail", where, detail, fix)

    def finish(self):
        for rule, count in self.rules.items():
            if rule not in self.bad:
                self.report.add(rule, "pass" if count else "na", "DOCX",
                                f"Проверено объектов: {count}" if count else "Применимые объекты не найдены")


class Styles:
    def __init__(self, archive, links, findings):
        self.root = xml_part(archive, links.get("styles", "word/styles.xml"))
        self.theme = xml_part(archive, links.get("theme", "word/theme/theme1.xml"))
        self.numbering = xml_part(archive, links.get("numbering", "word/numbering.xml"))
        self.styles = {attr(s, "styleId"): s for s in self.root.findall(W + "style")} if self.root is not None else {}
        self.defaults = {attr(s, "type"): ident for ident, s in self.styles.items()
                         if attr(s, "default", "0").lower() not in FALSE}
        self.findings = findings
        self.cache = {}
        self.dd = child(self.root, "docDefaults")

    def chain(self, ident, kind):
        if not ident:
            ident = self.defaults.get(kind)
        key = (ident, kind)
        if key in self.cache:
            return self.cache[key]
        result, seen = [], set()
        while ident:
            el = self.styles.get(ident)
            if ident in seen or el is None or attr(el, "type") != kind:
                self.findings.put(STYLES, f"Стиль {ident}", "Цикл, неизвестный стиль или несовпадение типа", True)
                break
            result.append(el)
            seen.add(ident)
            ident = attr(child(el, "basedOn"))
        self.cache[key] = result[::-1]
        return self.cache[key]

    def number_level(self, numid, ilvl):
        if self.numbering is None or not numid or numid == "0":
            return None
        inst = next((x for x in self.numbering.findall(W + "num") if attr(x, "numId") == numid), None)
        if inst is None:
            return None
        for over in inst.findall(W + "lvlOverride"):
            if attr(over, "ilvl") == ilvl and child(over, "lvl") is not None:
                return child(over, "lvl")
        abstract = attr(child(inst, "abstractNumId"))
        for a in self.numbering.findall(W + "abstractNum"):
            if attr(a, "abstractNumId") == abstract:
                return next((x for x in a.findall(W + "lvl") if attr(x, "ilvl") == ilvl), None)
        return None

    def font(self, value, slot):
        if value is None or not value.startswith("@"):
            return value
        key = value[1:]
        if self.theme is None or not key.startswith(("minor", "major")):
            return None
        family = "minorFont" if key.startswith("minor") else "majorFont"
        group = self.theme.find(f".//{A}{family}")
        if group is None:
            return None
        latin = group.find(A + "latin")
        # A language-specific supplemental face can override the theme Latin face.
        script = {"cyr": "Cyrl", "greek": "Grek", "arab": "Arab", "hebr": "Hebr"}.get(slot)
        for face in group.findall(A + "font") if script else ():
            if face.get("script") == script:
                return face.get("typeface")
        return latin.get("typeface") if latin is not None and slot not in {"ea", "arab", "hebr", "cs"} else None


def get_from(layers, name, key="val", default=None):
    for layer in reversed(layers):
        v = attr(child(layer, name), key)
        if v is not None:
            return v
    return default


def effective_indent(layers):
    """First-line position relative to the paragraph margin, including list hanging indents."""
    first, left = 0., 0.
    for layer in layers:
        ind = child(layer, "ind")
        if ind is None:
            continue
        if any(attr(ind, k) is not None for k in ("leftChars", "startChars")):
            left = None
        elif any(attr(ind, k) is not None for k in ("start", "left")):
            left = twips(attr(ind, "start", attr(ind, "left")))
        if any(attr(ind, k) is not None for k in ("firstLineChars", "hangingChars")):
            first = None
        elif attr(ind, "hanging") is not None:
            hanging = twips(attr(ind, "hanging"))
            first = -hanging if hanging is not None else None
        elif attr(ind, "firstLine") is not None:
            first = twips(attr(ind, "firstLine"))
    return first, left


def line_of(layers):
    line = get_from(layers, "spacing", "line", "240")
    rule = get_from(layers, "spacing", "lineRule", "auto")
    return line, rule


def props_of(layers, direct):
    # Bold and italics toggle inside a style hierarchy, while direct formatting is absolute.
    props = {"b": False, "i": False, "caps": False, "vanish": False}
    for layer, is_direct in [(layer, False) for layer in layers] + [(direct, True)]:
        if layer is None:
            continue
        for k in ("b", "i", "caps", "vanish"):
            el = child(layer, k)
            if el is not None:
                props[k] = on(el) if is_direct else (props[k] != on(el))
        for k in ("sz", "szCs", "u", "cs", "rtl"):
            el = child(layer, k)
            if el is not None:
                props[k] = attr(el, default="true")
        fonts = child(layer, "rFonts")
        for k in ("ascii", "hAnsi", "eastAsia", "cs"):
            theme = attr(fonts, k + "Theme")
            if k == "cs":
                theme = theme or attr(fonts, "cstheme")
            value = "@" + theme if theme else attr(fonts, k)
            if value:
                props["font_" + k] = value
    return props


def slots(text, props):
    if any(str(props.get(k, "false")).lower() not in FALSE for k in ("cs", "rtl")):
        return {("cs", "cs")}
    result = set()
    for c in set(text):
        if c.isspace():
            continue
        name = unicodedata.name(c, "")
        if ord(c) < 128:
            slot = ("ascii", "ascii")
        elif "CYRILLIC" in name:
            slot = ("hAnsi", "cyr")
        elif "GREEK" in name:
            slot = ("hAnsi", "greek")
        elif "ARABIC" in name or "HEBREW" in name:
            slot = ("cs", "arab" if "ARABIC" in name else "hebr")
        elif any(k in name for k in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL")):
            slot = ("eastAsia", "ea")
        else:
            slot = ("hAnsi", "latin")
        result.add(slot)
    return result


def geometry(doc, settings, findings, masso):
    sections = [s for s in doc.iter(W + "sectPr") if s.getparent().tag in {W + "body", W + "pPr"}
                and not any(x.tag in {W + "pPrChange", W + "sectPrChange", W + "del"} for x in s.iterancestors())]
    if not sections:
        for rule in (PAPER, MARGINS):
            findings.put(rule, "DOCX", "Свойства разделов не заданы", True)
    for i, section in enumerate(sections, 1):
        where = f"Раздел вёрстки {i}"
        size = child(section, "pgSz")
        values = [twips(attr(size, k)) for k in ("w", "h")]
        if None in values:
            findings.put(PAPER, where, "Размер листа не задан", True)
        else:
            dims = sorted(v * 25.4 / 1440 for v in values)
            fits = lambda a, b: abs(dims[0] - a) <= .1 and abs(dims[1] - b) <= .1
            if fits(297, 420) and not masso:
                findings.put(PAPER, where, "А3 допустим для чертежей, схем и таблиц. Сверить назначение листа", True)
            else:
                findings.put(PAPER, where, [] if fits(210, 297) else f"Размер {dims[0]:.1f} × {dims[1]:.1f} мм, ожидается А4")
        mar = child(section, "pgMar")
        bad, unknown = [], []
        for k, label, want in (("left", "слева", 30), ("right", "справа", 10), ("top", "сверху", 15),
                              ("bottom", "снизу", 20), ("gutter", "переплёт", 0)):
            mm = twips(attr(mar, k, "0" if k == "gutter" else None))
            if mm is None:
                unknown.append(label)
            elif abs(mm * 25.4 / 1440 - want) > .1:
                bad.append(f"{label} {mm * 25.4 / 1440:.2f} мм, ожидается {want}")
        findings.put(MARGINS, where, bad + (["Не заданы поля: " + ", ".join(unknown)] if unknown else []),
                     uncertain=not bad and bool(unknown))
    switches = [k for k in ("mirrorMargins", "bookFoldPrinting", "bookFoldRevPrinting") if on(child(settings, k))]
    if switches and not masso:
        findings.put(MARGINS, "Параметры документа", "Включён режим зеркальных полей или брошюры. Сверить стороны листа при печати", True)
    if masso:
        findings.put(MIRROR, "Параметры документа", ["Включено " + ", ".join(switches)] if switches else [])

def paragraph_style(p, styles, table_layers=()):
    direct = child(p, "pPr")
    chain = styles.chain(attr(child(direct, "pStyle")), "paragraph")
    base = [child(styles.dd, "pPrDefault/pPr")] + [child(s, "pPr") for s in table_layers]
    styled = [child(s, "pPr") for s in chain]
    numid = ilvl = None
    for props in [*base, *styled, direct]:
        num = child(props, "numPr")
        numid = attr(child(num, "numId"), default=numid)
        ilvl = attr(child(num, "ilvl"), default=ilvl)
    lvl = styles.number_level(numid, ilvl or "0")
    ppr = [*base, child(lvl, "pPr"), *styled, direct]
    rpr = [child(styles.dd, "rPrDefault/rPr")] + [child(s, "rPr") for s in (*table_layers, *chain)]
    name = attr(child(chain[-1], "name"), default="") if chain else ""
    return ppr, rpr, name, numid, lvl


def parts(p, styles, base):
    # A paragraph-mark rPr applies only to the mark. Its absence on an actual run is meaningful.
    for run in p.iter(W + "r"):
        if any(a.tag in {W + "del", W + "moveFrom", MC + "Fallback", W + "txbxContent"}
               for a in run.iterancestors() if a != p):
            continue
        txt = "".join(t.text or "" for t in run.findall(W + "t"))
        if not txt:
            continue
        direct = child(run, "rPr")
        chain = styles.chain(attr(child(direct, "rStyle")), "character")
        props = props_of([*base, *(child(s, "rPr") for s in chain)], direct)
        if not props["vanish"]:
            yield txt, props


def visible_type(styles, runs, findings, where, sizes, size_rule):
    wrong_face, wrong_size, unknown_face, unknown_size = set(), set(), set(), False
    for txt, props in runs:
        for font_slot, script in slots(txt, props):
            font = styles.font(props.get("font_" + font_slot), script)
            size = integer(props.get("szCs" if font_slot == "cs" else "sz"))
            sample = "«" + txt.strip()[:32] + "»"
            if font is None:
                unknown_face.add(font_slot)
            elif font.casefold() != "times new roman":
                wrong_face.add(f"{font} в {sample}")
            if size is None:
                unknown_size = True
            elif size not in sizes:
                wrong_size.add(f"{size / 2:g} пт в {sample}")
    if not runs:
        return
    if unknown_face:
        findings.put(FONT, where, "Не определён шрифт для " + ", ".join(sorted(unknown_face)), True)
    if wrong_face or not unknown_face:
        findings.put(FONT, where, sorted(wrong_face), fix="Установить Times New Roman для указанного фрагмента и языка")
    if unknown_size:
        findings.put(size_rule, where, "Не удалось определить кегль фрагмента", True)
    if wrong_size or not unknown_size:
        expect = "Допустимо " + ", ".join(f"{v / 2:g}" for v in sorted(sizes)) + " пт"
        findings.put(size_rule, where, sorted(wrong_size), fix=expect)


def alignment(layers):
    return get_from(layers, "jc", default="left")


def check_line(ppr, findings, where):
    line, rule = line_of(ppr)
    findings.put(LINE, where, [] if (line, rule) == ("240", "auto") else
                 f"Интервал {line} ({rule}), ожидается 240 долей строки в режиме auto")


def indent_problem(ppr, want, list_item=False):
    first, left = effective_indent(ppr)
    if first is None or left is None:
        return "Отступ задан в знаках или не определён"
    value = first + left if list_item else first
    if abs(value - want) > 3:
        return f"Положение первой строки {value * 25.4 / 1440:.2f} мм, ожидается {want * 25.4 / 1440:.1f} мм"
    return ""


def table_condition(tbl, rows, row_i, cell_i, count):
    look = child(tbl, "tblPr/tblLook")
    mask = attr(look, default="0000")
    try:
        mask = int(mask, 16)
    except ValueError:
        mask = 0
    def flag(name, bit):
        val = attr(look, name)
        return bool(mask & bit) if val is None else val.lower() not in FALSE
    top = row_i == 0 and flag("firstRow", 0x20)
    bottom = row_i == len(rows) - 1 and flag("lastRow", 0x40)
    left = cell_i == 0 and flag("firstColumn", 0x80)
    right = cell_i == count - 1 and flag("lastColumn", 0x100)
    conditions = ["wholeTable"]
    for idx, k, col, bit, skip in ((cell_i, "Vert", "noVBand", 0x400, flag("firstColumn", 0x80)),
                                  (row_i, "Horz", "noHBand", 0x200, flag("firstRow", 0x20))):
        if not flag(col, bit):
            name = "tblStyleColBandSize" if k == "Vert" else "tblStyleRowBandSize"
            width = max(1, integer(attr(child(tbl, "tblPr/" + name))) or 1)
            conditions.append(f"band{1 + max(idx - int(skip), 0) // width % 2}{k}")
    for applies, name in ((left, "firstCol"), (right, "lastCol"), (top, "firstRow"), (bottom, "lastRow"),
                          (top and left, "nwCell"), (top and right, "neCell"),
                          (bottom and left, "swCell"), (bottom and right, "seCell")):
        if applies:
            conditions.append(name)
    return conditions


def cell_layers(chain, conditions):
    layers = list(chain)
    for cond in conditions:
        for style in chain:
            layers.extend(x for x in style.findall(W + "tblStylePr") if attr(x, "type") == cond)
    return layers


def shade(shd):
    if shd is None or attr(shd, default="clear") == "nil":
        return None
    # Solid uses the foreground, other patterns can mix foreground and background.
    pattern = attr(shd, default="clear")
    if pattern not in {"clear", "solid"}:
        return "узор " + pattern
    field = "color" if pattern == "solid" else "fill"
    if attr(shd, "themeColor" if pattern == "solid" else "themeFill"):
        return "цвет темы"
    return attr(shd, field, "auto").lower()


def check_table(tbl, styles, out, masso, label):
    rows = list(children(tbl, {W + "tr"}))
    chain = styles.chain(attr(child(tbl, "tblPr/tblStyle")), "table")
    for ri, row in enumerate(rows):
        cells = list(children(row, {W + "tc"}))
        header = ri == 0 or on(child(row, "trPr/tblHeader"))
        for ci, cell in enumerate(cells):
            where = f"{label}, строка {ri + 1}, графа {ci + 1}"
            layers = cell_layers(chain, table_condition(tbl, rows, ri, ci, len(cells)))
            cp = [child(x, "tcPr") for x in layers] + [child(cell, "tcPr")]
            if masso:
                align = get_from(cp, "vAlign", default="top")
                out.put(CELL_CENTER, where, [] if align == "center" else f"Вертикальное выравнивание {align}")
                if header:
                    shd = None
                    for layer in [*(child(s, "tblPr") for s in layers), child(tbl, "tblPr"),
                                  child(row, "tblPrEx"), *cp]:
                        if child(layer, "shd") is not None:
                            shd = child(layer, "shd")
                    value = shade(shd)
                    out.put(WHITE, where, [] if value in {None, "auto", "ffffff"} else
                            "Заливка: " + value, uncertain=value == "цвет темы")
            for pi, p in enumerate(children(cell, {W + "p", W + "tbl"}), 1):
                pos = f"{where}, абз. {pi}"
                if p.tag == W + "tbl":
                    check_table(p, styles, out, masso, pos + " (вложенная таблица)")
                    continue
                pp, rp, _, _, _ = paragraph_style(p, styles, layers)
                runs = list(parts(p, styles, rp))
                if not runs:
                    continue
                txt = "".join(v for v, _ in runs).strip()
                pos += f" «{txt[:34]}»"
                visible_type(styles, runs, out, pos, {28} if masso else {20, 22, 24, 28},
                             CELL_SIZE if masso else SIZE)
                check_line(pp, out, pos)
                align = alignment(pp)
                numeric = re.fullmatch(r"[+−\-]?\d[\d\s.,−+\-–/:%‰]*", txt)
                ok = align in {"both", "center"} or bool(numeric and align in {"right", "end"})
                # Values with units/symbols may be numeric data; deciding their semantics requires inspection.
                ambiguous = not ok and align in {"right", "end"} and bool(re.match(r"[+−\-]?\d", txt))
                out.put(CELL, pos, [] if ok else f"Выравнивание {align}", uncertain=ambiguous)
                if masso and header:
                    out.put(CELL_CENTER, pos, [] if align == "center" else f"Заголовок графы: {align}")


def picture_frame(p, pp, out, where):
    drawings = list(p.iter(W + "drawing"))
    for n, d in enumerate(drawings, 1):
        wp = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
        anchor = d.find(wp + "anchor")
        if anchor is None:
            align = alignment(pp)
            out.put(PICTURE_CENTER, where, [] if align == "center" else f"Выравнивание абзаца изображения {align}")
        else:
            horizontal = anchor.find(wp + "positionH")
            mode = None if horizontal is None else horizontal.findtext(wp + "align")
            ok = mode == "center" and horizontal.get("relativeFrom") in {"column", "margin", "page"}
            out.put(PICTURE_CENTER, where, [] if ok else "Плавающий рисунок: сверить центрирование по PDF", True)
        pics = list(d.iter(PIC + "pic"))
        if not pics:
            out.put(FRAME, where, "Для графического объекта нет доступных свойств растрового рисунка", True)
        for j, pic in enumerate(pics, 1):
            pos = f"{where}, изображение {n}.{j}"
            line = pic.find(f"{PIC}spPr/{A}ln")
            if line is None:
                out.put(FRAME, pos, "Явная обводка изображения отсутствует. Проверить рамку в самом изображении", True)
                continue
            issues = []
            if integer(line.get("w")) != 9525:
                issues.append(f"Толщина линии {line.get('w', 'не задана')} EMU, требуется 9525")
            dash = line.find(A + "prstDash")
            if (dash is not None and dash.get("val") != "solid") or line.find(A + "custDash") is not None:
                issues.append("Обводка не сплошная")
            if line.get("cmpd", "sng") != "sng":
                issues.append("Обводка составная")
            fill = line.find(A + "solidFill")
            rgb = None if fill is None else fill.find(A + "srgbClr")
            if line.find(A + "noFill") is not None:
                issues.append("Обводка отключена")
            elif rgb is not None and (rgb.get("val", "").lower() != "000000" or len(rgb)):
                issues.append("Обводка отличается от сплошной чёрной")
            elif rgb is None:
                out.put(FRAME, pos, "Цвет линии зависит от темы или стиля. Сверить в PDF", True)
            if issues or rgb is not None:
                out.put(FRAME, pos, issues)
    if not drawings:
        for shape in p.iter(V + "shape"):
            if shape.find(V + "imagedata") is not None:
                stroke = shape.find(V + "stroke")
                dash = stroke.get("dashstyle", "solid") if stroke is not None else "solid"
                ok = (shape.get("stroked", "t") not in {"f", "false", "0"} and
                      shape.get("strokeweight", "").lower() in {"0.75pt", ".75pt"} and
                      shape.get("strokecolor", "").lower() in {"#000000", "black"} and dash == "solid")
                out.put(FRAME, where, [] if ok else "Проверить параметры рамки VML или рамку в самом изображении", True)


def gap_after(ppr, following, styles, out, where):
    if following is None or following.tag != W + "p":
        out.put(HEAD_GAP, where, "Соседний абзац отсутствует. Измерить расстояние в PDF", True)
        return
    pp, _, _, _, _ = paragraph_style(following, styles)
    unknown = (not text_of(following).strip() or
               get_from(ppr, "spacing", "afterLines") is not None or get_from(pp, "spacing", "beforeLines") is not None or
               get_from(ppr, "spacing", "afterAutospacing", "0") not in FALSE or
               get_from(pp, "spacing", "beforeAutospacing", "0") not in FALSE)
    after = twips(get_from(ppr, "spacing", "after", "0"))
    before = twips(get_from(pp, "spacing", "before", "0"))
    if unknown or after is None or before is None:
        out.put(HEAD_GAP, where, "Интервал образован дополнительной строкой или зависит от вёрстки. Измерить в PDF", True)
    else:
        gap = max(after, before) / 20
        out.put(HEAD_GAP, where, [] if 12 <= gap <= 14 else f"Межабзацный интервал {gap:g} пт, требуется 12–14 пт")



def table_gap(left, right, styles, out, where):
    """Recognise one empty line and explicit spacing in points or in line units."""
    if left is None or right is None:
        return
    sides = []
    for node, side in ((left, "after"), (right, "before")):
        if node.tag != W + "p":
            continue
        props, _, _, _, _ = paragraph_style(node, styles)
        if not text_of(node).strip():
            if child(node, "pPr/sectPr") is not None or next(node.iter(W + "br"), None) is not None:
                return
            line, rule = line_of(props)
            if (line, rule) == ("240", "auto") or (rule == "exact" and integer(line) in range(240, 281)):
                out.put(TABLE_GAP, where)
                return
            out.put(TABLE_GAP, where, f"Пустой абзац с интервалом {line} ({rule}). Сверить высоту в PDF", True)
            return
        lines = integer(get_from(props, "spacing", side + "Lines"))
        if lines is not None:
            if lines == 100:
                out.put(TABLE_GAP, where)
                return
            if lines != 0:
                out.put(TABLE_GAP, where, f"Интервал {lines / 100:g} строки, требуется одна")
                return
        if get_from(props, "spacing", side + "Autospacing", "0") not in FALSE:
            out.put(TABLE_GAP, where, "Интервал определяется редактором. Измерить в PDF", True)
            return
        sides.append(twips(get_from(props, "spacing", side, "0")))
    if not sides or None in sides:
        out.put(TABLE_GAP, where, "Способ формирования интервала требует просмотра PDF", True)
        return
    gap = max(sides) / 20
    if 12 <= gap <= 14:
        out.put(TABLE_GAP, where)
    elif gap == 0:
        out.put(TABLE_GAP, where, "Нет пустой строки или межабзацного интервала")
    else:
        out.put(TABLE_GAP, where, f"Задано {gap:g} пт. Сопоставить с одной строкой применённого шрифта в PDF", True)


def page_start(p, ppr, previous):
    for layer in reversed(ppr):
        node = child(layer, "pageBreakBefore")
        if node is not None:
            if on(node):
                return True
            break
    for x in p.iter():
        if x.tag == W + "br" and attr(x, "type") == "page":
            return True
        if x.tag == W + "t" and x.text and x.text.strip():
            break
    if previous is None:
        return True
    for x in reversed(list(previous.iter())):
        if x.tag == W + "br" and attr(x, "type") == "page":
            return True
        if x.tag == W + "t" and x.text and x.text.strip():
            break
    return False

def inspect_heading(p, text, structural, numbered, level, pp, runs, out, where, prev, following, styles):
    problems = []
    title = structural[2] if structural else numbered[3] if numbered else text
    if structural and structural[1]:
        problems.append("У структурного заголовка есть номер")
    if text.endswith("."):
        problems.append("Точка в конце заголовка")
    if not title[:1].isupper():
        problems.append("Заголовок начинается со строчной буквы")
    if title.isupper() and len(title.split()) > 1 or any(props["caps"] for _, props in runs):
        problems.append("Заголовок целиком набран прописными")
    if structural and title.isupper() and len(title) > 1 and "Заголовок целиком набран прописными" not in problems:
        problems.append("Структурный заголовок целиком набран прописными")
    if any(not props["b"] for _, props in runs):
        problems.append("Часть заголовка без полужирного начертания")
    if structural:
        if alignment(pp) != "center":
            problems.append("Заголовок не по центру")
        out.put(STRUCT, where, problems)
    else:
        if alignment(pp) != "both":
            problems.append(f"Выравнивание {alignment(pp)}, требуется по ширине")
        indent = indent_problem(pp, 709)
        if indent:
            if "не определён" in indent:
                out.put(HEAD, where, indent, True)
            else:
                problems.append(indent)
        if any(props.get("u", "none") not in {"none", "0", "false"} for _, props in runs):
            problems.append("Подчёркивание заголовка")
        if "\u00ad" in text or p.find(".//" + W + "softHyphen") is not None:
            problems.append("Принудительный перенос слова")
        out.put(HEAD, where, problems)
        depth = numbered[1].count(".") if numbered else level
        if numbered and numbered[2]:
            out.put(HEAD_LEVEL, where, "Точка после последней цифры номера")
        if level is not None and level < 9 and depth is not None:
            out.put(HEAD_LEVEL, where, [] if depth == level else
                    f"Уровень в структуре Word {level + 1}, в номере заголовка {depth + 1}")
        if depth == 0:
            confirmed = page_start(p, pp, prev)
            out.put(SECTION_BREAK, where, [] if confirmed else
                    "В абзаце и непосредственно перед ним нет явного разрыва страницы. Сверить начало в PDF", True)
        elif depth is not None:
            keep = next((child(layer, "keepNext") for layer in reversed(pp)
                         if child(layer, "keepNext") is not None), None)
            out.put(HEAD_NEXT, where, [] if on(keep) else
                    "Связь с последующим абзацем отключена. Проверить фактическую страницу в PDF", True)
    gap_after(pp, following, out=out, where=where, styles=styles)


def check_lists(entries, out):
    for group in entries:
        for i, (where, text, marker, pp, lvl, prev, depth) in enumerate(group):
            problems = []
            if i == 0 and not prev.rstrip().endswith(":"):
                problems.append("Вводный абзац перед перечислением не заканчивается двоеточием")
            if marker:
                if not re.fullmatch(r"-|[а-яё]\)|\d+\)", marker):
                    problems.append(f"Маркер «{marker}» не соответствует образцам СТО")
            elif lvl is None:
                out.put(LIST, where, "Определение номера или маркера списка не найдено", True)
            else:
                fmt = attr(child(lvl, "numFmt"))
                pattern = attr(child(lvl, "lvlText"), default="")
                if fmt == "bullet":
                    if pattern != "-":
                        problems.append(f"Маркер «{pattern}», требуется дефис")
                elif not re.fullmatch(r"%[1-9]\)", pattern):
                    problems.append(f"Шаблон маркера «{pattern}», требуется буква или цифра со скобкой")
                elif fmt not in {"decimal", "russianLower"}:
                    out.put(LIST, where, f"Сверить алфавит или формат нумерации {fmt}", True)
            if text and text[0].isalpha() and not text[0].islower():
                problems.append("Текст позиции начинается с прописной буквы")
            nested = i + 1 < len(group) and group[i + 1][-1] > depth
            expected = ":" if nested else "." if i == len(group) - 1 else ";"
            if not text.endswith(expected):
                problems.append(f"В конце позиции ожидается «{expected}»")
            if alignment(pp) != "both":
                problems.append(f"Выравнивание {alignment(pp)}, требуется по ширине")
            indent = indent_problem(pp, 709, list_item=True)
            if indent:
                if "не определён" in indent:
                    out.put(LIST, where, indent, True)
                else:
                    problems.append(indent)
            out.put(LIST, where, problems)


def check(docx: Path, pdf: Path | None, report):
    """Inspect a DOCX package without modifying it. Pagination is separately checked against PDF."""
    with ZipFile(docx) as archive:
        links = related(archive)
        doc = xml_part(archive, SEQ)
        out = Findings(report)
        styles = Styles(archive, links, out)
        settings = xml_part(archive, links.get("settings", "word/settings.xml"))
        note_parts = {name: xml_part(archive, links.get(name, f"word/{name}.xml"))
                      for name in ("footnotes", "endnotes")}
    if doc is None or child(doc, "body") is None:
        report.add("DOCX · Основной текст", "review", str(docx), "Основная часть документа Word не распознана")
        return
    masso = report.masso
    out.expect(FONT, SIZE, LINE, BODY, STRUCT, HEAD, HEAD_LEVEL, HEAD_GAP, HEAD_NEXT, SECTION_BREAK,
               TOC, TABLE_CAP, TABLE_GAP, FIG_CAP, CELL, LIST)
    if masso:
        out.expect(CELL_SIZE, WHITE, CELL_CENTER, FRAME, PICTURE_CENTER)
    geometry(doc, settings, out, masso)
    blocks = list(children(child(doc, "body"), {W + "p", W + "tbl"}))
    labels = [text_of(x).strip() if x.tag == W + "p" else "" for x in blocks]
    first = 0
    for i, text in enumerate(labels):
        match = STRUCT_RX.fullmatch(text)
        if match and match[2].casefold() in {"содержание", "введение"}:
            earlier = " ".join(labels[:i]).casefold()
            if re.search(r"пояснительная записка|министерство|задание\b|курсов(?:ая|ой) (?:работ|проект)", earlier):
                first = i
            break
    toc, bibliography, appendix = False, False, False
    list_groups, last_li = [], -2
    table_no = 0
    for i in range(first, len(blocks)):
        p, txt = blocks[i], labels[i]
        prev = blocks[i - 1] if i else None
        following = blocks[i + 1] if i + 1 < len(blocks) else None
        if p.tag == W + "tbl":
            table_no += 1
            prev_title = labels[i - 1] if i else ""
            label = prev_title[:80] if re.match(r"(?:Таблица|Продолжение таблицы)\s", prev_title, re.I) else f"Таблица в тексте {table_no}"
            check_table(p, styles, out, masso, label)
            table_gap(p, following, styles, out, label + ", под таблицей")
            continue
        pp, rp, style_name, numid, lvl = paragraph_style(p, styles)
        pos = f"Абзац {i + 1} «{txt[:60]}»" if txt else f"Абзац {i + 1}"
        if masso and (next(p.iter(W + "drawing"), None) is not None or
                      next(p.iter(V + "imagedata"), None) is not None):
            picture_frame(p, pp, out, pos)
        if not txt:
            continue
        runs = list(parts(p, styles, rp))
        if not runs:
            continue
        txt = "".join(v for v, _ in runs).strip()
        structural = STRUCT_RX.fullmatch(txt)
        numbered = HEAD_RX.fullmatch(txt)
        toc_style = bool(re.search(r"^(?:toc|оглавление|содержание)\s*\d", style_name, re.I))
        level = integer(get_from(pp, "outlineLvl"))
        heading_style = bool(re.search(r"^(?:heading|заголовок)\s*\d", style_name, re.I))
        toc_entry = toc_style or (toc and not structural and
                                  (next(p.iter(W + "tab"), None) is not None or
                                   any("PAGEREF" in (x.text or "") for x in p.iter(W + "instrText"))))
        if structural and not toc_entry:
            st = structural[2].casefold()
            toc = st == "содержание"
            bibliography = st == "список использованных источников"
            appendix = st.startswith("приложени")
        caption = re.match(r"^(рисунок|таблица|продолжение таблицы)\s+" + ID_RX +
                           r"(?=\s*[-–—]|\s*$)", txt, re.I)
        if not caption:
            caption = re.fullmatch(r"(рисунок)\s+" + ID_RX + r"\s*\(\s*лист\s+\d+\s+из\s+\d+\s*\)", txt, re.I)
        if not caption and following is not None and following.tag == W + "tbl":
            caption = re.match(r"^(таблица)\s+" + ID_RX + r"\b", txt, re.I)
        note = bool(re.match(r"^Примечани[ея](?:\s*[-–—.:]|\s*$)", txt, re.I)) or bool(re.search("примечан|footnote text|endnote text", style_name, re.I))
        fig = bool(caption and caption[1].casefold() == "рисунок")
        sizes = {20, 22, 24, 28} if appendix or note or fig else {28}
        visible_type(styles, runs, out, pos, sizes, SIZE)
        check_line(pp, out, pos)
        if toc_entry:
            issues = ["Есть полужирное или курсивное начертание"] if any(x["b"] or x["i"] for _, x in runs) else []
            out.put(TOC, pos, issues)
            continue
        # Bibliographic records often begin with "1 Автор...". Their numbers are not heading numbers.
        level_heading = heading_style or (level is not None and 0 <= level < 9)
        looks_heading = numbered and (level_heading or (
            not bibliography and not numid and not txt.endswith((".", ";", ":", "!", "?")) and
            (numbered[3][:1].isupper() or numbered[1].count(".") > 0)))
        if structural or not bibliography and (looks_heading or level_heading):
            inspect_heading(p, txt, structural, numbered, level, pp, runs, out, pos, prev, following, styles)
        elif caption:
            align = alignment(pp)
            if fig:
                out.put(FIG_CAP, pos, [] if align == "center" else f"Выравнивание {align}, требуется по центру")
            else:
                if caption[1].casefold() == "таблица":
                    table_gap(prev, p, styles, out, pos + ", над названием")
                ind = indent_problem(pp, 0)
                problems = [ind] if ind else []
                if align not in {"left", "start"}:
                    problems.append(f"Выравнивание {align}, требуется слева")
                out.put(TABLE_CAP, pos, problems, uncertain=bool(ind and "не определён" in ind and len(problems) == 1))
        elif not bibliography and (numid not in {None, "0"} or ITEM_RX.match(txt)):
            item = ITEM_RX.match(txt)
            before = labels[i - 1] if i else ""
            if i != last_li + 1:
                list_groups.append([])
            depth = integer(attr(lvl, "ilvl")) or 0
            if item and item["marker"][0].isdigit() and list_groups[-1] and list_groups[-1][-1][1].endswith(":"):
                depth = list_groups[-1][-1][-1] + 1
            list_groups[-1].append((pos, item["body"] if item else txt, item["marker"] if item else "",
                                    pp, lvl, before, depth))
            last_li = i
        elif not (note or bibliography or next(p.iter(M + "oMathPara"), None) is not None):
            ind = indent_problem(pp, 709)
            problems = [ind] if ind else []
            if alignment(pp) != "both":
                problems.append(f"Выравнивание {alignment(pp)}, требуется по ширине")
            out.put(BODY, pos, problems, uncertain=bool(ind and "не определён" in ind and len(problems) == 1))
    for key, notes in note_parts.items():
        if notes is None:
            continue
        label = "Сноска" if key == "footnotes" else "Концевая сноска"
        for note in notes:
            if attr(note, "type", "normal") != "normal":
                continue
            for idx, p in enumerate(note.iter(W + "p"), 1):
                pp, rp, _, _, _ = paragraph_style(p, styles)
                runs = list(parts(p, styles, rp))
                if runs:
                    where = f"{label} {attr(note, 'id', '?')}, абз. {idx}"
                    visible_type(styles, runs, out, where, {20, 22, 24, 28}, SIZE)
                    check_line(pp, out, where)
    if next(doc.iter(W + "altChunk"), None) is not None:
        out.put(STYLES, "Вставленный внешний материал", "Оформление содержимого altChunk требует просмотра в редакторе", True)
    check_lists(list_groups, out)
    out.finish()
