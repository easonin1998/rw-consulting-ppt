# Fast Single-Image Execution

Use this runbook for the default single-image, PPT-only request. It preserves the normal quality floor while avoiding repeated environment probes, audit bundles, and per-image helper programs.

1. Use the existing OCR runtime. Run `run_rapidocr.py` exactly once for the source image; do not probe other virtual environments if the configured runtime is already known-good.
2. Inspect the source and OCR overlay together once. Decide editable text, native geometry, native ring/gradient elements, and tight decorative crops in that same pass.
3. Write `fast_reconstruction_spec.json`, not a `build_*.py` generator. It contains only the reviewed layout declarations and source-crop placements.
4. Run `compile_fast_reconstruction_spec.py` to produce the normal reconstruction plan and crop manifest. The compiler supplies text defaults and safe minimum text heights.
5. Run `run_fast_reconstruction.py` once. It extracts crops, packages the PPTX, and checks structural editability. Deliver only the resulting PPTX.

Do not read the full `SKILL.md`, historical output folders, source-asset workflow, or audit references in this mode unless a quality gate fails. Do not generate an asset bundle, audit report, evidence archive, or per-image Python script.

Keep the normal fidelity rules: no full-slide source image behind duplicate editable text; basic cards, lines, arrows, bars, rings, and gradients are native; detailed iconography and illustrations use tight crops only where native recreation would be visibly worse.

Typical steady-state execution has one OCR run, one visual interpretation pass, one deterministic packaging run, and one structural check. If a rendered/structural gate fails, fix the JSON specification and rerun only the affected deterministic command.
