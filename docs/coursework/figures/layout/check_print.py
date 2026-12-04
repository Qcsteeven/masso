"""Check actual draw.io SVG lettering against rendered edges, including arrowheads."""

import argparse
import base64
import math
import re
from copy import deepcopy
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pymupdf

SVG = "{http://www.w3.org/2000/svg}"
LINK = "{http://www.w3.org/1999/xlink}href"
ZOOM = 4


def ink_samples(image, parents):
    pixels = pymupdf.Pixmap(base64.b64decode(image.get(LINK).split(",", 1)[1]))
    rgba = np.frombuffer(pixels.samples, dtype=np.uint8).reshape(
        pixels.height, pixels.width, pixels.n
    )
    # MuPDF stores premultiplied colour. Ignore transparent pixels and antialiasing fringes.
    dark = (
        rgba[:, :, 3].astype(int) - rgba[:, :, :3].max(axis=2)
        if pixels.alpha
        else 255 - rgba[:, :, :3].max(axis=2)
    )
    rows, cols = np.where(dark > 110)
    x = (
        float(image.get("x", "0"))
        + (cols + 0.5) * float(image.get("width")) / pixels.width
    )
    y = (
        float(image.get("y", "0"))
        + (rows + 0.5) * float(image.get("height")) / pixels.height
    )
    node = image
    while node is not None:
        transform = node.get("transform", "")
        if transform:
            for name, args in reversed(
                re.findall(r"(translate|rotate)\(([^)]+)\)", transform)
            ):
                nums = [float(a) for a in re.split("[, ]+", args.strip())]
                if name == "translate":
                    x += nums[0]
                    y += nums[1] if len(nums) > 1 else 0
                else:
                    angle = math.radians(nums[0])
                    cx, cy = nums[1:] if len(nums) > 1 else (0, 0)
                    x, y = (
                        cx + (x - cx) * math.cos(angle) - (y - cy) * math.sin(angle),
                        cy + (x - cx) * math.sin(angle) + (y - cy) * math.cos(angle),
                    )
        node = parents.get(node)
    return (x * ZOOM).astype(int), (y * ZOOM).astype(int)


def check(source, export):
    native = ET.parse(source)
    ids = {c.get("id") for c in native.iter("mxCell") if c.get("edge")}
    svg = ET.parse(export).getroot()
    groups = {
        g.get("data-cell-id"): g for g in svg.iter(SVG + "g") if g.get("data-cell-id")
    }
    parents = {child: parent for parent in svg.iter() for child in parent}
    wires = ET.Element(
        svg.tag,
        {k: v for k, v in svg.attrib.items() if k in ("width", "height", "viewBox")},
    )
    for key in sorted(ids):
        g = groups[key]
        path = g.find(".//" + SVG + "path" + '[@fill="none"]')
        if path is None:
            raise ValueError(f"{source.stem}/{key}: missing rendered shaft")
        points = [
            tuple(map(float, m))
            for m in re.findall(r"[ML]\s*([-\d.]+)[ ,]+([-\d.]+)", path.get("d"))
        ]
        if len(points) < 2 or any(
            min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.12 for a, b in pairwise(points)
        ):
            raise ValueError(f"{source.stem}/{key}: diagonal segment")
        if sum(math.dist(a, b) for a, b in pairwise(points)) < 5:
            raise ValueError(
                f"{source.stem}/{key}: too little shaft is visible beside the arrowhead"
            )
        wires.append(deepcopy(g))
    with pymupdf.open(stream=ET.tostring(wires), filetype="svg") as drawing:
        pix = drawing[0].get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), alpha=True)
    wire_ink = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width, pix.n
    )[:, :, -1]
    errors = []
    count = 0
    for cell in native.iter("mxCell"):
        if not cell.get("value"):
            continue
        key = cell.get("id")
        group = groups[key]
        image = group.find(".//" + SVG + "switch/" + SVG + "image")
        if image is None:
            raise ValueError(
                f"{source.stem}/{key}: export has no rendered text fallback"
            )
        x, y = ink_samples(image, parents)
        inside = (x >= 0) & (y >= 0) & (x < pix.width) & (y < pix.height)
        overlap = np.count_nonzero(wire_ink[y[inside], x[inside]] > 110)
        if overlap:
            errors.append((key, int(overlap)))
        count += 1
    return len(ids), count, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editable", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    failures = []
    edges = labels = 0
    for source in sorted(args.editable.glob("*.drawio")):
        n, m, overlap = check(source, args.svg / (source.stem + ".svg"))
        edges += n
        labels += m
        if overlap:
            failures.append((source.stem, overlap))
    print(f"{edges} connectors, {labels} text objects")
    if failures:
        raise SystemExit(f"Ink intersects a connector: {failures}")
