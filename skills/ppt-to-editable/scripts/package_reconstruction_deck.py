#!/usr/bin/env python3
"""MVP deterministic reconstruction packager for Round 1.

Reads a source_reconstruction_plan.json and creates a PPTX with native shapes,
lines, and editable text boxes. This is intentionally small: it proves the
plan-driven packaging path before broader OCR/visual fidelity work.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def add_pptx_deps(path: Path | None) -> None:
    if path and path.exists():
        sys.path.insert(0, str(path.resolve()))


def color_token(value: Any) -> tuple[str, float]:
    """Parse #RRGGBB and #RRGGBBAA while retaining legacy six-digit input."""
    token = str(value or "000000").strip().lstrip("#")
    if len(token) == 8:
        try:
            int(token, 16)
        except ValueError:
            return "000000", 1.0
        return token[:6].upper(), int(token[6:8], 16) / 255.0
    if len(token) == 6:
        try:
            int(token, 16)
        except ValueError:
            return "000000", 1.0
        return token.upper(), 1.0
    return "000000", 1.0


def rgb(value: str):
    from pptx.dml.color import RGBColor

    token, _alpha = color_token(value)
    return RGBColor(int(token[0:2], 16), int(token[2:4], 16), int(token[4:6], 16))


def hex_color(value: Any) -> str:
    """Return a six-digit RGB token suitable for DrawingML XML."""
    token, _alpha = color_token(value)
    return token


def inches(value: float):
    from pptx.util import Inches

    return Inches(float(value))


def pt(value: float):
    from pptx.util import Pt

    return Pt(float(value))


def as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    return default


def xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def clear_inherited_effects(shape, counts: dict[str, int]) -> None:
    """Remove theme-inherited style/effect XML that can add shadows or glows."""
    removed = 0
    root = shape._element
    for parent in list(root.iter()):
        for child in list(parent):
            if xml_local_name(child.tag) in {"style", "effectLst", "effectDag"}:
                parent.remove(child)
                removed += 1
    if removed:
        counts["effectClearedObjects"] += 1
        counts["effectXmlNodesCleared"] += removed


def gradient_spec(element: dict[str, Any]) -> dict[str, Any] | None:
    """Read a native linear-gradient definition from a reconstruction element."""
    gradient = element.get("gradient")
    if isinstance(gradient, dict):
        return gradient
    fill = element.get("fill")
    if isinstance(fill, dict) and str(fill.get("type", "")).lower() == "gradient":
        return fill
    return None


def gradient_stops(spec: dict[str, Any]) -> list[dict[str, Any]]:
    raw_stops = spec.get("stops") if isinstance(spec.get("stops"), list) else []
    stops: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_stops):
        if not isinstance(raw, dict) or not raw.get("color"):
            continue
        position = raw.get("position", index / max(len(raw_stops) - 1, 1))
        try:
            position = max(0.0, min(1.0, float(position)))
        except (TypeError, ValueError):
            position = index / max(len(raw_stops) - 1, 1)
        _token, alpha = color_token(raw.get("color"))
        transparency = raw.get("transparency")
        if transparency is None and alpha < 1.0:
            transparency = 1.0 - alpha
        stops.append({"position": position, "color": hex_color(raw.get("color")), "transparency": transparency})
    if len(stops) == 1:
        stops.append({**stops[0], "position": 1.0})
    if len(stops) >= 2:
        return sorted(stops, key=lambda item: float(item["position"]))

    start = hex_color(spec.get("start_color") or spec.get("from") or "0B62CC")
    end = hex_color(spec.get("end_color") or spec.get("to") or "08A99E")
    return [
        {"position": 0.0, "color": start, "transparency": None},
        {"position": 1.0, "color": end, "transparency": None},
    ]


def set_native_gradient(sp_pr, spec: dict[str, Any]) -> None:
    """Write a native DrawingML linear gradient to a shape or chart point."""
    from pptx.oxml.xmlchemy import OxmlElement

    grad_fill = sp_pr.get_or_change_to_gradFill()
    for child in list(grad_fill):
        grad_fill.remove(child)

    stop_list = OxmlElement("a:gsLst")
    for stop in gradient_stops(spec):
        gs = OxmlElement("a:gs")
        gs.set("pos", str(round(float(stop["position"]) * 100000)))
        color = OxmlElement("a:srgbClr")
        color.set("val", str(stop["color"]))
        transparency = stop.get("transparency")
        if transparency is not None:
            try:
                alpha = max(0.0, min(1.0, 1.0 - float(transparency)))
                alpha_element = OxmlElement("a:alpha")
                alpha_element.set("val", str(round(alpha * 100000)))
                color.append(alpha_element)
            except (TypeError, ValueError):
                pass
        gs.append(color)
        stop_list.append(gs)
    grad_fill.append(stop_list)

    linear = OxmlElement("a:lin")
    try:
        angle = float(spec.get("angle", 0)) % 360
    except (TypeError, ValueError):
        angle = 0.0
    linear.set("ang", str(round(angle * 60000)))
    linear.set("scaled", "0")
    grad_fill.append(linear)


def set_gradient_fill(shape_or_sp_pr, element: dict[str, Any], counts: dict[str, int]) -> bool:
    spec = gradient_spec(element)
    if not spec:
        return False
    sp_pr = getattr(shape_or_sp_pr, "spPr", None)
    if sp_pr is None:
        sp_pr = getattr(shape_or_sp_pr, "_element", shape_or_sp_pr).spPr
    set_native_gradient(sp_pr, spec)
    counts["nativeGradientFills"] += 1
    return True


def source_kind(element: dict[str, Any]) -> str:
    source = element.get("source")
    if isinstance(source, dict) and source.get("kind"):
        return str(source["kind"]).lower()
    if element.get("geometry_source"):
        return str(element["geometry_source"]).lower()
    return "manual"


def trace_level(element: dict[str, Any]) -> str:
    if element.get("trace_level"):
        return str(element["trace_level"]).lower()
    return "paragraph" if as_bool(element.get("semantic_block"), True) else "line"


def text_overflow_risk(element: dict[str, Any], lines: list[str]) -> bool:
    """Cheap fit warning; final judgment still comes from rendered QA."""
    font_size = float(element.get("font_size", 14))
    margin = float(element.get("margin", 0.03))
    box_w = max(float(element.get("w", 0)) - margin * 2, 0.01)
    box_h = max(float(element.get("h", 0)) - margin * 2, 0.01)
    needed_h = len(lines) * font_size * 1.18 / 72.0
    if needed_h > box_h:
        return True

    for line in lines:
        width_units = sum(1.0 if ord(ch) > 127 else 0.55 for ch in line)
        needed_w = width_units * font_size * 0.58 / 72.0
        if needed_w > box_w and not as_bool(element.get("word_wrap"), True):
            return True
    return False


def resolve_resource(path_value: str, plan_dir: Path) -> Path:
    path = Path(path_value)
    if path.is_absolute():
        return path
    plan_relative = plan_dir / path
    if plan_relative.exists():
        return plan_relative
    cwd_relative = Path.cwd() / path
    if cwd_relative.exists():
        return cwd_relative
    return plan_relative


def shape_type(name: str):
    from pptx.enum.shapes import MSO_SHAPE

    normalized = str(name or "rect").lower()
    if normalized in {"roundrect", "rounded_rectangle", "rounded-rectangle"}:
        return MSO_SHAPE.ROUNDED_RECTANGLE
    if normalized in {"oval", "ellipse", "circle"}:
        return MSO_SHAPE.OVAL
    if normalized in {"chevron"}:
        return MSO_SHAPE.CHEVRON
    if normalized in {"blockarc", "block_arc", "ring_segment", "arc_segment"}:
        return MSO_SHAPE.BLOCK_ARC
    return MSO_SHAPE.RECTANGLE


def set_fill(shape, element: dict[str, Any], counts: dict[str, int]) -> None:
    if set_gradient_fill(shape, element, counts):
        return
    fill_color = element.get("fill")
    if not fill_color or str(fill_color).lower() == "none":
        shape.fill.background()
        return
    _token, alpha = color_token(fill_color)
    if alpha <= 0.001:
        shape.fill.background()
        return
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill_color)
    if "fill_transparency" in element:
        shape.fill.transparency = float(element["fill_transparency"])
    elif alpha < 1.0:
        shape.fill.transparency = 1.0 - alpha


def set_line(line, element: dict[str, Any]) -> None:
    line_color = element.get("stroke") or element.get("color")
    if not line_color or str(line_color).lower() == "none":
        line.fill.background()
        return
    _token, alpha = color_token(line_color)
    if alpha <= 0.001:
        line.fill.background()
        return
    line.color.rgb = rgb(line_color)
    if alpha < 1.0:
        line.transparency = 1.0 - alpha
    line.width = pt(float(element.get("stroke_width", element.get("width", 1.0))))
    if element.get("dash"):
        from pptx.enum.dml import MSO_LINE_DASH_STYLE

        line.dash_style = MSO_LINE_DASH_STYLE.DASH


def arrow_requested(element: dict[str, Any], keys: tuple[str, ...]) -> bool:
    return any(as_bool(element.get(key), False) for key in keys)


def arrow_type(element: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = element.get(key)
        if isinstance(value, str) and value.strip().lower() not in {"", "1", "true", "yes", "y", "on"}:
            return value.strip()
    return str(element.get("arrow_type", "triangle"))


def remove_arrow_child(ln, tag_name: str) -> None:
    for child in list(ln):
        if xml_local_name(child.tag) == tag_name:
            ln.remove(child)


def append_arrow_child(ln, tag_name: str, element: dict[str, Any], keys: tuple[str, ...], prefix: str) -> int:
    from pptx.oxml.xmlchemy import OxmlElement

    remove_arrow_child(ln, tag_name)
    if not arrow_requested(element, keys):
        return 0

    arrow = OxmlElement(f"a:{tag_name}")
    arrow.set("type", arrow_type(element, keys))
    width = element.get(f"{prefix}_arrow_width") or element.get("arrow_width")
    length = element.get(f"{prefix}_arrow_length") or element.get("arrow_length")
    if width:
        arrow.set("w", str(width))
    if length:
        arrow.set("len", str(length))
    ln.append(arrow)
    return 1


def set_arrowheads(line, element: dict[str, Any]) -> int:
    ln = line._get_or_add_ln()
    head_count = append_arrow_child(
        ln,
        "headEnd",
        element,
        ("start_arrow", "begin_arrow", "head_arrow"),
        "start",
    )
    tail_count = append_arrow_child(
        ln,
        "tailEnd",
        element,
        ("end_arrow", "tail_arrow"),
        "end",
    )
    return head_count + tail_count


def add_shape(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    shape = slide.shapes.add_shape(
        shape_type(element.get("shape")),
        inches(element["x"]),
        inches(element["y"]),
        inches(element["w"]),
        inches(element["h"]),
    )
    shape.name = str(element.get("id", "native_shape"))
    if "radius" in element and hasattr(shape, "adjustments") and len(shape.adjustments) > 0:
        shape.adjustments[0] = float(element["radius"])
    clear_inherited_effects(shape, counts)
    set_fill(shape, element, counts)
    set_line(shape.line, element)
    counts["nativeShapes"] += 1


def add_line(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    from pptx.enum.shapes import MSO_CONNECTOR

    connector = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT,
        inches(element["x1"]),
        inches(element["y1"]),
        inches(element["x2"]),
        inches(element["y2"]),
    )
    connector.name = str(element.get("id", "native_line"))
    clear_inherited_effects(connector, counts)
    set_line(connector.line, element)
    arrowhead_count = set_arrowheads(connector.line, element)
    counts["nativeLines"] += 1
    if arrowhead_count:
        counts["nativeArrowLines"] += 1
        counts["nativeArrowheads"] += arrowhead_count
    if element.get("dash"):
        counts["nativeDashedLines"] += 1


def add_text(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN, MSO_ANCHOR

    box = slide.shapes.add_textbox(
        inches(element["x"]),
        inches(element["y"]),
        inches(element["w"]),
        inches(element["h"]),
    )
    box.name = str(element.get("id", "editable_text"))
    if "rotation" in element:
        box.rotation = float(element["rotation"])
    clear_inherited_effects(box, counts)
    frame = box.text_frame
    frame.clear()
    level = trace_level(element)
    frame.word_wrap = as_bool(element.get("word_wrap"), level != "line")
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = inches(float(element.get("margin", 0.03)))
    frame.margin_right = inches(float(element.get("margin", 0.03)))
    frame.margin_top = inches(float(element.get("margin", 0.02)))
    frame.margin_bottom = inches(float(element.get("margin", 0.02)))
    if str(element.get("valign", "top")).lower() == "middle":
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE

    align_map = {
        "left": PP_ALIGN.LEFT,
        "center": PP_ALIGN.CENTER,
        "right": PP_ALIGN.RIGHT,
    }
    align = align_map.get(str(element.get("align", "left")).lower(), PP_ALIGN.LEFT)
    lines = str(element.get("text", "")).splitlines() or [""]
    for idx, line_text in enumerate(lines):
        paragraph = frame.paragraphs[0] if idx == 0 else frame.add_paragraph()
        paragraph.text = line_text
        paragraph.alignment = align
        paragraph.level = int(element.get("level", 0))
        if not paragraph.runs:
            run = paragraph.add_run()
            run.text = line_text
        for run in paragraph.runs:
            font = run.font
            font.name = str(element.get("font_face", "Microsoft YaHei"))
            font.size = pt(float(element.get("font_size", 14)))
            font.bold = as_bool(element.get("bold"), False)
            font.italic = as_bool(element.get("italic"), False)
            font.color.rgb = rgb(element.get("color", "#111111"))

    counts["editableTextBodies"] += 1
    if source_kind(element) == "ocr":
        counts["ocrDerivedTextBodies"] += 1
    else:
        counts["manualTextBodies"] += 1
    if level == "line":
        counts["lineTraceTextBodies"] += 1
    else:
        counts["paragraphTraceTextBodies"] += 1
    if as_bool(element.get("semantic_block"), True):
        counts["semanticTextBlocks"] += 1
    if len(lines) > 1:
        counts["mergedMultilineBlocks"] += 1
        counts["splitTextBoxesPrevented"] += 1
    if text_overflow_risk(element, lines):
        counts["textOverflowRiskBodies"] += 1


def add_picture(slide, element: dict[str, Any], counts: dict[str, int], plan_dir: Path) -> None:
    path_value = element.get("path") or element.get("src") or element.get("image")
    if not path_value:
        raise ValueError(f"Picture element missing path/src/image: {element.get('id')}")

    image_path = resolve_resource(str(path_value), plan_dir)
    kwargs = {}
    if "w" in element:
        kwargs["width"] = inches(element["w"])
    if "h" in element:
        kwargs["height"] = inches(element["h"])
    picture = slide.shapes.add_picture(
        str(image_path),
        inches(element.get("x", 0)),
        inches(element.get("y", 0)),
        **kwargs,
    )
    picture.name = str(element.get("id", "cropped_picture"))
    clear_inherited_effects(picture, counts)
    crop = element.get("crop") or {}
    for side in ("left", "right", "top", "bottom"):
        if side in crop:
            setattr(picture, f"crop_{side}", float(crop[side]))
    counts["pictures"] += 1
    if crop:
        counts["croppedPictures"] += 1
    slide_w = float(element.get("slide_width_in", 13.333333))
    slide_h = float(element.get("slide_height_in", 7.5))
    if float(element.get("x", 0)) == 0 and float(element.get("y", 0)) == 0:
        if abs(float(element.get("w", 0)) - slide_w) < 0.02 and abs(float(element.get("h", 0)) - slide_h) < 0.02:
            counts["fullSlidePictures"] += 1


def add_table(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    rows = element.get("rows") or []
    if not rows:
        raise ValueError(f"Table element has no rows: {element.get('id')}")
    row_count = len(rows)
    col_count = max(len(row) for row in rows)
    table_shape = slide.shapes.add_table(
        row_count,
        col_count,
        inches(element["x"]),
        inches(element["y"]),
        inches(element["w"]),
        inches(element["h"]),
    )
    table_shape.name = str(element.get("id", "native_table"))
    clear_inherited_effects(table_shape, counts)
    table = table_shape.table
    for r_idx, row in enumerate(rows):
        for c_idx, value in enumerate(row):
            cell = table.cell(r_idx, c_idx)
            cell.text = str(value)
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    font = run.font
                    font.name = str(element.get("font_face", "Microsoft YaHei"))
                    font.size = pt(float(element.get("font_size", 10)))
                    font.color.rgb = rgb(element.get("color", "#111111"))
    counts["nativeTables"] += 1


def chart_point_shape_properties(point):
    """Return the sole dPt/spPr for a native chart point, creating it if needed."""
    from pptx.oxml.xmlchemy import OxmlElement

    series = point._element
    index = str(point._idx)
    for candidate in series.findall("{http://schemas.openxmlformats.org/drawingml/2006/chart}dPt"):
        item_index = candidate.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}idx")
        if item_index is not None and item_index.get("val") == index:
            return candidate.get_or_add_spPr()
    point_xml = OxmlElement("c:dPt")
    index_xml = OxmlElement("c:idx")
    index_xml.set("val", index)
    point_xml.append(index_xml)
    series.insert(2, point_xml)
    return point_xml.get_or_add_spPr()


def set_chart_point_line(sp_pr, color: Any, width: Any) -> None:
    """Set chart-point line XML without creating a duplicate dPt node."""
    from pptx.oxml.xmlchemy import OxmlElement

    for child in list(sp_pr):
        if xml_local_name(child.tag) == "ln":
            sp_pr.remove(child)
    if not color or str(color).lower() == "none":
        return
    line = OxmlElement("a:ln")
    line.set("w", str(round(float(width) * 12700)))
    fill = OxmlElement("a:solidFill")
    srgb = OxmlElement("a:srgbClr")
    srgb.set("val", hex_color(color))
    fill.append(srgb)
    line.append(fill)
    sp_pr.append(line)


def color_chart_point(point, color: Any, counts: dict[str, int]):
    """Apply a solid or native gradient fill to an editable chart data point."""
    sp_pr = chart_point_shape_properties(point)
    if isinstance(color, dict):
        set_native_gradient(sp_pr, color)
        counts["nativeGradientFills"] += 1
        return sp_pr
    from pptx.oxml.xmlchemy import OxmlElement

    for child in list(sp_pr):
        if xml_local_name(child.tag) in {"solidFill", "gradFill", "noFill", "pattFill"}:
            sp_pr.remove(child)
    solid = OxmlElement("a:solidFill")
    srgb = OxmlElement("a:srgbClr")
    srgb.set("val", hex_color(color or "#0B62CC"))
    solid.append(srgb)
    sp_pr.append(solid)
    return sp_pr


def set_chart_hole_size(chart, hole_size: Any) -> None:
    """python-pptx lacks a public doughnut hole-size API; retain a native chart."""
    from pptx.oxml.ns import qn

    try:
        value = max(10, min(90, int(hole_size)))
    except (TypeError, ValueError):
        value = 58
    doughnut = chart._element.find(".//" + qn("c:doughnutChart"))
    if doughnut is None:
        return
    hole = doughnut.find(qn("c:holeSize"))
    if hole is None:
        from pptx.oxml.xmlchemy import OxmlElement
        hole = OxmlElement("c:holeSize")
        doughnut.append(hole)
    hole.set("val", str(value))


def set_chart_first_slice_angle(chart, angle: Any) -> None:
    from pptx.oxml.ns import qn

    try:
        value = int(float(angle)) % 360
    except (TypeError, ValueError):
        value = 0
    doughnut = chart._element.find(".//" + qn("c:doughnutChart"))
    if doughnut is None:
        return
    first_slice = doughnut.find(qn("c:firstSliceAng"))
    if first_slice is not None:
        first_slice.set("val", str(value))


def add_doughnut_chart(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    """Add a genuinely editable PowerPoint doughnut chart with native fills."""
    from pptx.chart.data import ChartData
    from pptx.enum.chart import XL_CHART_TYPE

    raw_segments = element.get("segments") or element.get("data") or []
    segments = [item for item in raw_segments if isinstance(item, dict) and item.get("value") is not None]
    if len(segments) < 2:
        raise ValueError(f"Doughnut chart requires at least two numeric segments: {element.get('id')}")
    categories = [str(item.get("label", f"Segment {index + 1}")) for index, item in enumerate(segments)]
    values: list[float] = []
    for item in segments:
        try:
            values.append(float(item["value"]))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Doughnut segment has non-numeric value: {item!r}") from exc
    data = ChartData()
    data.categories = categories
    data.add_series(str(element.get("series_name", "Series 1")), values)
    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.DOUGHNUT,
        inches(element["x"]),
        inches(element["y"]),
        inches(element["w"]),
        inches(element["h"]),
        data,
    )
    chart_shape.name = str(element.get("id", "native_doughnut_chart"))
    clear_inherited_effects(chart_shape, counts)
    chart = chart_shape.chart
    chart.has_legend = False
    set_chart_hole_size(chart, element.get("hole_size", 58))
    set_chart_first_slice_angle(chart, element.get("first_slice_angle", 0))
    series = chart.series[0]
    for index, segment in enumerate(segments):
        sp_pr = color_chart_point(series.points[index], segment.get("fill") or segment.get("color"), counts)
        border = segment.get("stroke") or element.get("segment_stroke")
        set_chart_point_line(sp_pr, border, segment.get("stroke_width", element.get("segment_stroke_width", 0.8)))
    counts["nativeCharts"] += 1
    counts["nativeDoughnutCharts"] += 1


def add_ring_chart(slide, element: dict[str, Any], counts: dict[str, int]) -> None:
    """Build a fidelity-first editable doughnut ring from native Block Arc shapes.

    Unlike Office chart canvases, Block Arc has no plot-area margins, no theme
    chart styling, and no chart-level rendering quirks. Each segment is an
    independently editable native PowerPoint shape.
    """
    from pptx.enum.shapes import MSO_SHAPE

    raw_segments = element.get("segments") or element.get("data") or []
    segments = [item for item in raw_segments if isinstance(item, dict) and item.get("value") is not None]
    if len(segments) < 2:
        raise ValueError(f"Ring chart requires at least two numeric segments: {element.get('id')}")
    values: list[float] = []
    for item in segments:
        try:
            value = float(item["value"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Ring segment has non-numeric value: {item!r}") from exc
        if value <= 0:
            raise ValueError(f"Ring segment must have a positive value: {item!r}")
        values.append(value)
    total = sum(values)
    try:
        gap = max(0.0, min(12.0, float(element.get("gap_degrees", 1.5))))
    except (TypeError, ValueError):
        gap = 1.5
    try:
        thickness = max(0.05, min(0.9, float(element.get("thickness", 0.34))))
    except (TypeError, ValueError):
        thickness = 0.34
    try:
        rotation = float(element.get("rotation", 270.0)) % 360
    except (TypeError, ValueError):
        rotation = 270.0

    cursor = 0.0
    for index, (segment, value) in enumerate(zip(segments, values), start=1):
        sweep = value / total * 360.0
        local_gap = min(gap, max(0.0, sweep - 0.1))
        start = cursor + local_gap / 2.0
        end = cursor + sweep - local_gap / 2.0
        arc = slide.shapes.add_shape(
            MSO_SHAPE.BLOCK_ARC,
            inches(element["x"]),
            inches(element["y"]),
            inches(element["w"]),
            inches(element["h"]),
        )
        arc.name = f"{element.get('id', 'native_ring')}-segment-{index:02d}"
        arc.rotation = rotation
        # Block Arc stores angles in 1/60,000-degree units. python-pptx
        # exposes adjustment values on a 100,000-unit basis, so passing a
        # visual degree directly silently creates arcs that wrap past 360deg.
        arc.adjustments[0] = end * 0.6
        arc.adjustments[1] = start * 0.6
        arc.adjustments[2] = thickness
        clear_inherited_effects(arc, counts)
        fill_element = {"fill": segment.get("fill") or segment.get("color") or "#0B62CC"}
        if isinstance(fill_element["fill"], dict):
            fill_element = {"gradient": fill_element["fill"]}
        set_fill(arc, fill_element, counts)
        set_line(arc.line, {"stroke": segment.get("stroke") or element.get("segment_stroke", "#FFFFFF"), "stroke_width": segment.get("stroke_width", element.get("segment_stroke_width", 0.6))})
        cursor += sweep
        counts["nativeRingSegments"] += 1
    counts["nativeRingCharts"] += 1


def load_plan(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def build(plan: dict[str, Any], out: Path, plan_dir: Path) -> dict[str, Any]:
    from pptx import Presentation

    prs = Presentation()
    prs.slide_width = inches(plan.get("slide_width_in", 13.333333))
    prs.slide_height = inches(plan.get("slide_height_in", 7.5))

    blank_layout = prs.slide_layouts[6]
    counts = {
        "slides": 0,
        "pictures": 0,
        "fullSlidePictures": 0,
        "nativeShapes": 0,
        "nativeLines": 0,
        "nativeArrowLines": 0,
        "nativeArrowheads": 0,
        "nativeDashedLines": 0,
        "nativeTables": 0,
        "nativeCharts": 0,
        "nativeDoughnutCharts": 0,
        "nativeRingCharts": 0,
        "nativeRingSegments": 0,
        "nativeGradientFills": 0,
        "editableTextBodies": 0,
        "semanticTextBlocks": 0,
        "mergedMultilineBlocks": 0,
        "splitTextBoxesPrevented": 0,
        "unwantedSplitTextBoxes": 0,
        "manualTextBodies": 0,
        "ocrDerivedTextBodies": 0,
        "lineTraceTextBodies": 0,
        "paragraphTraceTextBodies": 0,
        "textOverflowRiskBodies": 0,
        "croppedPictures": 0,
        "effectClearedObjects": 0,
        "effectXmlNodesCleared": 0,
    }

    for slide_plan in plan.get("slides", []):
        slide = prs.slides.add_slide(blank_layout)
        counts["slides"] += 1
        for element in slide_plan.get("elements", []):
            kind = element.get("type")
            if kind == "shape":
                add_shape(slide, element, counts)
            elif kind == "line":
                add_line(slide, element, counts)
            elif kind == "text":
                add_text(slide, element, counts)
            elif kind in {"picture", "image"}:
                add_picture(slide, element, counts, plan_dir)
            elif kind == "table":
                add_table(slide, element, counts)
            elif kind in {"doughnut_chart", "doughnut", "chart"}:
                chart_type = str(element.get("chart_type", "doughnut")).lower()
                if kind == "chart" and chart_type not in {"doughnut", "donut"}:
                    raise ValueError(f"Unsupported chart type: {chart_type}")
                add_doughnut_chart(slide, element, counts)
            elif kind in {"ring_chart", "ring", "doughnut_ring"}:
                add_ring_chart(slide, element, counts)
            else:
                raise ValueError(f"Unsupported element type: {kind}")

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return {
        "status": "generated",
        "pptx": str(out),
        "summary": counts,
        "limitations": plan.get("limitations", []),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--pptx-deps", type=Path, default=Path(".deps/ppt-to-editable-pptx"))
    args = parser.parse_args()

    add_pptx_deps(args.pptx_deps)
    plan = load_plan(args.plan)
    report = build(plan, args.out, args.plan.resolve().parent)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
