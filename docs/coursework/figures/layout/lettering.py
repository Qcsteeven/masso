"""Finish editable print sheets with orthogonal routes and clear lettering."""

import argparse
import html
import math
import re
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from statistics import median
from xml.etree import ElementTree as ET

import pymupdf
from compact import box, place, style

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
            continue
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


def candidate_boxes(center, wire, w, h, sequence):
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
                    if not sequence:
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
    options, center, original_width, wire, seq, obstacles, taken, segs, bounds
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
        for px, py in candidate_boxes((cx, cy), wire, bw, bh, seq):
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
    seq = number in (10, 16, 17, 26)
    # Sequence guard rails and activation bars may continue behind lettering, but message arrows must stay clear.
    if seq:
        fixed = [b for b in fixed if b[2] > 12 or b[3] < 25]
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
        if seq and text.startswith("["):
            wire = []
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
            options, (cx, cy), w, wire, seq, fixed, taken, segs, (l, t, r, bot)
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
        place(by["users"], x, y, w + 6, h + 16)
    if number == 37:
        x, y, w, h = box(by["llm_gateway"])
        place(by["llm_gateway"], x, y - 2, w, h + 7)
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
    count = arrange(by, paths, number, size, measure)
    for k, p in paths.items():
        assert all(
            min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.025 for a, b in pairwise(p)
        ), (k, p)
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
