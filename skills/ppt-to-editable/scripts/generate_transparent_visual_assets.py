#!/usr/bin/env python3
"""Build compact, transparent icon artwork for a fast reconstruction spec.

The source planner identifies a semantic icon and its placement. This script
draws a fresh high-resolution transparent PNG instead of embedding a low-DPI
rectangle cropped from the source slide. It intentionally covers iconography,
not photographs or source-specific hero art; those remain bounded source crops.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter


def hex_rgb(value: Any, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    token = str(value or "").strip().lstrip("#")
    if len(token) != 6:
        return fallback
    try:
        return tuple(int(token[index:index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return fallback


def mix(first: tuple[int, int, int], second: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    amount = max(0.0, min(1.0, amount))
    return tuple(round(a * (1.0 - amount) + b * amount) for a, b in zip(first, second))


def alpha_outline(mask: Image.Image, color: tuple[int, int, int], alpha: int) -> Image.Image:
    expanded = mask.filter(ImageFilter.MaxFilter(11))
    outline = Image.new("RGBA", mask.size, (*color, 0))
    outline.putalpha(expanded.point(lambda value: alpha if value else 0))
    return outline


def polygon_points(cx: float, cy: float, radius: float, count: int, start: float = -90.0) -> list[tuple[int, int]]:
    return [
        (
            round(cx + math.cos(math.radians(start + 360.0 * index / count)) * radius),
            round(cy + math.sin(math.radians(start + 360.0 * index / count)) * radius),
        )
        for index in range(count)
    ]


def draw_container(size: tuple[int, int], accent: tuple[int, int, int], container: str) -> tuple[Image.Image, ImageDraw.ImageDraw, float, float, float]:
    width, height = size
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    cx, cy = width / 2, height / 2
    radius = min(width, height) * 0.42
    if container == "none":
        return image, ImageDraw.Draw(image), cx, cy, radius

    outline_only = container in {"circle_outline", "hexagon_outline"}
    base_container = container.removesuffix("_outline")
    if outline_only:
        edge = ImageDraw.Draw(image)
        width_px = max(2, round(radius * 0.055))
        if base_container == "hexagon":
            points = polygon_points(cx, cy, radius, 6)
            edge.line(points + [points[0]], fill=(*accent, 255), width=width_px, joint="curve")
        else:
            edge.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(*accent, 255), width=width_px)
        return image, ImageDraw.Draw(image), cx, cy, radius

    mask = Image.new("L", size, 0)
    mask_draw = ImageDraw.Draw(mask)
    if base_container == "hexagon":
        mask_draw.polygon(polygon_points(cx, cy, radius, 6), fill=255)
    else:
        mask_draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=255)

    image.alpha_composite(alpha_outline(mask, accent, 42).filter(ImageFilter.GaussianBlur(max(2, round(radius * 0.06)))))
    top = mix(accent, (255, 255, 255), 0.28)
    bottom = mix(accent, (0, 0, 0), 0.18)
    pixels = Image.new("RGBA", size, (0, 0, 0, 0))
    data = pixels.load()
    for y in range(height):
        shade = y / max(height - 1, 1)
        colour = mix(top, bottom, shade)
        for x in range(width):
            data[x, y] = (*colour, 255)
    pixels.putalpha(mask)
    image.alpha_composite(pixels)

    edge = Image.new("RGBA", size, (0, 0, 0, 0))
    edge_draw = ImageDraw.Draw(edge)
    if base_container == "hexagon":
        edge_draw.line(polygon_points(cx, cy, radius, 6) + [polygon_points(cx, cy, radius, 6)[0]], fill=(255, 255, 255, 220), width=max(2, round(radius * 0.045)), joint="curve")
    else:
        edge_draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(255, 255, 255, 220), width=max(2, round(radius * 0.045)))
    image.alpha_composite(edge)
    return image, ImageDraw.Draw(image), cx, cy, radius


def stroke(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float, fill: tuple[int, int, int, int]) -> None:
    draw.line([(round(x), round(y)) for x, y in points], fill=fill, width=max(2, round(width)), joint="curve")


def draw_clipboard(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    width = radius * 0.86
    height = radius * 1.18
    left, top = cx - width / 2, cy - height / 2 + radius * 0.1
    draw.rounded_rectangle((left, top, left + width, top + height), radius=radius * 0.11, outline=fg, width=max(2, round(radius * 0.1)))
    draw.rounded_rectangle((cx - radius * 0.22, top - radius * 0.11, cx + radius * 0.22, top + radius * 0.14), radius=radius * 0.05, outline=fg, width=max(2, round(radius * 0.08)))
    for offset in (0.28, 0.53, 0.78):
        stroke(draw, [(left + radius * 0.2, top + height * offset), (left + width - radius * 0.18, top + height * offset)], radius * 0.07, fg)


def draw_lightbulb(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    draw.ellipse((cx - radius * 0.38, cy - radius * 0.56, cx + radius * 0.38, cy + radius * 0.2), outline=fg, width=max(2, round(radius * 0.1)))
    stroke(draw, [(cx - radius * 0.18, cy + radius * 0.18), (cx - radius * 0.12, cy + radius * 0.48), (cx + radius * 0.12, cy + radius * 0.48), (cx + radius * 0.18, cy + radius * 0.18)], radius * 0.1, fg)
    for angle in (-140, -90, -40):
        sx = cx + math.cos(math.radians(angle)) * radius * 0.61
        sy = cy + math.sin(math.radians(angle)) * radius * 0.61
        ex = cx + math.cos(math.radians(angle)) * radius * 0.82
        ey = cy + math.sin(math.radians(angle)) * radius * 0.82
        stroke(draw, [(sx, sy), (ex, ey)], radius * 0.07, fg)


def draw_house_heart(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    stroke(draw, [(cx - radius * 0.58, cy - radius * 0.03), (cx, cy - radius * 0.58), (cx + radius * 0.58, cy - radius * 0.03)], radius * 0.1, fg)
    draw.rectangle((cx - radius * 0.42, cy - radius * 0.03, cx + radius * 0.42, cy + radius * 0.55), outline=fg, width=max(2, round(radius * 0.1)))
    draw.ellipse((cx - radius * 0.22, cy + radius * 0.05, cx, cy + radius * 0.28), fill=fg)
    draw.ellipse((cx, cy + radius * 0.05, cx + radius * 0.22, cy + radius * 0.28), fill=fg)
    draw.polygon([(round(cx - radius * 0.23), round(cy + radius * 0.16)), (round(cx + radius * 0.23), round(cy + radius * 0.16)), (round(cx), round(cy + radius * 0.45))], fill=fg)


def draw_tree(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    stroke(draw, [(cx, cy - radius * 0.43), (cx, cy + radius * 0.53)], radius * 0.11, fg)
    for dx, dy, rr in ((-0.27, -0.12, 0.29), (0.0, -0.31, 0.32), (0.28, -0.1, 0.28), (0.0, 0.03, 0.35)):
        draw.ellipse((cx + radius * (dx - rr), cy + radius * (dy - rr), cx + radius * (dx + rr), cy + radius * (dy + rr)), outline=fg, width=max(2, round(radius * 0.085)))
    stroke(draw, [(cx, cy + radius * 0.13), (cx - radius * 0.26, cy + radius * 0.32)], radius * 0.07, fg)
    stroke(draw, [(cx, cy + radius * 0.18), (cx + radius * 0.26, cy + radius * 0.32)], radius * 0.07, fg)


def draw_shield(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    points = [(cx, cy - radius * 0.6), (cx + radius * 0.5, cy - radius * 0.37), (cx + radius * 0.42, cy + radius * 0.26), (cx, cy + radius * 0.6), (cx - radius * 0.42, cy + radius * 0.26), (cx - radius * 0.5, cy - radius * 0.37)]
    draw.line([(round(x), round(y)) for x, y in points + [points[0]]], fill=fg, width=max(2, round(radius * 0.1)), joint="curve")
    stroke(draw, [(cx - radius * 0.22, cy), (cx - radius * 0.04, cy + radius * 0.2), (cx + radius * 0.27, cy - radius * 0.2)], radius * 0.11, fg)


def draw_columns(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    stroke(draw, [(cx - radius * 0.62, cy - radius * 0.47), (cx + radius * 0.62, cy - radius * 0.47)], radius * 0.11, fg)
    for dx in (-0.35, 0, 0.35):
        stroke(draw, [(cx + radius * dx, cy - radius * 0.33), (cx + radius * dx, cy + radius * 0.36)], radius * 0.12, fg)
    stroke(draw, [(cx - radius * 0.58, cy + radius * 0.48), (cx + radius * 0.58, cy + radius * 0.48)], radius * 0.11, fg)


def draw_cloud_network(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    for dx, dy, rr in ((-0.28, 0.02, 0.25), (0.0, -0.17, 0.31), (0.29, 0.04, 0.24)):
        draw.ellipse((cx + radius * (dx - rr), cy + radius * (dy - rr), cx + radius * (dx + rr), cy + radius * (dy + rr)), outline=fg, width=max(2, round(radius * 0.09)))
    stroke(draw, [(cx - radius * 0.55, cy + radius * 0.25), (cx + radius * 0.55, cy + radius * 0.25)], radius * 0.09, fg)
    for dx, dy in ((-0.34, 0.56), (0, 0.7), (0.34, 0.56)):
        draw.ellipse((cx + radius * (dx - 0.08), cy + radius * (dy - 0.08), cx + radius * (dx + 0.08), cy + radius * (dy + 0.08)), fill=fg)
        stroke(draw, [(cx + radius * dx, cy + radius * 0.26), (cx + radius * dx, cy + radius * dy)], radius * 0.055, fg)


def draw_target(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    for ratio in (0.55, 0.33, 0.1):
        draw.ellipse((cx - radius * ratio, cy - radius * ratio, cx + radius * ratio, cy + radius * ratio), outline=fg, width=max(2, round(radius * 0.09)))
    stroke(draw, [(cx + radius * 0.1, cy - radius * 0.1), (cx + radius * 0.6, cy - radius * 0.58)], radius * 0.1, fg)
    draw.polygon([(round(cx + radius * 0.61), round(cy - radius * 0.68)), (round(cx + radius * 0.73), round(cy - radius * 0.39)), (round(cx + radius * 0.42), round(cy - radius * 0.51))], fill=fg)


def draw_trend(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    base = cy + radius * 0.46
    for index, height in enumerate((0.32, 0.55, 0.82)):
        left = cx - radius * 0.58 + index * radius * 0.43
        draw.rounded_rectangle((left, base - radius * height, left + radius * 0.25, base), radius=radius * 0.04, fill=fg)
    stroke(draw, [(cx - radius * 0.62, cy + radius * 0.13), (cx - radius * 0.13, cy - radius * 0.1), (cx + radius * 0.16, cy + radius * 0.04), (cx + radius * 0.64, cy - radius * 0.48)], radius * 0.08, fg)
    draw.polygon([(round(cx + radius * 0.65), round(cy - radius * 0.62)), (round(cx + radius * 0.75), round(cy - radius * 0.31)), (round(cx + radius * 0.45), round(cy - radius * 0.38))], fill=fg)


def draw_wrench(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    stroke(draw, [(cx - radius * 0.47, cy + radius * 0.47), (cx + radius * 0.31, cy - radius * 0.31)], radius * 0.18, fg)
    draw.ellipse((cx + radius * 0.1, cy - radius * 0.66, cx + radius * 0.66, cy - radius * 0.1), outline=fg, width=max(2, round(radius * 0.14)))
    draw.polygon([(round(cx + radius * 0.27), round(cy - radius * 0.55)), (round(cx + radius * 0.67), round(cy - radius * 0.65)), (round(cx + radius * 0.57), round(cy - radius * 0.25))], fill=(0, 0, 0, 0))
    draw.ellipse((cx - radius * 0.67, cy + radius * 0.27, cx - radius * 0.27, cy + radius * 0.67), outline=fg, width=max(2, round(radius * 0.12)))


def draw_city(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    baseline = cy + radius * 0.52
    buildings = [(-0.58, 0.48, 0.23), (-0.25, 0.68, 0.2), (0.04, 0.92, 0.22), (0.34, 0.58, 0.2)]
    for dx, height, width in buildings:
        left = cx + radius * dx
        top = baseline - radius * height
        draw.rectangle((left, top, left + radius * width, baseline), outline=fg, width=max(2, round(radius * 0.07)))
        for row in (0.23, 0.48, 0.73):
            stroke(draw, [(left + radius * width * 0.25, top + radius * height * row), (left + radius * width * 0.75, top + radius * height * row)], radius * 0.035, fg)
    stroke(draw, [(cx + radius * 0.15, baseline - radius * 0.92), (cx + radius * 0.15, baseline - radius * 1.1)], radius * 0.06, fg)


def draw_metro(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    """A long, streamlined train profile rather than a generic front-facing rail car."""
    left, right = cx - radius * 0.96, cx + radius * 0.96
    top, bottom = cy - radius * 0.34, cy + radius * 0.31
    body = [
        (left, bottom), (left + radius * 0.12, top + radius * 0.13),
        (right - radius * 0.28, top), (right, cy - radius * 0.02),
        (right - radius * 0.17, bottom),
    ]
    stroke(draw, body + [body[0]], radius * 0.09, fg)
    window_left, window_right = left + radius * 0.25, right - radius * 0.31
    draw.rounded_rectangle(
        (window_left, top + radius * 0.12, window_right, cy - radius * 0.01),
        radius=radius * 0.06,
        outline=fg,
        width=max(2, round(radius * 0.065)),
    )
    for ratio in (0.34, 0.62):
        divider = window_left + (window_right - window_left) * ratio
        stroke(draw, [(divider, top + radius * 0.14), (divider, cy - radius * 0.03)], radius * 0.05, fg)
    draw.arc((right - radius * 0.43, top + radius * 0.06, right - radius * 0.08, cy + radius * 0.22), start=255, end=80, fill=fg, width=max(2, round(radius * 0.06)))
    stroke(draw, [(left + radius * 0.05, bottom + radius * 0.14), (right - radius * 0.16, bottom + radius * 0.14)], radius * 0.06, fg)


def draw_people(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    """Two outlined people mirror the paired wellbeing symbol used in civic slides."""
    for dx, scale in ((-0.25, 1.0), (0.3, 0.8)):
        head = radius * 0.15 * scale
        center_x = cx + radius * dx
        head_y = cy - radius * (0.37 if scale == 1.0 else 0.28)
        draw.ellipse(
            (center_x - head, head_y - head, center_x + head, head_y + head),
            outline=fg,
            width=max(2, round(radius * 0.075)),
        )
        shoulder = radius * 0.3 * scale
        body_top = head_y + head + radius * 0.08
        draw.arc(
            (center_x - shoulder, body_top - radius * 0.05, center_x + shoulder, cy + radius * 0.48),
            start=194,
            end=346,
            fill=fg,
            width=max(2, round(radius * 0.085)),
        )


def draw_antenna(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    stroke(draw, [(cx, cy - radius * 0.57), (cx - radius * 0.39, cy + radius * 0.55)], radius * 0.09, fg)
    stroke(draw, [(cx, cy - radius * 0.57), (cx + radius * 0.39, cy + radius * 0.55)], radius * 0.09, fg)
    stroke(draw, [(cx - radius * 0.5, cy + radius * 0.55), (cx + radius * 0.5, cy + radius * 0.55)], radius * 0.09, fg)
    draw.ellipse((cx - radius * 0.08, cy - radius * 0.65, cx + radius * 0.08, cy - radius * 0.49), fill=fg)
    for ratio in (0.39, 0.62):
        draw.arc((cx - radius * ratio, cy - radius * ratio * 1.05, cx + radius * ratio, cy + radius * ratio * 0.62), start=220, end=320, fill=fg, width=max(2, round(radius * 0.07)))


def draw_network(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    points = [(cx, cy - radius * 0.56), (cx - radius * 0.55, cy + radius * 0.2), (cx + radius * 0.55, cy + radius * 0.2), (cx, cy + radius * 0.56)]
    for start, end in ((0, 1), (0, 2), (1, 2), (1, 3), (2, 3)):
        stroke(draw, [points[start], points[end]], radius * 0.06, fg)
    for x, y in points:
        draw.ellipse((x - radius * 0.11, y - radius * 0.11, x + radius * 0.11, y + radius * 0.11), fill=fg)


def draw_ring(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, fg: tuple[int, int, int, int]) -> None:
    draw.ellipse((cx - radius * 0.57, cy - radius * 0.57, cx + radius * 0.57, cy + radius * 0.57), outline=fg, width=max(3, round(radius * 0.18)))
    draw.arc((cx - radius * 0.76, cy - radius * 0.76, cx + radius * 0.76, cy + radius * 0.76), start=215, end=340, fill=fg, width=max(2, round(radius * 0.07)))


DRAWERS = {
    "clipboard": draw_clipboard,
    "lightbulb": draw_lightbulb,
    "home_heart": draw_house_heart,
    "tree": draw_tree,
    "shield": draw_shield,
    "columns": draw_columns,
    "cloud_network": draw_cloud_network,
    "target": draw_target,
    "trend": draw_trend,
    "wrench": draw_wrench,
    "city": draw_city,
    "metro": draw_metro,
    "people": draw_people,
    "antenna": draw_antenna,
    "network": draw_network,
    "ring": draw_ring,
}


def normalized_semantic(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "document": "clipboard", "brief": "clipboard", "innovation": "lightbulb", "idea": "lightbulb",
        "home": "home_heart", "housing": "home_heart", "garden": "tree", "ecology": "tree",
        "safety": "shield", "resilience": "shield", "culture": "columns", "civilization": "columns",
        "smart": "cloud_network", "cloud": "cloud_network", "goal": "target", "chart": "trend",
        "growth": "trend", "route": "metro", "transport": "metro", "wellbeing": "people",
        "citizens": "people", "skyline": "city", "building": "city", "5g": "antenna",
        "telecom": "antenna", "graph": "network", "diagram": "network", "donut": "ring",
    }
    if raw in aliases:
        return aliases[raw]
    if raw in DRAWERS:
        return raw
    keyword_map = (
        ("clipboard", "clipboard"), ("requirement", "clipboard"), ("document", "clipboard"),
        ("innovation", "lightbulb"), ("lightbulb", "lightbulb"), ("gear", "lightbulb"),
        ("livable", "home_heart"), ("home", "home_heart"), ("heart", "home_heart"),
        ("beautiful", "tree"), ("ecolog", "tree"), ("tree", "tree"),
        ("resilien", "shield"), ("shield", "shield"), ("check", "shield"),
        ("civilized", "columns"), ("culture", "columns"), ("heritage", "columns"), ("column", "columns"),
        ("smart", "cloud_network"), ("cloud", "cloud_network"), ("digital", "cloud_network"),
        ("target", "target"), ("goal", "target"), ("growth", "trend"), ("develop", "trend"),
        ("trend", "trend"), ("renewal", "wrench"), ("tool", "wrench"), ("wrench", "wrench"),
        ("metro", "metro"), ("transport", "metro"), ("people", "people"), ("citizen", "people"),
        ("city", "city"), ("skyline", "city"), ("5g", "antenna"), ("antenna", "antenna"),
        ("network", "network"), ("ring", "ring"),
    )
    for keyword, semantic in keyword_map:
        if keyword in raw:
            return semantic
    return "network"


def make_icon(asset: dict[str, Any], path: Path) -> dict[str, Any]:
    try:
        width_in = max(0.12, float(asset.get("w", 0.8)))
        height_in = max(0.12, float(asset.get("h", 0.8)))
    except (TypeError, ValueError):
        width_in = height_in = 0.8
    scale = 360
    size = (max(96, min(1400, round(width_in * scale))), max(96, min(1400, round(height_in * scale))))
    accent = hex_rgb(asset.get("accent"), (31, 102, 202))
    foreground = (*hex_rgb(asset.get("foreground"), (255, 255, 255)), 255)
    container = str(asset.get("container") or "hexagon").lower()
    if container not in {"circle", "hexagon", "circle_outline", "hexagon_outline", "none"}:
        container = "hexagon"
    image, draw, cx, cy, radius = draw_container(size, accent, container)
    drawer = DRAWERS[normalized_semantic(asset.get("semantic"))]
    # A transparent pictogram placed inside an already-native frame must use the
    # frame colour. White artwork is appropriate only when it sits on a filled badge.
    outlined_or_transparent = container in {"none", "circle_outline", "hexagon_outline"}
    symbol_color = (*accent, 255) if outlined_or_transparent else foreground
    drawer(draw, cx, cy, radius * (1.02 if outlined_or_transparent else 0.9), symbol_color)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=True)
    alpha = image.getchannel("A")
    corners = [alpha.getpixel((0, 0)), alpha.getpixel((image.width - 1, 0)), alpha.getpixel((0, image.height - 1)), alpha.getpixel((image.width - 1, image.height - 1))]
    return {
        "id": str(asset.get("id") or path.stem),
        "path": str(path.resolve()),
        "semantic": normalized_semantic(asset.get("semantic")),
        "size_px": [image.width, image.height],
        "transparent_corners": all(value == 0 for value in corners),
    }


def run(spec_path: Path, out_dir: Path, report_path: Path) -> dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    assets = spec.get("assets") or []
    generated = []
    for asset in assets:
        if not isinstance(asset, dict) or str(asset.get("asset_mode") or "source_crop").lower() != "generated_icon":
            continue
        generated.append(make_icon(asset, out_dir / f"{asset['id']}.png"))
    report = {"status": "generated", "asset_count": len(generated), "assets": generated}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = run(args.spec.resolve(), args.out_dir.resolve(), args.report.resolve())
    print(json.dumps({"asset_count": report["asset_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
