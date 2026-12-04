"""Fit complete native draw.io diagrams to the printable area of one A4 sheet."""

import argparse
import html
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pymupdf

DOCS = Path(__file__).resolve().parents[3]
NUMBERS = {
    1: "fig33",
    7: "fig26",
    8: "fig32",
    10: "fig09",
    13: "fig04",
    15: "fig06",
    18: "fig25",
    25: "fig07",
    26: "fig15",
    30: "fig35",
    31: "fig01",
    33: "physical",
    34: "physical_graph",
    35: "physical_ops",
    36: "fig27",
    37: "backend_components",
    38: "fig30",
    39: "fig31",
    40: "fig08",
}
COORDS = ("x", "y", "width", "height")


def box(c):
    g = c.find("mxGeometry")
    return [float(g.get(k, 0)) for k in COORDS]


def place(c, x, y, width, height):
    g = c.find("mxGeometry")
    g.attrib.update({k: f"{v:.3f}" for k, v in zip(COORDS, (x, y, width, height))})


def style(c, **changes):
    entries = c.get("style", "").strip(";").split(";")
    c.set(
        "style",
        ";".join(
            [e for e in entries if e.split("=")[0] not in changes]
            + [f"{k}={v}" for k, v in changes.items()]
        )
        + ";",
    )


def route(c, points, by):
    ends = {}
    for side, obj, (px, py) in zip(
        ("exit", "entry"), ("source", "target"), (points[0], points[-1])
    ):
        x, y, w, h = box(by[c.get(obj)])
        ends.update(
            {side + "X": round((px - x) / w, 5), side + "Y": round((py - y) / h, 5)}
        )
    style(c, **ends, endSize=5, startSize=5, strokeWidth=0.85)
    g = c.find("mxGeometry")
    for child in list(g):
        g.remove(child)
    if len(points) > 2:
        a = ET.SubElement(g, "Array", {"as": "points"})
        for x, y in points[1:-1]:
            ET.SubElement(a, "mxPoint", x=str(x), y=str(y))


def dfd(by):
    # The label occupies the straight part of a flow. The inner diagonal has no labels.
    place(by["p0"], 322, 166, 94, 86)
    by["p0"].set("value", by["p0"].get("value").replace("<br><br>", ""))
    style(by["p0"], verticalAlign="middle")
    for right, groups in enumerate(
        (
            (("st", [1, 3]), ("te", [5, 7]), ("me", [9, 11]), ("ad", [13, 15])),
            (("llm", [21, 23]), ("dk", [25, 27]), ("sa", [17, 19]), ("mon", [29])),
        )
    ):
        for row, (key, flows) in enumerate(groups):
            cy = 47 + row * 106
            actor_x = 626 if right else 0
            place(by[key], actor_x, cy - 32, 112, 64)
            for lane, idx in enumerate(flows):
                y = cy + (0 if len(flows) == 1 else -18 + 36 * lane)
                outer = 626 if right else 112
                if row in (0, 3):
                    near = (350 - 18 * lane) if row == 0 else (332 + 18 * lane)
                    bend = 738 - near if right else near
                    face = 166 if row == 0 else 252
                    pts = [(outer, y), (bend, y), (bend, face)]
                else:
                    socket = 179 + (row - 1) * 39 + lane * 13
                    pts = [
                        (outer, y),
                        (439 if right else 299, y),
                        (416 if right else 322, socket),
                    ]
                edge = by[f"x_{idx}"]
                route(edge, pts if edge.get("source") == key else pts[::-1], by)
                place(by[f"x_{idx + 1}"], 447 if right else 122, y - 18, 169, 36)


def context(by):
    place(by["sys"], 323, 157, 111, 117)
    for right, keys in enumerate(
        (["p0", "p1", "p2", "p3", "p4"], ["ext", "loc", "dock", "mon"])
    ):
        for i, key in enumerate(keys):
            cy = 41 + i * 89 if not right else 47 + i * 113
            x = 576 if right else 20
            place(by[key], x, cy - 38, 169 if right else 161, 76)
            if not right:
                place(by[f"x_{1 + 3 * i}"], 0, cy - 14, 17, 28)
            idx = 16 + 2 * i if right else 2 + 3 * i
            edge = by[f"x_{idx}"]
            pts = [
                (576 if right else 181, cy),
                (457 if right else 296, cy),
                (434 if right else 323, 168 + i * (30 if right else 24)),
            ]
            route(edge, pts if edge.get("source") == key else pts[::-1], by)
            place(
                by[f"x_{idx + 1}"],
                461 if right else 187,
                cy - 26,
                109 if right else 104,
                52,
            )


def menu(by):
    # Each original card has an invisible connector anchor plus three bordered fields.
    cols = [(0, 158), (163, 144), (312, 159), (476, 132), (613, 133)]
    homes = [(6, 14), (14, 18), (18, 22), (22, 25), (25, 27)]
    keys = list(by)

    def card(k, x, y, w, h):
        place(by[k], x, y, w, h)
        number, text, children = [
            by[t] for t in keys[keys.index(k) + 1 : keys.index(k) + 4]
        ]
        side = 27 if children.get("value") else 16
        split = h / 2 if children.get("value") else h
        place(number, x, y, side, split)
        place(children, x, y + split, side, h - split)
        place(text, x + side, y, w - side, h)
        if not children.get("value"):
            style(children, strokeColor="none", fillColor="none")

    place(by["login"], 136, 0, 91, 33)
    card("root", 268, 0, 240, 33)
    for j, ((x, w), (start, end)) in enumerate(zip(cols, homes)):
        card("r" + str(j), x + 9, 52, w - 9, 33)
        for i in range(start, end):
            # Larger cards for descriptions when a column has fewer screens.
            step = min(62, 322 / (end - start))
            indent = 13 if i in (8, 9, 10, 12, 15, 20) else 0
            card(
                "n" + str(i),
                x + 9 + indent,
                95 + (i - start) * step,
                w - 9 - indent,
                step - 5,
            )
    place(by["x_109"], 0, 420, 746, 27)
    for e in by.values():
        if not e.get("edge"):
            continue
        src, dst = e.get("source"), e.get("target")
        x, y, w, h = box(by[src])
        tx, ty, tw, th = box(by[dst])
        if src == "login":
            points = [(x + w, y + h / 2), (tx, ty + th / 2)]
        elif src == "root":
            cx = x + w / 2
            dx = tx + tw / 2
            points = [(cx, y + h), (cx, 43), (dx, 43), (dx, ty)]
        else:
            gutter = x - 6
            points = [
                (x, y + h / 2),
                (gutter, y + h / 2),
                (gutter, ty + th / 2),
                (tx, ty + th / 2),
            ]
            if src.startswith("n"):
                points = [(x + 5, y + h), (x + 5, ty + th / 2), (tx, ty + th / 2)]
        route(e, points, by)


def proportional(by, number):
    vertices = [
        box(c) for c in by.values() if c.get("parent") == "1" and c.get("vertex")
    ]
    x0, y0 = (min(v[i] for v in vertices) for i in (0, 1))
    dx = max(x + w for x, y, w, h in vertices) - x0
    dy = max(y + h for x, y, w, h in vertices) - y0
    width, height = (490, 665) if number in (10, 26) else (740, 445)
    sx, sy = width / dx, height / dy
    for c in by.values():
        x, y, w, h = box(c)
        s = c.get("style", "")
        if c.get("vertex"):
            if c.get("parent") == "1":
                x, y = x - x0, y - y0
            place(c, x * sx, y * sy, w * sx, h * sy)
        for p in c.iter("mxPoint"):
            if p.get("as") == "offset":
                continue
            for k, origin, scale in [("x", x0, sx), ("y", y0, sy)]:
                if p.get(k):
                    p.set(k, str(round((float(p.get(k)) - origin) * scale, 3)))
        for k, axis in [
            ("startSize", sx if "horizontal=0;" in s else sy),
            ("size", sy),
            ("height", sy),
            ("width", sx),
            ("spacingTop", sy),
        ]:
            m = re.search(r"(?:^|;)" + k + r"=([\d.]+);", s)
            if m:
                style(c, **{k: round(float(m[1]) * axis, 2)})
        if "swimlane;" in s and "horizontal=0;" in s:
            style(c, startSize=24)
        if "ellipse;" in s and not c.get("value"):
            x, y, w, h = box(c)
            diameter = min(w, h)
            place(c, x + (w - diameter) / 2, y + (h - diameter) / 2, diameter, diameter)
        if c.get("edge"):
            style(c, endSize=4.2, startSize=4.2, strokeWidth=0.75)
        if number in (13, 15, 25, 40) and "rounded=1;" in s and c.get("value"):
            # Each activity stays centred on its original ports and can use more lane height.
            x, y, w, h = box(c)
            extra = min(8, h * 0.19)
            place(c, x, y - extra / 2, w, h + extra)


def scenario(by):
    lanes = [(0, 65), (65, 63), (128, 112), (240, 56), (296, 70), (366, 79)]
    for i, (y, h) in enumerate(lanes, 2):
        place(by[f"c{i}"], 0, y, 740, h)
        style(by[f"c{i}"], startSize=25)
    rects = {
        8: (44, 17, 16, 16),
        9: (28, 36, 94, 26),
        10: (134, 7, 113, 43),
        11: (177, 79, 22, 22),
        12: (134, 103, 108, 23),
        13: (301, 17, 16, 16),
        14: (323, 9, 115, 33),
        15: (78, 157, 129, 65),
        16: (94, 248, 142, 38),
        17: (242, 164, 109, 56),
        18: (238, 379, 122, 55),
        19: (396, 181, 22, 22),
        20: (413, 206, 74, 31),
        21: (480, 181, 22, 22),
        22: (450, 152, 83, 22),
        23: (568, 162, 112, 62),
        24: (452, 301, 147, 59),
        25: (556, 378, 124, 57),
        26: (646, 79, 22, 22),
        27: (515, 101, 129, 24),
        28: (649, 17, 16, 16),
        29: (507, 7, 138, 40),
        30: (710, 82, 16, 16),
        31: (686, 102, 52, 24),
        35: (257, 71, 26, 17),
        37: (121, 91, 26, 20),
        43: (264, 130, 116, 17),
        45: (428, 174, 34, 17),
        47: (506, 172, 58, 19),
        49: (494, 250, 76, 22),
        54: (663, 70, 26, 16),
        56: (678, 71, 24, 19),
    }
    for i, r in rects.items():
        place(by[f"c{i}"], *r)
    paths = {
        32: [(60, 25), (134, 25)],
        33: [(188, 50), (188, 79)],
        34: [(199, 90), (309, 90), (309, 33)],
        36: [(177, 90), (109, 90), (109, 157)],
        38: [(142, 222), (142, 248)],
        39: [(236, 267), (272, 267), (272, 220)],
        40: [(312, 220), (312, 379)],
        41: [(360, 405), (407, 405), (407, 203)],
        42: [(407, 181), (407, 146), (170, 146), (170, 157)],
        44: [(418, 192), (480, 192)],
        46: [(502, 192), (568, 192)],
        48: [(491, 203), (491, 301)],
        50: [(655, 224), (655, 378)],
        51: [(587, 360), (587, 378)],
        52: [(680, 406), (696, 406), (696, 137), (657, 137), (657, 101)],
        53: [(657, 79), (657, 33)],
        55: [(668, 90), (710, 90)],
    }
    for i, pts in paths.items():
        route(by[f"c{i}"], pts, by)


def spread_activities(by, number):
    """Give SQL statements and worker events their own space inside the original lanes."""
    if number == 25:
        rects = {
            12: (190, 243, 105, 66),
            13: (182, 361, 143, 57),
            19: (449, 240, 139, 71),
            20: (493, 354, 158, 72),
        }
        paths = {
            29: [(177, 163), (231, 163), (231, 243)],
            31: [(244, 309), (244, 361)],
            32: [(325, 389), (344, 389), (344, 191)],
            36: [(520, 75), (520, 240)],
            38: [(520, 311), (520, 354)],
            39: [(628, 354), (628, 84)],
        }
    else:
        rects = {
            13: (195, 102, 82, 68),
            16: (241, 199, 114, 61),
            18: (57, 300, 82, 52),
            19: (152, 289, 117, 70),
            20: (290, 312, 18, 22),
            21: (273, 282, 87, 26),
            22: (363, 303, 95, 48),
            48: (323, 306, 32, 15),
            51: (302, 348, 94, 18),
            24: (432, 200, 112, 61),
            27: (537, 382, 146, 52),
            29: (605, 51, 84, 28),
        }
        paths = {
            34: [(227, 58), (227, 102)],
            36: [(195, 136), (170, 136), (170, 77)],
            39: [(286, 58), (286, 199)],
            41: [(241, 229), (185, 229), (185, 77)],
            32: [(111, 58), (111, 300)],
            45: [(139, 324), (152, 324)],
            46: [(269, 324), (290, 323)],
            47: [(308, 323), (363, 323)],
            49: [(412, 303), (412, 278), (98, 278), (98, 300)],
            50: [
                (299, 334),
                (299, 364),
                (473, 364),
                (473, 280),
                (415, 280),
                (415, 175),
                (411, 175),
                (411, 165),
            ],
            52: [(403, 165), (403, 230), (432, 230)],
            53: [(514, 200), (514, 170)],
            55: [(579, 170), (579, 382)],
            56: [(683, 408), (696, 408), (696, 49)],
        }
        place(by["c15"], 265, 2, 61, 24)
    for i, rect in rects.items():
        place(by[f"c{i}"], *rect)
    for i, points in paths.items():
        route(by[f"c{i}"], points, by)


def deployment(by):
    blocks = {
        "br": (4, 0, 148, 57),
        "mon": (175, 0, 165, 57),
        "oai": (391, 0, 171, 57),
        "giga": (590, 0, 143, 57),
        "x_1": (0, 113, 740, 328),
        "x_2": (4, 411, 732, 27),
        "fe": (10, 125, 181, 104),
        "be": (289, 125, 195, 104),
        "g2g": (567, 125, 163, 104),
        "env": (10, 275, 190, 122),
        "dock": (256, 294, 112, 55),
        "db": (404, 257, 138, 72),
        "bak": (396, 354, 152, 52),
        "oll": (579, 276, 148, 77),
        "x_3": (16, 281, 190, 122),
        "x_4": (13, 278, 190, 122),
        "x_5": (553, 358, 180, 47),
    }
    for k, rect in blocks.items():
        place(by[k], *rect)
    paths = {
        6: ([(77, 57), (77, 125)], (12, 74, 117, 27)),
        26: ([(252, 57), (252, 91), (151, 91), (151, 125)], (166, 67, 92, 23)),
        16: ([(451, 125), (451, 57)], (392, 66, 121, 36)),
        14: ([(653, 125), (653, 57)], (589, 66, 128, 36)),
        8: ([(191, 168), (289, 168)], (196, 134, 89, 31)),
        12: ([(484, 168), (567, 168)], (487, 154, 77, 27)),
        10: ([(451, 229), (451, 257)], (396, 231, 50, 22)),
        18: ([(473, 229), (473, 244), (650, 244), (650, 276)], (522, 231, 92, 28)),
        20: ([(309, 229), (309, 294)], (259, 245, 100, 34)),
        22: ([(256, 320), (200, 320)], (205, 290, 49, 27)),
        24: ([(477, 354), (477, 329)], (485, 329, 58, 23)),
    }
    style(by["db"], size=5)
    for i, (points, rect) in paths.items():
        route(by[f"x_{i}"], points, by)
        place(by[f"x_{i + 1}"], *rect)


def expand_labels(by, number):
    """Use vacant space beside a label without covering a neighbour or a new route."""
    rectangles = {}
    obstacles = []
    for k, c in by.items():
        if c.get("parent") != "1" or not c.get("vertex"):
            continue
        x, y, w, h = box(c)
        s = c.get("style", "")
        if "swimlane;" in s and "horizontal=0;" in s:
            header = float(re.search(r"startSize=([\d.]+)", s)[1])
            obstacles += [(x, y, header, h), (x, y, w, 0.5), (x, y + h, w, 0.5)]
        elif (
            "umlLifeline" in s
            or "umlFrame" in s
            or (w > 400 and h > 150 and not c.get("value"))
        ):
            obstacles.extend([(x, y, w, 1), (x, y + h, w, 1)])
        else:
            rectangles[k] = (x, y, w, h)
    paths = []
    for c in by.values():
        if not c.get("edge"):
            continue
        g = c.find("mxGeometry")
        pts = []
        for side, anchor, kind in [
            ("source", "exit", "sourcePoint"),
            ("target", "entry", "targetPoint"),
        ]:
            end = c.get(side)
            if end:
                x, y, w, h = box(by[end])

                def frac(axis):
                    m = re.search(anchor + axis + r"=([\d.-]+);", c.get("style", ""))
                    return float(m[1]) if m else 0.5

                point = (x + w * frac("X"), y + h * frac("Y"))
            else:
                p = g.find(f"mxPoint[@as='{kind}']")
                if p is None:
                    continue
                point = (float(p.get("x", 0)), float(p.get("y", 0)))
            pts.append(point)
            if side == "source":
                pts.extend(
                    (float(v.get("x", 0)), float(v.get("y", 0)))
                    for v in g.findall("Array/mxPoint")
                )
        paths.extend(zip(pts, pts[1:]))

    def overlap(a, b):
        return all(
            a[i] < b[i] + b[i + 2] + 2.5 and b[i] < a[i] + a[i + 2] + 2.5
            for i in [0, 1]
        )

    def hits(rect, line):
        x, y, w, h = rect
        return bool(
            pymupdf.Rect(x - 0.25, y - 0.25, x + w + 0.25, y + h + 0.25).intersects(
                pymupdf.Rect(
                    min(line[0][0], line[1][0]) - 0.1,
                    min(line[0][1], line[1][1]) - 0.1,
                    max(line[0][0], line[1][0]) + 0.1,
                    max(line[0][1], line[1][1]) + 0.1,
                )
            )
        )

    W, H = (490, 665) if number in (10, 26) else (740, 445)
    for k, orig in list(rectangles.items()):
        c = by[k]
        s = c.get("style", "")
        x, y, w, h = orig
        if (
            not c.get("value")
            or c.get("parent") != "1"
            or "partialRectangle" in s
            or "swimlane;" in s
        ):
            continue
        free = s.startswith("text;")
        if not free and (number in (1, 31, 33, 34, 35) or "cylinder" in s):
            continue
        # Respect data store fields, label subdivisions and the borders of adjacent activities.
        other = [r for j, r in rectangles.items() if j != k] + obstacles
        if free and any(
            a <= x and b <= y and x + w <= a + d and y + h <= b + e
            for a, b, d, e in other
        ):
            continue

        def area(a, b):
            return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
                0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            )

        touching = [r for r in other if overlap(orig, r)]
        avoid = [r for r in other if not overlap(orig, r)]
        routes = [p for p in paths if not hits(orig, p)]
        limits = (
            (min(48, w * 0.72), min(31, h * 1.25))
            if free
            else (min(15, w * 0.3), min(15, h * 0.35))
        )
        added = [0, 0, 0, 0]
        # For sequence messages the baseline and the position above the arrow have meaning.
        for amount in (4, 2, 1):
            for _ in range(14):
                progressed = False
                for side in (0, 2, 1, 3):
                    if not free and number in (13, 15, 25, 40):
                        continue
                    if number in (10, 26) and (
                        side in (0, 3) or (side == 1 and added[1] >= 2)
                    ):
                        continue
                    if added[side] + amount > limits[side % 2]:
                        continue
                    trial = list(added)
                    trial[side] += amount
                    a, b, d, e = trial
                    r = (x - a, y - b, w + a + d, h + b + e)
                    if (
                        r[0] < -1
                        or r[1] < -1
                        or r[0] + r[2] > W + 1
                        or r[1] + r[3] > H + 1
                    ):
                        continue
                    if any(area(r, rr) > area(orig, rr) + 0.001 for rr in touching):
                        continue
                    if any(overlap(r, rr) for rr in avoid) or any(
                        hits(r, p) for p in routes
                    ):
                        continue
                    added = trial
                    progressed = True
                if not progressed:
                    break
        a, b, d, e = added
        rectangles[k] = (x - a, y - b, w + a + d, h + b + e)
        place(c, *rectangles[k])


def words(value):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", value)).split())


def typefit(c, number, fonts):
    value = c.get("value", "")
    if not value:
        return
    x, y, w, h = box(c)
    s = c.get("style", "")
    key = c.get("id")
    desired = 12
    if number == 8:
        desired = 11.8 if key.startswith("x_") else 16 if key == "p0" else 14
    if number == 30:
        desired = 10.5
    if "swimlane;" in s:
        start = float(re.search(r"startSize=([\d.]+)", s)[1])
        if "horizontal=0;" in s:
            w, h = h, start
        else:
            h = start
    if "shape=umlLifeline;" in s:
        h = float(re.search(r";size=([\d.]+)", s)[1])
        if "umlActor" in s:
            w = 90
    if "shape=umlFrame;" in s:
        w, h = 26, 13
    if "</div>" in value:
        h -= 7
    if "cylinder" in s:
        h -= 12
    # Retain semantic lines in formatted cards. Join manual wraps in ordinary labels.
    if "<" not in value.replace("<br>", "") and not (
        "swimlane;" in s and "horizontal=0;" in s
    ):
        value = value.replace("<br>", " ")
    value = re.sub(
        r"(<span[^>]*>)((?:(?!</span>).)+)(</span>)",
        lambda m: m[1] + m[2].replace("<br>", " ") + m[3],
        value,
    )
    value = re.sub(r"font-size:[\d.]+px;?", "", value)
    value = value.replace("padding-bottom:3px", "padding-bottom:1px").replace(
        "margin-bottom:4px", "margin-bottom:1px"
    )
    value = value.replace('<span style="">', "<span>")
    c.set("value", value)
    lines = [
        html.unescape(re.sub("<[^>]+>", "", line)).strip()
        for line in re.split(r"<br\s*/?>|</div>", value)
    ]
    alloww = max(5, w - 3.6)
    allowh = max(5, h - 1.8)
    if c.get("parent") != "1":
        allowh = h + 0.5
    font = fonts[int("<b>" in value or "fontStyle=1;" in s)]

    def fits(size):
        count = 0
        for line in lines:
            if not line:
                continue
            length = 0
            for word in line.split():
                wordlen = font.text_length(word, fontsize=size)
                if wordlen > alloww:
                    return False
                gap = font.text_length(" ", fontsize=size) if length else 0
                if length and length + wordlen + gap > alloww:
                    count += 1
                    length = wordlen
                else:
                    length += wordlen + gap
            count += 1
        return count * size * 1.22 <= allowh

    size = desired
    while size > 4 and not fits(size):
        size = round(size - 0.25, 2)
    style(c, fontSize=size, spacing=0, spacingLeft=1, spacingRight=1, whiteSpace="wrap")
    if s.startswith("text;") and "fillColor=#FFFFFF;" in s:
        style(c, fillColor="none", labelBackgroundColor="#FFFFFF")
    if c.get("parent") != "1":
        style(c, spacingLeft=2)
    if key == "p0" and number == 8:
        style(c, spacingLeft=4, spacingRight=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--font", type=Path, required=True, help="Times New Roman regular TTF"
    )
    parser.add_argument("--bold-font", type=Path, required=True)
    args = parser.parse_args()
    fonts = [pymupdf.Font(fontfile=str(p)) for p in (args.font, args.bold_font)]
    args.output.mkdir(parents=True, exist_ok=True)
    for number, prefix in NUMBERS.items():
        source = (
            next((DOCS / "diagrams").glob(prefix + "*.drawio"))
            if prefix.startswith("fig")
            else DOCS / "coursework/figure-sources" / (prefix + ".drawio")
        )
        doc = ET.parse(source)
        by = {c.get("id"): c for c in list(doc.find(".//root"))[2:]}
        original = {k: words(c.get("value", "")) for k, c in by.items()}
        if number in (7, 8, 13, 30, 39):
            {7: context, 8: dfd, 13: scenario, 30: menu, 39: deployment}[number](by)
        else:
            proportional(by, number)
            expand_labels(by, number)
            if number in (15, 25):
                spread_activities(by, number)
            if number == 26:
                place(by["c21"], 134, 415, 178, 13)
                place(by["c24"], 347, 531, 113, 21)
            if number == 38:
                for k in ("x_9", "x_12"):
                    x, y, w, h = box(by[k])
                    place(by[k], x - 2, y - 5, w + 4, h + 10)
            if number == 36:
                x, y, w, h = box(by["x_17"])
                place(by["x_17"], x - 9, y - 5, w + 19, h + 10)
        for key, c in by.items():
            typefit(c, number, fonts)
            assert words(c.get("value", "")) == original[key], (number, key)
        ET.indent(doc)
        doc.write(
            args.output / f"{number:02}.drawio", encoding="utf-8", xml_declaration=True
        )


if __name__ == "__main__":
    main()
