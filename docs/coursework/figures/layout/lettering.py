"""Finish editable print sheets with orthogonal routes and clear lettering."""

import argparse
import html
import math
import re
from bisect import bisect_right
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from statistics import median
from xml.etree import ElementTree as ET

import pymupdf
from compact import box, place, style

# These source annotations are explained in the coursework text before the diagrams.
REPORT_NOTES = {
    "18": ("x_30",),
    "30": ("x_109",),
    "33": ("x_10",),
    "34": ("x_14",),
    "35": ("x_1",),
    "37": ("x_7",),
    "38": ("x_18", "x_37"),
    "39": ("x_5",),
    "01": ("x_80",),
    "32-3": ("x_28",),
}

# Reference units are draw.io pixels before the A4 illustration is scaled.
BODY = {
    "01": 9,
    "07": 10.3,
    "08": 10.7,
    "10": 8.7,
    "13": 10.5,
    "15": 9.3,
    "16-1": 7.35,
    "16-2": 12.5,
    "16-3": 11.8,
    "17-1": 13.5,
    "17-2": 10,
    "17-3": 13.5,
    "18": 11.5,
    "25": 9.5,
    "26": 8.5,
    "30": 9,
    "31": 8,
    "32-1": 12.6,
    "32-2": 14.8,
    "32-3": 8.3,
    "33": 8,
    "34": 8.2,
    "35": 10,
    "36": 8.5,
    "37": 7.8,
    "38": 8,
    "39": 9.3,
    "40": 9.3,
}

# Minimum gaps between consecutive lifelines, in body-font units, fitted for A4.
COLUMNS = {
    "10": [14, 19, 19],
    "16-1": [10, 19, 34],
    "16-2": [9, 9, 9, 9, 8],
    "16-3": [12, 9, 41, 17, 9],
    "17-1": [15.5, 8, 9, 9, 8, 9],
    "17-2": [9, 9, 9, 9],
    "17-3": [13.6] * 6,
    "26": [22, 9, 9, 15.5],
}


def attrs(c):
    return dict(s.split("=", 1) for s in c.get("style", "").split(";") if "=" in s)


def context_routes(by, number):
    if number == 7:
        for right, actors in enumerate(
            (["p0", "p1", "p2", "p3", "p4"], ["ext", "loc", "dock", "mon"])
        ):
            for i, key in enumerate(actors):
                cy = 41 + i * 89 if not right else 47 + i * 113
                outer = 576 if right else 181
                end = 434 if right else 323
                socket = 168 + i * (30 if right else 24)
                track = ([443, 453, 453, 443] if right else [317, 307, 298, 307, 317])[
                    i
                ]
                p = [(outer, cy), (track, cy), (track, socket), (end, socket)]
                idx = 16 + 2 * i if right else 2 + 3 * i
                e = by[f"x_{idx}"]
                set_path(e, by, p if e.get("source") == key else p[::-1])
                place(
                    by[f"x_{idx + 1}"],
                    (track + 4 if right else outer + 2),
                    cy - 47,
                    (outer - track - 8 if right else track - outer - 4),
                    44,
                )
        return
    for right, groups in enumerate(
        (
            (("st", [1, 3]), ("te", [5, 7]), ("me", [9, 11]), ("ad", [13, 15])),
            (("llm", [21, 23]), ("dk", [25, 27]), ("sa", [17, 19]), ("mon", [29])),
        )
    ):
        for row, (key, flows) in enumerate(groups):
            cy = 47 + row * 106
            for lane, i in enumerate(flows):
                y = cy + (0 if len(flows) == 1 else -8 + 16 * lane)
                outer = 626 if right else 112
                if row in (0, 3):
                    bx = 350 - 18 * lane if row == 0 else 332 + 18 * lane
                    bx = 738 - bx if right else bx
                    pts = [(outer, y), (bx, y), (bx, 166 if row == 0 else 252)]
                else:
                    bx = (313 - 12 * lane) if row == 1 else (301 + 12 * lane)
                    bx = 738 - bx if right else bx
                    socket = 178 + (row - 1) * 42 + lane * 14
                    pts = [
                        (outer, y),
                        (bx, y),
                        (bx, socket),
                        (416 if right else 322, socket),
                    ]
                e = by[f"x_{i}"]
                set_path(e, by, pts if e.get("source") == key else pts[::-1])
                place(
                    by[f"x_{i + 1}"],
                    440 if right else 116,
                    y + 3 if lane else y - 42,
                    182,
                    39,
                )


def state_model(by):
    blocks = {
        "init": (0, 81, 10, 10),
        "starting": (67, 62, 122, 83),
        "active": (243, 58, 176, 107),
        "checking": (489, 62, 103, 83),
        "completed": (645, 62, 106, 83),
        "paused": (242, 254, 167, 53),
        "expired": (242, 354, 168, 58),
        "failed": (516, 349, 135, 69),
        "f1": (772, 80, 12, 12),
        "x_1": (774.5, 82.5, 7, 7),
        "f2": (431, 378, 12, 12),
        "x_2": (433.5, 380.5, 7, 7),
        "f3": (681, 378, 12, 12),
        "x_3": (683.5, 380.5, 7, 7),
        "x_5": (0, 49, 65, 29),
        "x_7": (143, 0, 120, 30),
        "x_9": (238, 433, 230, 16),
        "x_11": (159, 169, 112, 64),
        "x_13": (383, 169, 169, 77),
        "x_15": (345, 0, 197, 38),
        "x_17": (428, 242, 92, 19),
        "x_19": (385, 301, 164, 39),
        "x_21": (583, 7, 103, 27),
        "x_23": (593, 201, 98, 34),
        "x_26": (173, 313, 132, 37),
        "x_30": (0, 454, 775, 30),
    }
    for k, r in blocks.items():
        place(by[k], *r)
    points = {
        4: [(10, 86), (67, 86)],
        6: [(148, 62), (148, 39), (282, 39), (282, 58)],
        8: [(100, 145), (100, 429), (582, 429), (582, 418)],
        10: [(277, 165), (277, 254)],
        12: [(378, 254), (378, 165)],
        14: [(382, 58), (382, 43), (521, 43), (521, 62)],
        16: [(409, 279), (555, 279), (555, 145)],
        18: [(396, 307), (396, 344), (537, 344), (537, 349)],
        20: [(568, 62), (568, 39), (699, 39), (699, 62)],
        22: [(577, 145), (577, 349)],
        24: [(243, 152), (154, 152), (154, 384), (242, 384)],
        25: [(310, 307), (310, 354)],
        27: [(751, 86), (772, 86)],
        28: [(410, 384), (431, 384)],
        29: [(651, 384), (681, 384)],
    }
    for i, p in points.items():
        set_path(by["x_" + str(i)], by, p)


def at(c):
    return (float(c.get("x", 0)), float(c.get("y", 0)))


def terminals(c, by):
    g = c.find("mxGeometry")
    s = attrs(c)
    ends = []
    for k, tag in [("source", "exit"), ("target", "entry")]:
        if c.get(k):
            x, y, w, h = box(by[c.get(k)])
            u = float(s.get(tag + "X", 0.5))
            v = float(s.get(tag + "Y", 0.5))
            ends.append(
                (
                    (x + w * u, y + h * v),
                    0
                    if u in (0, 1) and v not in (0, 1)
                    else 1
                    if v in (0, 1)
                    else None,
                )
            )
        else:
            p = g.find(f'mxPoint[@as="{k}Point"]')
            ends.append((at(p), None))
    return ends


def set_path(c, by, points):
    g = c.find("mxGeometry")
    old = g.find("Array")
    if old is not None:
        g.remove(old)
    for k, tag, p in [("source", "exit", points[0]), ("target", "entry", points[-1])]:
        if c.get(k):
            x, y, w, h = box(by[c.get(k)])
            style(
                c,
                **{
                    tag + "X": round((p[0] - x) / w, 8),
                    tag + "Y": round((p[1] - y) / h, 8),
                    tag + "Perimeter": 0,
                },
            )
        else:
            end = g.find(f'mxPoint[@as="{k}Point"]')
            end.attrib.update(x=str(p[0]), y=str(p[1]))
    if len(points) > 2:
        arr = ET.SubElement(g, "Array", {"as": "points"})
        for x, y in points[1:-1]:
            ET.SubElement(arr, "mxPoint", x=f"{x:.5f}", y=f"{y:.5f}")
    style(c, edgeStyle="none", rounded=0, curved=0)


def orthogonal(c, by):
    (a, first), (b, last) = terminals(c, by)
    raw = [a, *map(at, c.findall("mxGeometry/Array/mxPoint")), b]
    raw = [p for i, p in enumerate(raw) if not i or math.dist(p, raw[i - 1]) > 0.025]
    if len(raw) < 2:
        return [a, b]
    dirs = [int(abs(q[1] - p[1]) > abs(q[0] - p[0])) for p, q in pairwise(raw)]
    if first is not None:
        dirs[0] = first
    if last is not None and len(dirs) > 1:
        dirs[-1] = last
    if len(dirs) == 1 and first is not None and last is not None and first != last:
        dirs = [first, last]
        raw = [a, a, b]
    runs = []
    for i, d in enumerate(dirs):
        if runs and runs[-1][0] == d:
            runs[-1][1].append(raw[i + 1])
        else:
            runs.append((d, [raw[i], raw[i + 1]]))
    if len(runs) == 1:
        d = runs[0][0]
        j = 1 - d
        if abs(a[j] - b[j]) > 0.002:
            # Keep a direct connector when both rectangles have a common attachment level.
            for which, tag in [(1, "target"), (0, "source")]:
                if not c.get(tag) or (last if which else first) != d:
                    continue
                r = box(by[c.get(tag)])
                want = (a if which else b)[j]
                if r[j] + 1 < want < r[j] + r[j + 2] - 1:
                    v = list(b if which else a)
                    v[j] = want
                    if which:
                        b = tuple(v)
                    else:
                        a = tuple(v)
                    break
            else:
                m = (a[d] + b[d]) / 2
                p = list(a)
                q = list(b)
                p[d] = m
                q[d] = m
                return [a, tuple(p), tuple(q), b]
        return [a, b]
    values = [median(p[1 - d] for p in group) for d, group in runs]
    values[0] = a[1 - runs[0][0]]
    values[-1] = b[1 - runs[-1][0]]
    out = [a]
    for i in range(1, len(runs)):
        out.append(
            (values[i], values[i - 1])
            if runs[i - 1][0] == 0
            else (values[i - 1], values[i])
        )
    out.append(b)
    return [p for i, p in enumerate(out) if not i or math.dist(out[i - 1], p) > 0.001]


def intersects(a, b, pad=0.7):
    return (
        a[0] < b[0] + b[2] + pad
        and b[0] < a[0] + a[2] + pad
        and a[1] < b[1] + b[3] + pad
        and b[1] < a[1] + a[3] + pad
    )


def segment(p, q):
    return (min(p[0], q[0]), min(p[1], q[1]), abs(q[0] - p[0]), abs(q[1] - p[1]))


def bare(value):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", value)).split())


def wire_labels(by, paths):
    result = {}
    prev = None
    for k, c in by.items():
        if (
            c.get("value")
            and c.get("style", "").startswith("text;")
            and c.get("parent") == "1"
        ):
            # Split sequence sheets may contain repeated guards, while messages retain their original numbers.
            m = re.fullmatch(r"(.*?)(\d+)", k)
            neighbour = m[1] + str(int(m[2]) - 1) if m else ""
            owner = neighbour if neighbour in paths else prev
            if owner in paths and (
                neighbour in paths or not bare(c.get("value")).startswith("[")
            ):
                result[k] = owner
        prev = k
    return result


def box_obstacles(by, movable, number):
    fixed = []
    for k, c in by.items():
        if not c.get("vertex") or k in movable or c.get("parent") != "1":
            continue
        x, y, w, h = box(c)
        s = c.get("style", "")
        if "umlLifeline" in s:
            fixed.append((x, y, w, float(attrs(c).get("size", 38))))
        elif "umlFrame" in s:
            fixed.append((x, y, 40, 19))
        elif "horizontal=0;" in s and "swimlane;" in s:
            fixed.extend(
                [
                    (x, y, float(attrs(c)["startSize"]), h),
                    (x, y, w, 0),
                    (x, y + h, w, 0),
                ]
            )
        elif (
            number in (36, 37, 38, 39)
            and k in ("x_1", "bnd")
            or number == 38
            and not c.get("value")
            and w > 320
            and h > 55
        ):
            fixed.extend(
                [(x, y, w, 0), (x, y + h, w, 0), (x, y, 0, h), (x + w, y, 0, h)]
            )
        elif w > 0 and h > 0:
            fixed.append((x, y, w, h))
    return fixed


def lengths(font):
    @lru_cache(maxsize=65536)
    def measure(word):
        return font.text_length(word, fontsize=1)

    return measure


def fit_lines(text, width, size, measure):
    lines = []
    line = ""
    used = 0
    for word in text.split():
        wordwidth = measure(word) * size
        if line and used + measure(" ") * size + wordwidth > width:
            lines.append(line)
            line = ""
            used = 0
        used += wordwidth + (measure(" ") * size if line else 0)
        line = (line + " " + word).strip()
    if line:
        lines.append(line)
    width = max(
        sum(measure(t) * size for t in line.split())
        + (len(line.split()) - 1) * measure(" ") * size
        for line in lines
    )
    return lines, width + 4, len(lines) * size * 1.28 + 3


def candidate_boxes(center, wire, w, h):
    cx, cy = center
    # Try the original location first. Use the interior of a run before approaching a bend.
    yield cx - w / 2, cy - h / 2
    for (px, py), (qx, qy) in pairwise(wire):
        if abs(py - qy) < 0.02:
            lo, hi = sorted((px, qx))
            for x in (
                min(hi, max(lo, cx)),
                (lo + hi) / 2,
                lo + w / 2 + 3,
                hi - w / 2 - 3,
                lo + (hi - lo) * 0.25,
                lo + (hi - lo) * 0.75,
            ):
                for d in (2.6, 6, 12, 21, 32):
                    yield x - w / 2, py - d - h
                    yield x - w / 2, py + d
        else:
            lo, hi = sorted((py, qy))
            for y in (
                min(hi, max(lo, cy)),
                (lo + hi) / 2,
                lo + h / 2 + 4,
                hi - h / 2 - 4,
            ):
                for d in (3, 9, 18, 30):
                    yield px - d - w, y - h / 2
                    yield px + d, y - h / 2


def label_position(
    options, center, original_width, wire, obstacles, taken, segs, bounds
):
    cx, cy = center
    l, t, r, bot = bounds
    w = original_width
    fixed = obstacles
    best = None

    def attempt(px, py, lines, bw, bh, loose=False):
        nonlocal best
        b = (px, py, bw, bh)
        dist = math.hypot(px + bw / 2 - cx, py + bh / 2 - cy)
        overhang = max(0, l - px, t - py, px + bw - r, py + bh - bot)
        if overhang > (75 if loose else 10):
            return
        score = dist + 0.11 * abs(bw - w) + 0.9 * (len(lines) - 1) + overhang * 4
        if wire:
            mx, my = px + bw / 2, py + bh / 2
            distance = min(
                math.hypot(max(a - mx, 0, mx - a - d), max(b0 - my, 0, my - b0 - e))
                for a, b0, d, e in (segment(a, b) for a, b in pairwise(wire))
            )
            score += distance * 0.8
        if best and score >= best[0]:
            return
        if (
            any(intersects(b, z, 1.2) for z in fixed)
            or any(intersects(b, z, 1.6) for z in taken)
            or any(intersects(b, z, 1.9) for z in segs)
        ):
            return
        best = (score, b, lines)

    for lines, (bw, bh) in options.items():
        for px, py in candidate_boxes((cx, cy), wire, bw, bh):
            attempt(px, py, lines, bw, bh)
        for dx in (0, -5, 5, -12, 12, -24, 24):
            for dy in (0, -4, 4, -10, 10, -17, 17):
                attempt(cx + dx - bw / 2, cy + dy - bh / 2, lines, bw, bh)
    if not best:
        for lines, (bw, bh) in options.items():
            for radius in (18, 30, 48, 70, 98, 135, 180):
                for i in range(32):
                    angle = i * math.pi / 16
                    attempt(
                        cx + radius * math.cos(angle) - bw / 2,
                        cy + radius * math.sin(angle) - bh / 2,
                        lines,
                        bw,
                        bh,
                        True,
                    )
                if best:
                    break
    return best


def arrange(by, paths, number, size, measure):
    owners = wire_labels(by, paths)
    # Standalone condition labels, frame notes and keys can also mask nearby arrows.
    movable = {
        k: c
        for k, c in by.items()
        if c.get("parent") == "1"
        and c.get("value")
        and c.get("style", "").startswith("text;")
    }
    if number == 1:
        movable = {k: c for k, c in movable.items() if int(k[2:]) > 21}
    fixed = box_obstacles(by, movable, number)
    segs = [segment(a, b) for p in paths.values() for a, b in pairwise(p)]
    bounds = [box(c) for c in by.values() if c.get("vertex") and c.get("parent") == "1"]
    l = min(r[0] for r in bounds) - 8
    t = min(r[1] for r in bounds) - 8
    r = max(b[0] + b[2] for b in bounds) + 8
    bot = max(b[1] + b[3] for b in bounds) + 8
    taken = []
    for k, c in sorted(
        movable.items(),
        key=lambda item: (item[0] not in owners, -len(bare(item[1].get("value")))),
    ):
        x, y, w, h = box(c)
        cx = x + w / 2
        cy = y + h / 2
        text = bare(c.get("value"))
        owner = owners.get(k)
        wire = paths.get(owner, [])
        if number in (7, 8, 18):
            wire = []  # use the hand-set side of each transition
        widths = {
            round(max(18, w - 3)),
            int(max(30, w * 0.75)),
            int(max(48, w * 1.35)),
            80,
            110,
            145,
            185,
        }
        if w > 240:
            widths.add(int(w * 0.9))
        options = {}
        for width in sorted(widths):
            lines, bw, bh = fit_lines(text, width, size, measure)
            options.setdefault(tuple(lines), (bw, bh))
        best = label_position(
            options, (cx, cy), w, wire, fixed, taken, segs, (l, t, r, bot)
        )
        if not best:
            raise ValueError(f"No clear position for {number}/{k}: {text}")
        _, b, lines = best
        taken.append(b)
        place(c, *b)
        if "<i>" in c.get("value"):
            style(c, fontStyle=2)
        c.set("value", "<br>".join(html.escape(v, quote=False) for v in lines))
        style(
            c,
            align="center",
            verticalAlign="middle",
            spacing=0,
            spacingLeft=0,
            spacingRight=0,
            spacingTop=0,
            spacingBottom=0,
            whiteSpace="nowrap",
            fillColor="none",
            labelBackgroundColor="none",
        )
    return len(taken)


def expand_attribute_rows(by):
    # Four conceptual-model attributes wrap at the common body size.
    for key in ("c3", "c15", "c30", "c53"):
        row = by[key]
        parent = row.get("parent")
        x, y, w, h = box(row)
        place(row, x, y, w, h + 10)
        for c in by.values():
            if c.get("parent") == parent and box(c)[1] > y:
                xx, yy, ww, hh = box(c)
                place(c, xx, yy + 10, ww, hh)
        parent_cell = by[parent]
        px, py, pw, ph = box(parent_cell)
        for edge in by.values():
            if not edge.get("edge"):
                continue
            for tag in ("sourcePoint", "targetPoint"):
                point = edge.find(f'mxGeometry/mxPoint[@as="{tag}"]')
                if point is None:
                    continue
                xx, yy = at(point)
                if px - 0.1 <= xx <= px + pw + 0.1 and abs(yy - py - ph) < 0.2:
                    point.set("y", str(yy + 10))
        place(parent_cell, px, py, pw, ph + 10)


def sequence_layout(by, paths, size, measure, columns):
    """Lay messages in chronological rows with a free text column above each arrow."""
    geometry = {k: box(c) for k, c in by.items() if c.get("vertex")}
    lifelines = {k for k in geometry if "umlLifeline" in by[k].get("style", "")}
    frames = {k for k in geometry if "umlFrame" in by[k].get("style", "")}
    centers = sorted(geometry[k][0] + geometry[k][2] / 2 for k in lifelines)
    # Size each inter-participant column for its own messages. A long URL in
    # one exchange should not make every other column wider at print scale.
    ordered = sorted(lifelines, key=lambda k: geometry[k][0] + geometry[k][2] / 2)
    gaps = [
        max(
            size * em,
            (geometry[a][2] + geometry[b][2]) / 2 + 6,
        )
        for (a, b), em in zip(pairwise(ordered), columns, strict=True)
    ]

    def nearest(x):
        return min(range(len(centers)), key=lambda i: abs(centers[i] - x))

    for k, c in by.items():
        text = bare(c.get("value", ""))
        if not re.match(r"^\d+:", text):
            continue
        path = paths["c" + str(int(k[1:]) - 1)]
        a, b = sorted((nearest(path[0][0]), nearest(path[-1][0])))
        eligible = range(a, b) if a != b else [min(a, len(gaps) - 1)]
        i = max(eligible, key=lambda j: gaps[j])
        gaps[i] = max(
            gaps[i], max(measure(word) * size for word in text.split()) + size * 5.5
        )
    anchors = [centers[0]]
    for gap in gaps:
        anchors.append(anchors[-1] + gap)

    def xx(x):
        if x <= centers[0]:
            return anchors[0] + x - centers[0]
        if x >= centers[-1]:
            return anchors[-1] + x - centers[-1]
        i = bisect_right(centers, x) - 1
        return anchors[i] + (x - centers[i]) * gaps[i] / (centers[i + 1] - centers[i])

    for k, (x, y, w, h) in geometry.items():
        if k in lifelines:
            header = float(attrs(by[k])["size"])
            if "participant=umlActor" in by[k].get("style", ""):
                # draw.io draws the head with radii width/4 and header height/8.
                header = max(header, 3.6 * size)
                w2 = header / 2
                style(
                    by[k],
                    size=header,
                    verticalLabelPosition="top",
                    verticalAlign="bottom",
                    whiteSpace="nowrap",
                    spacingTop=0,
                    spacingBottom=3,
                )
            else:
                caption = bare(by[k].get("value"))
                w2 = max(w, max(measure(word) * size for word in caption.split()) + 12)
                lines, _, text_height = fit_lines(caption, w2 - 10, size, measure)
                by[k].set("value", "<br>".join(html.escape(line) for line in lines))
                style(by[k], size=max(header, text_height + 9), whiteSpace="nowrap")
            place(by[k], xx(x + w / 2) - w2 / 2, y, w2, h)
        else:
            place(by[k], xx(x), y, xx(x + w) - xx(x), h)
    paths = {k: [(xx(x), y) for x, y in p] for k, p in paths.items()}
    rails = anchors
    activations = [box(by[k]) for k in geometry if not by[k].get("value")]
    original_frames = {k: box(by[k]) for k in frames}
    for k in frames:
        width = max(26, size * 3)
        x, y, w, h = box(by[k])
        right = x + w
        for rail in rails:
            if x < rail < x + width + size:
                contains = any(
                    y < top and top + height < y + h and x <= left < rail
                    for left, top, _, height in original_frames.values()
                )
                x = rail - width - size - (size if contains else 0)
                break
        original_left = original_frames[k][0]
        if x != original_left:
            for edge, points in paths.items():
                if "endArrow=none;" in by[edge].get("style", ""):
                    paths[edge] = [
                        (
                            x
                            if abs(px - original_left) < 0.15 and y < py < y + h
                            else px,
                            py,
                        )
                        for px, py in points
                    ]
        place(by[k], x, y, right - x, h)
        style(by[k], width=width, height=max(17, size * 1.7))
    frame_boxes = [box(by[k]) for k in frames]
    tabs = [
        (x, y, float(attrs(by[k])["width"]))
        for k in frames
        for x, y, _, _ in [box(by[k])]
    ]
    before, after = {}, {}
    for path in paths.values():
        if path[-1][1] > path[0][1]:
            before[path[-1][1]] = 9
    start = max(geometry[k][1] + float(attrs(by[k])["size"]) for k in lifelines)
    levels = {y for path in paths.values() for x, y in path}
    for k in frames:
        _, y, _, h = box(by[k])
        levels.update([y, y + h])
        after[y] = float(attrs(by[k]).get("height", 20)) + 2
    labels = {}
    for k, c in by.items():
        if not c.get("value") or k in lifelines or k in frames:
            continue
        text = bare(c.get("value"))
        x, y, w, _ = box(c)
        guard = text.startswith("[")
        note = attrs(c).get("shape") == "note"
        if note:
            low, high = x, x + w
            prefer = x + w / 2
            guard = True
        elif guard:
            near = [
                f for f in frame_boxes if abs(f[1] - y) < 5 and f[0] <= x <= f[0] + f[2]
            ]
            if near:
                y = max(y, min(near, key=lambda f: abs(f[1] - y))[1] + 1.5)
            active = [
                f
                for f in frame_boxes
                if f[1] - 0.1 <= y <= f[1] + f[3] + 0.1 and f[0] <= x < f[0] + f[2]
            ]
            if not active:
                raise ValueError((k, text))
            fx, fy, fw, _ = min(active, key=lambda f: f[2])
            low, high = fx + 4, fx + fw - 4
            prefer = x + w / 2
        else:
            edge = "c" + str(int(k[1:]) - 1)
            p = paths[edge]
            y = p[0][1]
            low, high = sorted([p[0][0], p[-1][0]])
            if high - low < size * 3:
                low = p[0][0]
                high = next((r for r in rails if r > low + size * 3), low + size * 16)
            prefer = (low + high) / 2
        cuts = [(r - 1, r + 1) for r in rails]
        cuts.extend(
            (xx, xx + ww)
            for xx, yy, ww, hh in activations
            if yy - 1 <= y <= yy + hh + 1
        )
        for fx, fy, fw, fh in frame_boxes:
            if fy - 1 <= y <= fy + fh + 1:
                cuts.extend([(fx - 1, fx + 1), (fx + fw - 1, fx + fw + 1)])
        if guard:
            cuts.extend((tx, tx + tw) for tx, ty, tw in tabs if abs(ty - y) < 8)
        gap = max(2.8, size * 0.32)
        left = low + gap
        lanes = []
        for a, b in sorted(cuts) + [(high, high)]:
            right = min(high, a - gap)
            if right > left:
                lanes.append((left, right))
            left = max(left, b + gap)
        choices = []
        for a, b in lanes:
            inset = 8 if note else 0
            lines, bw, bh = fit_lines(text, b - a - 4 - inset, size, measure)
            bw += inset
            bh += inset
            if bw > b - a + 0.01:
                continue
            cx = max(a + bw / 2, min(prefer, b - bw / 2))
            choices.append(
                (
                    len(lines) * size * 1.7 + abs(cx - prefer) * 0.2,
                    cx - bw / 2,
                    bw,
                    bh,
                    lines,
                )
            )
        if not choices:
            raise ValueError(
                f"No lane for {k} {text} between {low} and {high}: {lanes}"
            )
        _, left, bw, bh, lines = min(choices)
        labels[k] = (left, y, bw, bh, lines, guard)
        levels.add(y)
        margin = after if guard else before
        margin[y] = max(margin.get(y, 0), bh + gap + 1)
    # Keep frame boundaries, condition rows, call arrows and return arrows in source order.
    old = sorted(levels)
    new = []
    prev = None
    for y in old:
        gap = 6 if prev is None else min(4, max(1.5, (y - prev) * 0.25))
        new.append(
            (start + 4 if prev is None else new[-1] + after.get(prev, 0))
            + gap
            + before.get(y, 0)
        )
        prev = y

    def yy(y):
        if y <= old[0]:
            return new[0] + y - old[0]
        if y >= old[-1]:
            return new[-1] + y - old[-1]
        i = bisect_right(old, y) - 1
        return new[i] + (y - old[i]) * (new[i + 1] - new[i]) / (old[i + 1] - old[i])

    for k, (x, y, w, h) in geometry.items():
        if k in labels:
            continue
        x, _, w, _ = box(by[k])
        top = y if k in lifelines else yy(y)
        place(by[k], x, top, w, yy(y + h) - top)
    for k, p in paths.items():
        set_path(by[k], by, [(x, yy(y)) for x, y in p])
    for k, (x, y, bw, bh, lines, guard) in labels.items():
        c = by[k]
        top = yy(y) + 2 if guard else yy(y) - bh - max(2.8, size * 0.32)
        place(c, x, top, bw, bh)
        c.set("value", "<br>".join(html.escape(line, quote=False) for line in lines))
        style(
            c,
            align="center",
            verticalAlign="middle",
            spacing=0,
            spacingLeft=0,
            spacingRight=0,
            spacingTop=0,
            spacingBottom=0,
            whiteSpace="nowrap",
            labelBackgroundColor="none",
        )
        if attrs(c).get("shape") != "note":
            style(c, fillColor="none")
    return len(labels)


def finish(source, dest, measure):
    doc = ET.parse(source)
    by = {c.get("id"): c for c in list(doc.find(".//root"))[2:]}
    number = int(source.stem.split("-")[0])
    size = BODY[source.stem]
    if number == 31:
        expand_attribute_rows(by)
    if number == 18:
        state_model(by)
    if number in (7, 8):
        context_routes(by, number)
    if number == 15:
        for key in ("c10", "c26"):
            x, y, w, h = box(by[key])
            place(by[key], x - 4, y - 2, w + 8, h + 4)
    if number == 36:
        x, y, w, h = box(by["users"])
        place(by["users"], x - 38, y, w + 6, h + 16)
        x, y, w, h = box(by["x_1"])
        place(by["x_1"], x - 6, y, w + 22, h)
        for key in ("giga", "oai", "mon"):
            x, y, w, h = box(by[key])
            place(by[key], x + 46, y, w, h)
        for key, x, y in (("x_5", 43, 53), ("x_13", 616, 30)):
            _, _, w, h = box(by[key])
            place(by[key], x, y, w, h)
    if number == 37:
        x, y, w, h = box(by["llm_gateway"])
        place(by["llm_gateway"], x, y - 2, w, h + 7)
        for key in ("x_1", "bnd"):
            x, y, w, h = box(by[key])
            place(by[key], x - 5, y - 1, w + 10, h + 9)
        for key in ("pg", "llm", "dock"):
            x, y, w, h = box(by[key])
            place(by[key], x, y + 36, w, h)
        for key, x in (("x_9", 102), ("x_11", 284), ("x_13", 466)):
            _, _, w, h = box(by[key])
            place(by[key], x, 398, w, h)
    shifts = {
        15: {"c26": 14},
        38: {
            "sp": 12,
            "gl": 25,
            "as": 38,
            "sv": 51,
            "rj": 51,
            "dd": 55,
            "dv": 68,
            "s1": 68,
            "x_3": 68,
            "a0": -4,
            "x_9": 51,
            "x_12": 68,
            "x_14": 51,
        },
        40: {"c24": 8, "c25": 16},
    }
    for key, dx in shifts.get(number, {}).items():
        x, y, w, h = box(by[key])
        place(by[key], x + dx, y, w, h)
    if number == 38:
        style(by["gl"], spacingLeft=3, spacingRight=3)
        x, y, w, h = box(by["x_1"])
        place(by["x_1"], x, y - 10, w, h + 10)
        for key, shift in (("loc", 13), ("tpl", 26)):
            x, y, w, h = box(by[key])
            place(by[key], x + shift, y, w, h)
        for key, x in (("x_34", 392), ("x_36", 568)):
            place(by[key], x, 351, 44, 32)
        place(by["x_37"], 236, 425, 499, 25)
        place(by["x_18"], 495, 99, 156, 55)
    paths = {}
    for k, c in by.items():
        if c.get("edge"):
            p = orthogonal(c, by)
            set_path(c, by, p)
            paths[k] = p
        if c.get("value"):
            style(c, fontSize=size, labelBackgroundColor="none")
            c.set("value", re.sub(r"font-size\s*:\s*[\d.]+px;?", "", c.get("value")))
    for c in by.values():
        if attrs(c).get("shape") == "umlActor":
            x, y, w, h = box(c)
            place(c, x + w / 2 - h / 4, y, h / 2, h)
            if number == 36:
                bx, by0, bw, _ = box(by["users"])
                place(c, bx + bw / 2 - 7, by0 - 32, 14, 28)
    count = (
        sequence_layout(by, paths, size, measure, COLUMNS[source.stem])
        if number in (10, 16, 17, 26)
        else arrange(by, paths, number, size, measure)
    )
    for k, p in paths.items():
        assert all(
            min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.025 for a, b in pairwise(p)
        ), (k, p)
    graph_root = doc.find(".//root")
    for cell_id in REPORT_NOTES.get(source.stem, ()):
        graph_root.remove(by[cell_id])
    ET.indent(doc)
    doc.write(dest / source.name, encoding="utf-8", xml_declaration=True)
    print(source.stem, len(paths), count, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    measure = lengths(pymupdf.Font(fontfile=str(args.font)))
    for source in sorted(args.input.glob("*.drawio")):
        finish(source, args.output, measure)
