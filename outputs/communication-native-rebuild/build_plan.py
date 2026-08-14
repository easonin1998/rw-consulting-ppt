import json
from pathlib import Path


OUT = Path(__file__).resolve().parent
elements = []


def shape(id, x, y, w, h, fill, stroke="none", sw=0.6, kind="roundRect", radius=0.08):
    item = {"id": id, "type": "shape", "shape": kind, "x": x, "y": y, "w": w, "h": h,
            "fill": fill, "stroke": stroke, "stroke_width": sw,
            "source": {"kind": "native_shape"}}
    if kind == "roundRect":
        item["radius"] = radius
    elements.append(item)


def line(id, x1, y1, x2, y2, color="#2B6CE0", width=1.0, dash=False, arrow=False):
    elements.append({"id": id, "type": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                     "color": color, "width": width, "dash": dash, "end_arrow": arrow,
                     "source": {"kind": "native_line"}})


def text(id, x, y, w, h, value, size=12, color="#092A71", bold=False, align="left", valign="middle"):
    h = max(h, len(str(value).splitlines()) * size * 1.18 / 72.0 + .02)
    elements.append({"id": id, "type": "text", "x": x, "y": y, "w": w, "h": h, "text": value,
                     "font_size": size, "font_face": "Microsoft YaHei", "color": color, "bold": bold,
                     "align": align, "valign": valign, "margin": 0.01, "word_wrap": False,
                     "trace_level": "line", "semantic_block": False,
                     "source": {"kind": "manual_reviewed_text", "review_status": "corrected"}})


def number_badge(id, n, x, y):
    shape(id + "-circle", x, y, .25, .25, "#0B62CC", "none", kind="oval")
    text(id + "-value", x, y + .005, .25, .22, str(n), 10, "#FFFFFF", True, "center")


def card_base(id, x, y, w, h):
    shape(id, x, y, w, h, "#FFFFFF", "#C9DCF7", .7, "roundRect", .06)


def mini_icon(id, x, y, label, fill="#0B62CC"):
    shape(id + "-circle", x, y, .32, .32, fill, "none", kind="oval")
    text(id + "-symbol", x, y + .01, .32, .26, label, 13, "#FFFFFF", True, "center")


# Canvas and title
shape("canvas", 0, 0, 13.333, 7.5, "#FBFDFF", "none", kind="rect")
shape("top-glow", 0, 0, 13.333, 1.02, "#F2F8FF", "none", kind="rect")
line("title-rule", .15, 1.0, 13.18, 1.0, "#B9D7F8", 1.1)
text("page-title", 2.2, .16, 8.95, .62, "绂忕敯鍖烘柊涓€浠ｉ€氫俊缃戠幇鐘舵儏鍐?, 35, "#062869", True, "center")
text("top-5g", 11.2, .22, 1.15, .45, "5G", 28, "#1262DB", True, "center")
for i, h in enumerate([.24, .40, .54, .31, .45]):
    shape(f"skyline-{i}", .28 + i * .16, .75 - h, .09, h, "#C6DFFC", "none", kind="rect")
for i, h in enumerate([.28, .43, .34, .56]):
    shape(f"circuit-{i}", 12.35 + i * .15, .76 - h, .07, h, "#C6DFFC", "none", kind="rect")

# Main panels and header bands
shape("left-panel", .17, 1.04, 7.28, 5.25, "#FFFFFF", "#C4DCF9", .8, "roundRect", .08)
shape("right-panel", 7.58, 1.04, 5.57, 5.25, "#FFFFFF", "#C4DCF9", .8, "roundRect", .08)
shape("left-header", .17, 1.04, 7.28, .48, "#0A53B8", "none", kind="roundRect", radius=.08)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#063FA8"}, {"position": .58, "color": "#1769D9"}, {"position": 1, "color": "#B7D8FF"}]}
shape("right-header", 7.58, 1.04, 5.57, .48, "#0A53B8", "none", kind="roundRect", radius=.08)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#063FA8"}, {"position": .58, "color": "#1769D9"}, {"position": 1, "color": "#B7D8FF"}]}
mini_icon("left-header-icon", .37, 1.12, "~")
mini_icon("right-header-icon", 7.77, 1.12, "#")
text("left-header-text", .73, 1.105, 5.5, .32, "鏂颁竴浠ｉ€氫俊缃戝叏鍩熻鐩栵紝鏅烘収搴旂敤鍦烘櫙涓板瘜", 16, "#FFFFFF", True)
text("right-header-text", 8.14, 1.105, 2.4, .32, "椤圭洰寤鸿鎯呭喌", 16, "#FFFFFF", True)

# Left six cards
card_base("card-1", .27, 1.62, 2.58, 2.08)
number_badge("card-1-n", 1, .40, 1.72)
text("card-1-title", .72, 1.73, 1.5, .25, "绉诲姩閫氫俊鍩虹珯", 12, "#092A71", True)
line("card-1-divider", 1.64, 2.02, 1.64, 3.15, "#B6CDEB", .7)
text("card-1-left-label", .50, 2.06, .92, .23, "5G鍩虹珯", 10, "#182C53", True, "center")
text("card-1-right-label", 1.79, 2.06, .85, .23, "5G-A鍩虹珯", 10, "#182C53", True, "center")
text("card-1-left-value", .43, 2.30, 1.12, .43, ">8000搴?, 22, "#0A53B8", True, "center")
text("card-1-right-value", 1.76, 2.30, .92, .43, ">550搴?, 20, "#0A8E8C", True, "center")
for i, h in enumerate([.15, .22, .29, .36, .44, .51]):
    shape(f"chart-left-{i}", .52 + i * .16, 3.19 - h, .105, h, "#77AEFF", "none", kind="rect")
for i, h in enumerate([.13, .20, .29, .36, .44]):
    shape(f"chart-right-{i}", 1.84 + i * .15, 3.19 - h, .10, h, "#78D9D4", "none", kind="rect")
shape("card-1-pill", .43, 3.25, 2.18, .30, "#0B61CE", "none", kind="roundRect", radius=.06)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#0648B8"}, {"position": 1, "color": "#1779E6"}]}
text("card-1-pill-text", .53, 3.26, 1.98, .24, "鈽? 瀵嗗害鍏ㄥ競绗竴", 10, "#FFFFFF", True, "center")

card_base("card-2", 2.92, 1.62, 2.38, 2.08)
number_badge("card-2-n", 2, 3.05, 1.72)
text("card-2-title", 3.37, 1.73, 1.0, .25, "缃戠粶璐ㄩ噺", 12, "#092A71", True)
text("card-2-note", 3.18, 2.06, 1.86, .22, "瑕嗙洊骞垮害銆佹繁搴︺€佷紶杈撳厛杩涙€?, 9, "#182C53", True, "center")
text("card-2-rank", 3.35, 2.32, 1.5, .38, "绗竴姊槦", 19, "#0A53B8", True, "center")
shape("card-2-award", 3.34, 2.83, 1.55, .56, "#0B5FC4", "#F3B23B", .7, "roundRect", .06)
text("card-2-award-text", 3.44, 2.86, 1.36, .50, "涓浗淇￠€氶櫌瀹炴祴锛歕n5G瀵嗗害鏈€澶с€佽鐩栨渶楂樸€乗n浣撻獙鏈€浼?, 8.5, "#FFFFFF", True, "center")
text("card-2-left-laurel", 3.05, 2.86, .22, .48, "<", 25, "#DCA62A", True, "center")
text("card-2-right-laurel", 4.95, 2.86, .22, .48, ">", 25, "#DCA62A", True, "center")

card_base("card-3", 5.37, 1.62, 1.98, 2.08)
number_badge("card-3-n", 3, 5.49, 1.72)
text("card-3-title", 5.80, 1.73, .9, .25, "鏅鸿兘鏉?, 12, "#092A71", True)
text("card-3-value", 5.63, 2.19, 1.08, .42, "3700鏍?, 22, "#058B87", True, "center")
shape("coverage-ring-o", 5.55, 2.72, .54, .54, "#12AAA1", "none", kind="oval")
shape("coverage-ring-i", 5.62, 2.79, .40, .40, "#FFFFFF", "none", kind="oval")
text("coverage-text", 5.57, 2.86, .50, .16, "瑕嗙洊鐜?, 7.5, "#0E5862", True, "center")
text("coverage-value", 5.57, 3.02, .50, .15, "鍏ㄥ競绗?", 7.5, "#0E5862", True, "center")
shape("density-ring-o", 6.27, 2.72, .54, .54, "#12AAA1", "none", kind="oval")
shape("density-ring-i", 6.34, 2.79, .40, .40, "#FFFFFF", "none", kind="oval")
text("density-text", 6.29, 2.86, .50, .16, "瀵嗗害", 7.5, "#0E5862", True, "center")
text("density-value", 6.29, 3.02, .50, .15, "鍏ㄥ競绗?", 7.5, "#0E5862", True, "center")
elements.append({"id": "smart-pole-art", "type": "picture", "path": "crops/smart-pole.png", "x": 6.87, "y": 1.73, "w": .43, "h": 1.32,
                 "source": {"kind": "source_icon_crop", "source_crop_px": [842, 212, 920, 452], "reason": "Detailed smart-pole illustration retained as a high-PPI source crop"}})

card_base("card-4", .27, 3.77, 2.58, 1.82)
number_badge("card-4-n", 4, .40, 3.86)
text("card-4-title", .72, 3.87, 1.35, .24, "5G铻嶅悎搴旂敤", 12, "#092A71", True)
apps = [("+", "鏅烘収鍖荤枟", "#2C7BE5"), ("*", "鏅烘収鏁欒偛", "#0C9B95"), ("o", "鏅烘収鍏氬缓", "#CE4C2A"), ("#", "鏅烘収鍦伴搧", "#6957D5")]
for i, (symbol, label, color) in enumerate(apps):
    x = .43 + i * .55
    shape(f"app-{i}-box", x, 4.22, .46, .70, "#F7FAFF", "#C8DDF7", .5, "roundRect", .04)
    text(f"app-{i}-symbol", x, 4.27, .46, .26, symbol, 17, color, True, "center")
    text(f"app-{i}-label", x, 4.65, .46, .15, label, 6.7, "#1C3159", True, "center")
shape("card-4-bottom", .43, 5.08, 2.16, .29, "#0C57C3", "none", kind="roundRect", radius=.06)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#0849B3"}, {"position": 1, "color": "#1A7DE0"}]}
text("card-4-bottom-text", .49, 5.10, 2.04, .20, "褰㈡垚鍏ㄥ競鍙鍒舵帹骞跨殑绂忕敯妯″紡", 8.2, "#FFFFFF", True, "center")

card_base("card-5", 2.92, 3.77, 2.38, 1.82)
number_badge("card-5-n", 5, 3.05, 3.86)
text("card-5-title", 3.37, 3.87, 1.2, .24, "璧涗簨涓庡椤?, 12, "#092A71", True)
for i, title in enumerate(["缁芥斁鏉?, "鍏夊崕鏉?]):
    x = 3.13 + i * 1.08
    shape(f"medal-{i}", x, 4.27, .70, .70, "#FFFDF7", "#E4B142", 1.1, "oval")
    shape(f"medal-{i}-inner", x + .06, 4.33, .58, .58, "#FFFFFF", "#F2D377", .4, "oval")
    text(f"medal-{i}-name", x + .08, 4.42, .54, .16, title, 8, "#604208", True, "center")
    text(f"medal-{i}-award", x + .08, 4.59, .54, .18, "鍏ㄥ浗涓€绛夊", 7, "#604208", True, "center")
    shape(f"medal-{i}-ribbon", x + .27, 4.96, .16, .28, "#BC2029", "none", kind="chevron")
shape("card-5-bottom", 3.12, 5.08, 1.99, .29, "#0C57C3", "none", kind="roundRect", radius=.06)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#0849B3"}, {"position": 1, "color": "#1A7DE0"}]}
text("card-5-bottom-text", 3.18, 5.10, 1.87, .20, "鎵垮姙澶氬眾鍏ㄥ浗鎬诲喅璧涳紝甯告€佸寲杈撳嚭缁忛獙", 7.3, "#FFFFFF", True, "center")

card_base("card-6", 5.37, 3.77, 1.98, 1.82)
number_badge("card-6-n", 6, 5.49, 3.86)
text("card-6-title", 5.80, 3.87, 1.2, .24, "鍏夌綉鍗囩骇涓?G", 12, "#092A71", True)
text("card-6-value", 5.62, 4.20, 1.34, .32, "50G-PON", 17, "#058B87", True, "center")
text("card-6-note", 5.52, 4.55, 1.65, .18, "涓囧厗瀹藉甫瑕嗙洊50+閲嶇偣鍦烘櫙", 7.4, "#162B50", True, "center")
for i, label in enumerate(["瀛︽牎", "涓夌敳鍖婚櫌", "楂樼妤煎畤", "浜т笟绀惧尯"]):
    x = 5.48 + i * .43
    shape(f"fiber-{i}", x, 4.82, .36, .44, "#F6FAFF", "#C5DDF6", .45, "roundRect", .03)
    text(f"fiber-{i}-symbol", x, 4.85, .36, .20, "#", 10, "#0B62CC", True, "center")
    text(f"fiber-{i}-label", x, 5.06, .36, .13, label, 5.4, "#18345D", True, "center")
shape("card-6-bottom", 5.47, 5.31, 1.79, .27, "#06A29A", "none", kind="roundRect", radius=.05)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#058C87"}, {"position": 1, "color": "#1ABDAA"}]}
text("card-6-bottom-text", 5.55, 5.33, 1.63, .18, "鍥涚淮鎺ㄨ繘6G棰勭爺", 8.2, "#FFFFFF", True, "center")

# Left panel flow bar
shape("left-flow", .27, 5.72, 7.08, .42, "#F7FAFF", "#C6DCF7", .55, "roundRect", .06)
for i, (label, color) in enumerate([("5G鍏ㄥ煙瑕嗙洊", "#0B62CC"), ("鏅烘収鍦烘櫙涓板瘜", "#079990"), ("涓囧厗鍏夌綉鍗囩骇", "#0B62CC"), ("6G棰勭爺甯冨眬", "#0B62CC")]):
    x = .52 + i * 1.67
    mini_icon(f"flow-{i}", x, 5.77, "*" if i != 2 else "~", color)
    text(f"flow-{i}-label", x + .35, 5.78, 1.16, .22, label, 10, "#0A4DAD" if i != 1 else "#087B78", True)
    if i < 3:
        line(f"flow-arrow-{i}", x + 1.30, 5.93, x + 1.52, 5.93, "#1A68D1", 1.5, arrow=True)

# Right headline and donut
text("right-head-intro", 8.08, 1.78, 2.18, .34, "绂忕敯鍖烘柊涓€浠ｉ€氫俊缃戦」鐩叡", 13, "#142A55", True)
text("right-head-count", 10.13, 1.67, .72, .58, "13", 31, "#0A59C6", True, "center")
text("right-head-unit", 10.79, 1.81, .28, .28, "涓紝", 13, "#142A55", True)
text("right-head-invest", 11.05, 1.78, .62, .34, "鎬绘姇璧?, 13, "#142A55", True)
text("right-head-money", 11.67, 1.67, .77, .58, "50", 31, "#00A399", True, "center")
text("right-head-yuan", 12.43, 1.81, .45, .28, "浜垮厓", 13, "#142A55", True)
elements.append({"id": "project-donut", "type": "ring_chart", "x": 7.80, "y": 2.78, "w": 2.50, "h": 2.50,
                 "hole_size": 64, "first_slice_angle": 270, "segment_stroke": "#FFFFFF", "segment_stroke_width": .5,
                 "segments": [
                     {"label": "鍦ㄥ缓椤圭洰", "value": 10, "fill": {"angle": 45, "stops": [{"position": 0, "color": "#10B9AA"}, {"position": 1, "color": "#078E9B"}]}},
                     {"label": "鍌ㄥ椤圭洰", "value": 3, "fill": {"angle": 45, "stops": [{"position": 0, "color": "#3E91FA"}, {"position": 1, "color": "#0A43B6"}]}}
                 ],
                 "source": {"kind": "native_chart", "source_bbox_px": [965, 350, 1288, 689]}})
shape("donut-inner", 8.23, 3.20, 1.65, 1.65, "#FFFFFF", "none", kind="oval")
text("donut-label", 8.49, 3.55, 1.14, .20, "椤圭洰鎬绘暟", 10, "#152D59", True, "center")
text("donut-count", 8.46, 3.76, 1.2, .42, "13涓?, 22, "#0A4EBA", True, "center")
line("donut-rule", 8.53, 4.26, 9.58, 4.26, "#9AB7E3", .8)
text("donut-invest-label", 8.52, 4.37, 1.06, .18, "鎬绘姇璧?, 9, "#152D59", True, "center")
text("donut-invest", 8.42, 4.54, 1.26, .38, "50浜垮厓", 20, "#0A4EBA", True, "center")

line("top-connector-h", 10.22, 3.19, 10.54, 3.19, "#08A99E", 1.1, True)
line("top-connector-v", 10.22, 3.19, 10.22, 3.32, "#08A99E", 1.1, True)
line("bottom-connector-h", 10.22, 4.75, 10.54, 4.75, "#1D6EE1", 1.1, True)
line("bottom-connector-v", 10.22, 4.63, 10.22, 4.75, "#1D6EE1", 1.1, True)

def project_card(prefix, y, accent, title, count, investment, note, symbol):
    shape(prefix + "-card", 10.58, y, 2.37, 1.30, "#FFFFFF", accent, .8, "roundRect", .08)
    shape(prefix + "-icon", 10.76, y + .18, .50, .50, accent, "none", kind="oval")
    elements[-1]["gradient"] = {"angle": 45, "stops": [{"position": 0, "color": "#22C6B7" if accent == "#08A99E" else "#4E9AFE"}, {"position": 1, "color": "#087C7B" if accent == "#08A99E" else "#0B45B8"}]}
    text(prefix + "-symbol", 10.76, y + .26, .50, .20, symbol, 15, "#FFFFFF", True, "center")
    text(prefix + "-title", 11.36, y + .18, 1.26, .24, title, 13, "#087C7B" if accent == "#08A99E" else "#0A4EBA", True)
    text(prefix + "-count", 11.35, y + .53, .58, .34, count, 20, "#087C7B" if accent == "#08A99E" else "#0A4EBA", True)
    text(prefix + "-unit", 11.92, y + .59, .32, .18, "涓?|", 9, "#182D53", True)
    text(prefix + "-invest", 12.13, y + .54, .75, .28, investment, 13, "#087C7B" if accent == "#08A99E" else "#0A4EBA", True)
    text(prefix + "-note", 11.35, y + .97, 1.40, .20, note, 8.5, "#1A3156", True)


project_card("ongoing", 2.77, "#08A99E", "鍦ㄥ缓椤圭洰", "10", "鎬绘姇璧?2浜垮厓", "濡傞珮閫熷厜閫氫俊绛?, "~")
project_card("reserve", 4.43, "#1D6EE1", "鍌ㄥ椤圭洰", "3", "鎬绘姇璧?48浜垮厓", "濡備竾鍏嗗厜缃戝缓璁惧伐绋嬬瓑", "#")

# Bottom conclusion strip
shape("bottom-strip", .17, 6.43, 12.96, .83, "#FFFFFF", "#659DF0", .8, "roundRect", .08)
shape("bottom-strip-accent", .18, 6.44, 2.46, .81, "#0C5BC5", "none", kind="roundRect", radius=.08)
elements[-1]["gradient"] = {"angle": 0, "stops": [{"position": 0, "color": "#073DAA"}, {"position": 1, "color": "#4B98F2"}]}
mini_icon("bottom-tower", .47, 6.66, "~", "#FFFFFF")
shape("bottom-shield", 1.92, 6.57, .45, .45, "#FFFFFF", "#B8D8FF", .6, "oval")
text("bottom-shield-symbol", 1.92, 6.67, .45, .18, "*", 13, "#0B62CC", True, "center")
text("bottom-summary", 2.78, 6.57, 9.92, .47, "鎬讳綋涓婏紝绂忕敯鍖哄凡褰㈡垚鈥?G瑕嗙洊棰嗗厛銆佸簲鐢ㄥ満鏅赴瀵屻€佸厜缃戝崌绾у姞閫熴€乗n6G鍓嶇灮甯冨眬鈥濈殑鏂颁竴浠ｉ€氫俊缃戝彂灞曟牸灞€锛岄€氫俊鍩虹鎵庡疄锛屽垱鏂板簲鐢ㄦ椿璺冿紝椤圭洰寤鸿鎸佺画鎺ㄨ繘銆?, 14, "#072B70", True, "center")

plan = {
    "title": "绂忕敯鍖烘柊涓€浠ｉ€氫俊缃戠幇鐘舵儏鍐?- 鍘熺敓閲嶅缓",
    "mode": "reconstruction",
    "slide_width_in": 13.333,
    "slide_height_in": 7.5,
    "source_image": "source.png",
    "source_ocr": "ocr_results.json",
    "notes": [
        "All cards, borders, dividers, connectors, charts and labels are PowerPoint-native objects.",
        "The detailed smart-pole artwork is a single tight 156+ PPI source crop without readable text."
    ],
    "limitations": [
        "AI-generated header artwork and detailed illustration textures were intentionally simplified into editable native geometry rather than enlarged as soft raster crops."
    ],
    "strategy_review": {
        "regions": [
            {
                "id": "smart-pole-detailed-illustration",
                "visual_type": "product_photo_or_detailed_icon_group",
                "source_bbox_px": [842, 212, 920, 452],
                "expected_strategy": "source_icon_crop",
                "actual_strategy": "source_icon_crop",
                "evidence_element_ids": ["smart-pole-art"],
                "text_overlay_element_ids": [],
                "requires_text_overlay": False,
                "reason": "The narrow smart-pole artwork contains fine camera and antenna details; it remains a high-PPI no-text source crop."
            }
        ]
    },
    "protected_visual_anchors": [
        {"id": "project-connectors", "kind": "connector", "source_bbox_px": [1226, 346, 1330, 630], "preservation_status": "reviewed", "strategy": "native_reconstruction", "reason": "The dotted project connectors are native arrow lines."},
        {"id": "left-flow-arrows", "kind": "arrowhead", "source_bbox_px": [223, 725, 716, 768], "preservation_status": "reviewed", "strategy": "native_reconstruction", "reason": "The bottom process flow uses native PowerPoint connectors."}
    ],
    "non_text_anchor_preservation_review": {"status": "reviewed", "missing_required_anchors": False, "issues": []},
    "slides": [{"id": "communication-network", "elements": elements}]
}
(OUT / "source_reconstruction_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
