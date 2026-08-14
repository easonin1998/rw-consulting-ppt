import json
from pathlib import Path


root = Path(__file__).resolve().parent
source = root / "source_reconstruction_plan.json"
target = root / "source_reconstruction_plan.ring-native.json"
plan = json.loads(source.read_text(encoding="utf-8-sig"))

for slide in plan["slides"]:
    for element in slide["elements"]:
        if element.get("id") == "project-donut":
            element["id"] = "project-ring"
            element["type"] = "ring_chart"
            element.pop("hole_size", None)
            element.pop("first_slice_angle", None)
            element["rotation"] = 270
            element["thickness"] = 0.34
            element["gap_degrees"] = 1.2

target.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
