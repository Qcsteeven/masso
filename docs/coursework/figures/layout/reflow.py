"""Lay out the original MASSO draw.io cells on individual A4 figure sheets."""

import argparse
import bisect
from collections import defaultdict
from copy import deepcopy
import json
import textwrap
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree as E

tool_dir = Path(__file__).resolve().parent
docs = tool_dir.parents[2]
src = {
    16: docs / "diagrams/fig12_session.drawio",
    17: docs / "coursework/figure-sources/verification_sequence.drawio",
    32: docs / "coursework/figure-sources/logic.drawio",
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
        16: [12, 12, 12],
        17: [11, 11, 11],
        32: [14, 14, 12],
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
        new = [72 + 108 * i for i in range(len(keys))]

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

        yy = lambda y: 87 + y - low
        selected = []
        for co in original:
            c = deepcopy(co)
            k = cid(c)
            x, y, b, h = dims(c)
            s = c.get("style", "")
            if k in lifes:
                if k not in active:
                    continue
                width = min(b, 103)
                geo(c, xx(lifes[k]) - width / 2, 5, width, high - low + 88)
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
                top = 61 if y < low else yy(y)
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
        if n == 16 and low == 570:
            guard = deepcopy(by["c42"])
            frame_id = "c2"
            f = next(c for c in selected if cid(c) == frame_id)
            gx, gy, _, _ = dims(f)
            _, _, bw, bh = dims(guard)
            geo(guard, gx + 50, gy + 1, bw, bh)
            selected.append(guard)
        page(n, title, selected)


seq(
    16,
    [95, 570, 1478, 2318],
    [
        "Запрос запуска и проверка доступности",
        "Подготовка среды и активация сессии",
        "Приостановка и возобновление сессии",
    ],
)
seq(
    17,
    [98, 710, 1410, 2044],
    [
        "Отправка и переход к проверке",
        "Проверки, оценка и профиль навыков",
        "Протокол, очистка среды и получение результата",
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
            field = re.sub("<[^>]+>", "", row.get("value", ""))
            lines = textwrap.wrap(field, width=31 if k == "user" else 26)
            ht = max(ht, 19 * len(lines) + 3)
            geo(row, 0, cy, bw, ht)
            cy += ht
            style(row, spacingLeft=2, spacingRight=1)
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


er("Пользователи, навыки и шаблоны", "role user ur rt sk us dom tt sr ts tpl")
er("Назначения, сессии и результаты", "user tpl asg run ses acc ev hint vr rep")
er("Эксплуатация и безопасность", "llmp llms sp al se ag")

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
