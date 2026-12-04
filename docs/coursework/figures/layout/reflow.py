"""Lay out the original MASSO draw.io cells on individual A4 figure sheets."""

import argparse
import bisect
from collections import defaultdict
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree as E

tool_dir = Path(__file__).resolve().parent
docs = tool_dir.parents[2]
src = {
    16: docs / "diagrams/fig12_session.drawio",
    17: docs / "coursework/figure-sources/verification_sequence.drawio",
    30: docs / "diagrams/fig35_ui_structure.drawio",
    32: docs / "coursework/figure-sources/logic.drawio",
    39: docs / "diagrams/fig31_c4_deployment.drawio",
}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path, help="Directory for editable print sheets")
parser.add_argument("--node", default="node", help="Node.js executable")
parser.add_argument("--elk-js", type=Path, help="Optional path to elk.bundled.js")
args = parser.parse_args()
dst = args.output
dst.mkdir(parents=True, exist_ok=True)


def cells(number):
    return list(E.parse(src[number]).find(".//root"))[2:]


captions = defaultdict(list)
coverage = defaultdict(set)


def dims(c):
    g = c.find("mxGeometry")
    return tuple(float(g.get(s, 0)) for s in ("x", "y", "width", "height"))


def geo(c, x, y, b, h):
    g = c.find("mxGeometry")
    for k, v in zip(("x", "y", "width", "height"), (x, y, b, h)):
        g.set(k, str(round(v, 3)))


def cid(c):
    return c.get("id")


def style(c, **opts):
    s = c.get("style", "")
    for k, v in opts.items():
        s = re.sub(r"(^|;)" + k + r"=[^;]*;", r"\1", s)
        s += f"{k}={v};"
    c.set("style", s)


def route(c, pts, by):
    s, t = by[c.get("source")], by[c.get("target")]
    if len(pts) < 2:
        raise Exception(cid(c))
    props = {}
    for p, g, pref in [(pts[0], s, "exit"), (pts[-1], t, "entry")]:
        x, y, b, h = dims(g)
        props[pref + "X"] = round((p[0] - x) / b, 5)
        props[pref + "Y"] = round((p[1] - y) / h, 5)
    style(c, **props)
    g = c.find("mxGeometry")
    g.clear()
    g.attrib.update(relative="1", **{"as": "geometry"})
    if pts[1:-1]:
        arr = E.SubElement(g, "Array", {"as": "points"})
        for x, y in pts[1:-1]:
            E.SubElement(arr, "mxPoint", x=str(x), y=str(y))


def page(n, title, items):
    key = f"{n}-{len(captions[n]) + 1}"
    captions[n].append(title)
    doc = E.parse(src[n])
    r = doc.find(".//root")
    root = list(r)
    for c in root[2:]:
        r.remove(c)
    for c in items:
        r.append(c)
        coverage[n].add(cid(c))
    ids = [cid(c) for c in items]
    assert len(ids) == len(set(ids))
    for c in items:
        assert all(c.get(k) in ids for k in ["source", "target"] if c.get(k))
        assert c.get("parent") == "1" or c.get("parent") in ids
    # Enlarge small original labels for their measured print area. Keep text, HTML line breaks and shapes.
    minfont = {
        16: [12, 12, 13, 13, 13],
        17: [10, 10, 11, 10, 10, 11],
        30: [14, 14, 14, 10],
        32: [11, 11, 13, 12, 11],
        39: [11, 11, 11],
    }[n][len(captions[n]) - 1]
    for c in items:
        if not c.get("value"):
            continue
        c.set(
            "style",
            re.sub(
                r"fontSize=(\d+(?:\.\d+)?);",
                lambda m: f"fontSize={max(minfont, float(m[1])):g};",
                c.get("style", ""),
            ),
        )
        c.set(
            "value",
            re.sub(
                r"font-size:(\d+)px",
                lambda m: f"font-size:{max(minfont, int(m[1]))}px",
                c.get("value"),
            ),
        )
    doc.find(".//diagram").set("name", title)
    E.indent(doc)
    doc.write(dst / (key + ".drawio"), encoding="utf-8", xml_declaration=True)


def seq(n, bounds, titles):
    original = cells(n)
    lifes = {
        cid(c): dims(c)[0] + dims(c)[2] / 2
        for c in original
        if "shape=umlLifeline;" in c.get("style", "")
    }
    by = {cid(c): c for c in original}
    nearest = lambda x: min(lifes, key=lambda k: abs(lifes[k] - x))

    def pt(p):
        return float(p.get("x", "0")), float(p.get("y", "0"))

    for low, high, title in zip(bounds, bounds[1:], titles):
        active = set()
        events = {}
        for c in original:
            if c.get("edge") != "1" or "endArrow=none;" in c.get("style", ""):
                continue
            g = c.find("mxGeometry")
            a, b = [
                pt(g.find(f'mxPoint[@as="{t}Point"]')) for t in ["source", "target"]
            ]
            if low <= a[1] < high:
                active.update([nearest(a[0]), nearest(b[0])])
                events[cid(c)] = (a, b)
        keys = sorted(active, key=lifes.get)
        centers = [lifes[k] for k in keys]
        new = [85 + 152 * i for i in range(len(keys))]

        def xx(x):
            # Retain the offsets of activation bars, loop corners and arrowheads from the lifeline.
            i = min(range(len(keys)), key=lambda i: abs(centers[i] - x))
            if abs(centers[i] - x) <= 40:
                return new[i] + x - centers[i]
            if x < centers[0]:
                return new[0] + max(-74, x - centers[0])
            if x > centers[-1]:
                return new[-1] + min(122, x - centers[-1])
            i = bisect.bisect_right(centers, x) - 1
            return new[i] + (x - centers[i]) / (centers[i + 1] - centers[i]) * (
                new[i + 1] - new[i]
            )

        padding = 22 if n == 16 and low == 1869 else 0
        yy = lambda y: 87 + padding + y - low
        selected = []
        for co in original:
            c = deepcopy(co)
            k = cid(c)
            x, y, b, h = dims(c)
            s = c.get("style", "")
            if k in lifes:
                if k not in active:
                    continue
                width = min(b, 146)
                geo(c, xx(lifes[k]) - width / 2, 5, width, high - low + 88 + padding)
            elif "shape=umlFrame;" in s:
                if y + h <= low or y >= high:
                    continue
                left = min(xx(x), new[-1] - 40)
                right = max(xx(x + b), left + 66)
                inside = [
                    new[i] for i, k0 in enumerate(keys) if x <= lifes[k0] <= x + b
                ]
                if inside:
                    left = min(left, min(inside) - 60)
                    right = max(right, max(inside) + 21)
                top = 61 + padding if y < low else yy(y)
                geo(c, left, top, right - left, yy(min(high, y + h)) - top)
            elif c.get("edge") == "1":
                g = c.find("mxGeometry")
                points = list(g.iter("mxPoint"))
                sy = pt(points[0])[1]
                if not low <= sy < high:
                    continue
                for p in points:
                    px, py = pt(p)
                    p.set("x", str(round(xx(px), 2)))
                    p.set("y", str(round(yy(py), 2)))
            elif not c.get("value"):
                if y + h <= low or y >= high or nearest(x + b / 2) not in active:
                    continue
                geo(c, xx(x), yy(max(low, y)), b, min(high, y + h) - max(y, low))
            else:
                if not low <= y < high:
                    continue
                prev = "c" + str(int(k[1:]) - 1)
                if prev in events:
                    a, z = events[prev]
                    oldmid = (a[0] + z[0]) / 2
                    newmid = (xx(a[0]) + xx(z[0])) / 2
                    left = (
                        newmid + (x - oldmid)
                        if nearest(a[0]) != nearest(z[0])
                        else xx(a[0]) + x - a[0]
                    )
                else:
                    left = xx(x) if x > centers[0] else max(0, xx(x))
                if n == 17 and k == "c38":
                    frame = next(z for z in selected if cid(z) == "c3")
                    left = dims(frame)[0] + 53
                geo(c, left, yy(y), b, h)
            selected.append(c)
        if n == 16 and low in [570, 1049, 1869]:
            guard = deepcopy(by["c47" if low == 1869 else "c42"])
            frame_id = "c5" if low == 1869 else "c2"
            f = next(c for c in selected if cid(c) == frame_id)
            gx, gy, _, _ = dims(f)
            _, _, bw, bh = dims(guard)
            geo(guard, gx + 50, gy + 1, bw, bh)
            selected.append(guard)
        page(n, title, selected)


seq(
    16,
    [95, 570, 1049, 1478, 1869, 2318],
    [
        "Запрос запуска и проверка доступности",
        "Подготовка среды по виду практикума",
        "Активация сессии и подключение интерфейса",
        "Приостановка сессии",
        "Возобновление сессии",
    ],
)
seq(
    17,
    [98, 416, 710, 1062, 1410, 1686, 2044],
    [
        "Ручная и автоматическая отправка",
        "Сбор журнала и переход к проверке",
        "Выполнение проверок и расчёт балла",
        "Обновление профиля и рекомендаций",
        "Запись протокола и очистка среды",
        "Уведомление и получение результата",
    ],
)


def elk_layout(by, edges, dirs):
    children = [dict(id=k, width=dims(c)[2], height=dims(c)[3]) for k, c in by.items()]
    graph = dict(
        id="page",
        children=children,
        edges=[
            dict(id=cid(e), sources=[e.get("source")], targets=[e.get("target")])
            for e in edges
        ],
    )
    answer = subprocess.run(
        [
            args.node,
            str(tool_dir / "elk.cjs"),
            *([str(args.elk_js.resolve())] if args.elk_js else []),
        ],
        input=json.dumps(dict(graph=graph, dirs=dirs)),
        capture_output=True,
        text=True,
        check=True,
    )
    result = json.loads(answer.stdout)
    for c in result["children"]:
        geo(by[c["id"]], c["x"], c["y"], c["width"], c["height"])
    for e, r in zip(edges, result["edges"]):
        assert cid(e) == r["id"]
        s = r["sections"][0]
        pts = [s["startPoint"], *s.get("bendPoints", []), s["endPoint"]]
        route(e, [(p["x"], p["y"]) for p in pts], by)
    return result["width"], result["height"]


def er(title, lists):
    orig = cells(32)
    by = {cid(c): c for c in orig}
    ids = lists.split()
    verts = {k: deepcopy(by[k]) for k in ids}
    edges = [
        deepcopy(c)
        for c in orig
        if c.get("source") in verts and c.get("target") in verts
    ]
    children = []
    for k, c in verts.items():
        rows = [deepcopy(v) for v in orig if v.get("parent") == k]
        x, y, b, h = dims(c)
        bw = 252 if k == "user" else 207
        cy = 38
        for row in rows:
            _, _, _, ht = dims(row)
            # Preserve the literal text and allow the long attribute lists to wrap.
            leng = len(re.sub("<[^>]+>", "", row.get("value", "")))
            ht = max(ht, 18 * math.ceil(leng / 32))
            geo(row, 0, cy, bw, ht)
            cy += ht
            children.append(row)
        geo(c, x, y, bw, cy)
    if not edges:
        for i, (k, c) in enumerate(verts.items()):
            _, _, b, h = dims(c)
            geo(c, 23 + (i % 3) * 224, 42 + (i // 3) * 184, b, h)
        frame = deepcopy(by["x_1"])
        geo(frame, 8, 4, 684, 392)
        label = deepcopy(by["x_2"])
        geo(label, 15, 9, 650, 24)
        note = deepcopy(by["x_28"])
        geo(note, 12, 405, 675, 47)
        selected = [frame, label] + list(verts.values()) + children + [note]
    else:
        elk_layout(verts, edges, ["DOWN", "RIGHT"])
        selected = list(verts.values()) + children + edges
    page(32, title, selected)


er("Учётные записи, роли и профиль навыков", "role user ur rt sk us")
er("Области, шаблоны и зависимости навыков", "dom tt sk sr ts tpl")
er("Назначения, запуски и принятые решения", "user tpl asg run ses acc")
er("Сессия, события и результаты", "ses ev hint vr rep acc")
er("Эксплуатация и безопасность", "llmp llms sp al se ag")


def ui(title, ids, notes=False):
    orig = cells(30)
    origby = {cid(c): c for c in orig}
    verts = {k: deepcopy(origby[k]) for k in ids}
    parts = []
    for k, c in verts.items():
        if k == "login":
            geo(c, 0, 0, 160, 49)
            continue
        idx = orig.index(origby[k])
        rows = [deepcopy(z) for z in orig[idx + 1 : idx + 4]]
        # Native screen cards consist of three separate rectangles and one invisible edge anchor.
        bw = 184
        heights = [20, 52, 19]
        y = 0
        for comp, h in zip(rows, heights):
            geo(comp, 0, y, bw, h)
            y += h
        geo(c, 0, 0, bw, y)
        parts.append((k, rows))
    edges = [
        deepcopy(c)
        for c in orig
        if c.get("source") in verts and c.get("target") in verts
    ]
    width, height = elk_layout(verts, edges, ["RIGHT", "DOWN"])
    for k, rows in parts:
        x, y, _, _ = dims(verts[k])
        for c in rows:
            _, cy, b, h = dims(c)
            geo(c, x, y + cy, b, h)
    other = []
    if notes:
        c = deepcopy(origby["x_109"])
        geo(c, 5, height + 6, width - 10, 54)
        other.append(c)
    page(
        30,
        title,
        edges + list(verts.values()) + [c for k, array in parts for c in array] + other,
    )


ui(
    "Вход и главное меню по ролям",
    ["login", "root", *["r" + str(i) for i in range(5)]],
    True,
)
ui("Экраны обучающегося", ["r0", *["n" + str(i) for i in range(6, 14)]])
ui(
    "Экраны преподавателя и методиста",
    ["r1", "r2", *["n" + str(i) for i in range(14, 22)]],
)
ui("Экраны администрирования", ["r3", "r4", *["n" + str(i) for i in range(22, 27)]])


def deploy(title, positions, paths, frame, stack=False, note=False):
    orig = cells(39)
    by = {cid(c): deepcopy(c) for c in orig}
    selected = {"x_1", "x_2", *positions}
    for k, box in positions.items():
        geo(by[k], *box)
    geo(by["x_1"], *frame)
    fx, fy, fw, fh = frame
    geo(by["x_2"], fx + 8, fy + 4, fw - 16, 35)
    if stack:
        x, y, b, h = positions["env"]
        for k, delta in [("x_3", 9), ("x_4", 5)]:
            geo(by[k], x + delta, y + delta, b, h)
            selected.add(k)
    if note:
        geo(by["x_5"], fx + 8, fy + fh - 45, fw - 16, 43)
        selected.add("x_5")
    for num, (pts, box) in paths.items():
        eid = "x_" + str(num)
        lid = "x_" + str(num + 1)
        route(by[eid], pts, by)
        geo(by[lid], *box)
        selected.update([eid, lid])
    page(39, title, [by[cid(c)] for c in orig if cid(c) in selected])


deploy(
    "Точка входа, прикладной сервер и база данных",
    {
        "br": (12, 62, 155, 80),
        "mon": (12, 196, 155, 70),
        "fe": (236, 60, 220, 127),
        "be": (514, 60, 210, 127),
        "db": (514, 275, 210, 85),
    },
    {
        6: ([(167, 98), (236, 98)], (167, 67, 68, 30)),
        26: ([(167, 228), (205, 228), (205, 156), (236, 156)], (102, 269, 110, 34)),
        8: ([(456, 126), (514, 126)], (448, 95, 74, 29)),
        10: ([(619, 187), (619, 275)], (623, 217, 85, 20)),
    },
    (225, 5, 510, 367),
)
deploy(
    "Учебные среды, хранение и резервное копирование",
    {
        "be": (20, 65, 210, 140),
        "dock": (298, 95, 146, 70),
        "env": (510, 62, 218, 145),
        "db": (20, 269, 210, 91),
        "bak": (300, 276, 190, 76),
    },
    {
        10: ([(124, 205), (124, 269)], (129, 224, 85, 22)),
        20: ([(230, 131), (298, 131)], (223, 87, 84, 39)),
        22: ([(444, 133), (510, 133)], (442, 99, 71, 31)),
        24: ([(300, 314), (230, 314)], (231, 286, 67, 22)),
    },
    (8, 4, 743, 409),
    True,
    True,
)
deploy(
    "Модели и внешние поставщики",
    {
        "be": (26, 127, 225, 130),
        "g2g": (341, 67, 189, 108),
        "oll": (341, 270, 189, 98),
        "giga": (624, 74, 137, 83),
        "oai": (624, 215, 137, 113),
    },
    {
        12: ([(251, 160), (286, 160), (286, 122), (341, 122)], (258, 88, 83, 19)),
        14: ([(530, 120), (624, 120)], (529, 76, 93, 39)),
        16: (
            [(251, 218), (280, 218), (280, 224), (568, 224), (568, 266), (624, 266)],
            (522, 226, 99, 36),
        ),
        18: ([(151, 257), (151, 317), (341, 317)], (198, 290, 97, 22)),
    },
    (8, 4, 535, 385),
)
for n in src:
    missing = {cid(c) for c in cells(n)} - coverage[n]
    assert not missing, (n, missing)
    print(n, len(coverage[n]), len(captions[n]))

# Validate the source correspondence independently of the packing and routing logic.
for number in src:
    originals = {cid(cell): cell for cell in cells(number)}
    for sheet in range(1, len(captions[number]) + 1):
        result = E.parse(dst / f"{number}-{sheet}.drawio").find(".//root")
        for cell in list(result)[2:]:
            original = originals[cid(cell)]
            for attr in ("source", "target", "parent", "vertex", "edge"):
                assert original.get(attr) == cell.get(attr), (
                    number,
                    sheet,
                    cid(cell),
                    attr,
                )
            strip_font_size = lambda value: re.sub(
                r"font-size:\d+px", "font-size", value
            )
            assert strip_font_size(cell.get("value", "")) == strip_font_size(
                original.get("value", "")
            )
