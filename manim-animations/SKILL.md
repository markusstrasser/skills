---
name: manim-animations
description: "Use when: Manim/3B1B-style math animation, equation visuals, render manim scenes. NOT static figures (/scientific-drawing)."
allowed-tools: Bash, Read, Write, Edit, Grep, Glob
---

# Manim Mathematical Animations

Create high-quality mathematical animations using Manim Community Edition (Python, Grant Sanderson / 3Blue1Brown style).

## Prerequisites & Setup

Requires Python 3.10+ and system dependencies (macOS):
```bash
brew install py3cairo ffmpeg
brew install --cask mactex-no-gui  # For LaTeX rendering
```

Three ways to run Manim:
1. **Project with `uv` (recommended for development):** `cd ~/Projects/manimations && uv sync && uv run manim -pql myfile.py MyScene`
2. **Global / one-off with `uvx`:** `uvx manim -pql myfile.py MyScene` (or `uv tool install manim`)
3. **Extra deps with `uvx --with`:** `uvx --with manim --with scipy manim -pql physics.py PhysicsScene` (or `--with numpy python myanimation.py`)

Verify environment: `manim --version` (or `uvx manim --version`) and `./scripts/check-tools.sh`.

## Quick Start

Every animation inherits from `Scene` and implements `construct(self)`:

```python
from manim import *

class HelloManim(Scene):
    def construct(self):
        text = Text("Hello, Manim!")
        self.play(Write(text))
        self.wait()
```

**Render commands & quality flags:**
```bash
uv run manim -pql hello.py HelloManim           # Preview + play (854x480@15fps)
uv run manim -qm hello.py HelloManim            # Medium (1280x720@30fps)
uv run manim -qh hello.py HelloManim            # High (1920x1080@60fps)
uv run manim -qk hello.py HelloManim            # 4K (3840x2160@60fps)
uvx manim -r 1920,1080 --frame_rate 24 hello.py HelloManim
```

| Flag | Meaning |
|---|---|
| `-p` | Auto-play video after rendering |
| `-ql` / `-qm` / `-qh` / `-qk` | Low (480p15) / Medium (720p30) / High (1080p60) / 4K (2160p60) |
| `-s` / `-t` / `-a` | Save last frame image / transparent background / render all scenes |
| `--format gif` | Export GIF |
| `--from_animation_number N --to_animation_number M` | Render a slice of animations |

**Helper scripts** (auto-detect `uv run` when `pyproject.toml` exists):
```bash
./scripts/render.sh hello.py HelloManim      # Render & auto-open
./scripts/preview.sh hello.py HelloManim     # Preview with live reload
./scripts/render-all.sh hello.py             # All scenes in file
./scripts/batch-render.sh ./animations/      # Batch render directory
```

## Planning a Complex Explainer (Reverse Reasoning)

For any multi-scene explainer, do **not** jump from prompt to Python. Reason *backward* from the target idea to its prerequisites, then walk *forward* through a teachable visual order (the HarleyCoops/Math-To-Manim pattern). Plan these 6 stages in order before writing any `Scene`:

1. **Intent** — pin the one idea the video must land.
2. **Prerequisites** — build the dependency list backward from the target.
3. **Order (curriculum)** — sequence prerequisites into a teachable path: intuition → concrete example → formal statement.
4. **Math packet** — pick exact definitions, equations, and one worked example; prefer the sparsest honest notation.
5. **Storyboard** — decide on-screen beats (appears, transforms, leaves) *before* code; one beat per idea.
6. **Scene spec → code** — map beats to mobjects, animations, timing, and camera moves.

**Guiding principle:** story before symbols, geometry before algebra, artifacts before side effects. Keep formulas sparse, captions staged (reveal one at a time), and each scene built around a single beat.

## Performance & Scaling Invariants

Full measured benchmarks, parallelization scripts, caching/sections, and troubleshooting live in [performance-and-troubleshooting.md](references/performance-and-troubleshooting.md). Key hard facts:

- **CPU-bound, not GPU-bound:** Cairo is a software rasterizer and ffmpeg encode is CPU; `--renderer=opengl` is fragile/deprecated GL-on-Metal on macOS and unsuitable for headless batch output. The lever is **CPU cores** (one process per scene).
- **2D vs 3D gap (measured M3 Pro, 1080p60 cold):** 2D renders faster than real-time (~0.7–0.9× playback, ~2 cores); **3D surfaces render ~11× slower than real-time and are single-threaded** (~200s for 18s playback). Startup is ~0.5s.
- **Parallelize locally first:** AST-enumerate scene classes and fan out via `xargs -P6` / GNU `parallel` / `make -j6`. For a single slow 3D scene, split time segments with `--from_animation_number` / `--to_animation_number`.
- **Gate before rendering:** AST-validate syntax + scene-class existence (`tools/validate_scene.py`) before spending minutes on a 3D render. Note: Manim CE has no codec CLI flag (`-c` is `--config_file` / background color context).
- **When Modal helps vs hurts:** Modal adds ~25–35s fixed overhead. It is **slower** for 30s 2D renders and a wash for ≤6 heavy/3D scenes on 6 perf cores. Offload to Modal only for **>6 heavy/3D scenes**, **4K (`-qk`)**, or **large batch/CI jobs**.

## Compact API Cheat Sheet

- **Scenes:** `Scene` (2D), `MovingCameraScene` (camera pan/zoom via `self.camera.frame.animate`), `ThreeDScene` (`ThreeDAxes`, `Surface`, `set_camera_orientation`, `begin_ambient_camera_rotation`), `VectorScene`, `ZoomedScene`.
- **Creation / Removal:** `Create`, `Write`, `FadeIn`, `FadeOut`, `Uncreate`.
- **Transform:** `Transform`, `ReplacementTransform`, `TransformMatchingTex`.
- **Motion / Style:** `obj.animate.shift(...)`, `.move_to(...)`, `.rotate(...)`, `.scale(...)`, `.set_color(...)`, `.set_opacity(...)`.
- **Focus:** `Indicate`, `Circumscribe`, `Flash`, `Wiggle`.
- **Dynamic bindings:** `add_updater(fn)` / `clear_updaters()`, `ValueTracker` + `DecimalNumber`, custom `TexTemplate` preambles, `self.next_section(...)` + `--save_sections`, `--flush_cache`.

## References & Local Assets

| Resource | Contents |
|---|---|
| [core-patterns-and-advanced.md](references/core-patterns-and-advanced.md) | Code examples for Mobjects, Animations, `MathTex`, `Axes`/plots, `MovingCameraScene`, `ThreeDScene`, highlighting, derivations, function transforms, vector fields, custom rate functions, updaters, `ValueTracker`, custom LaTeX templates |
| [templates-and-workflow.md](references/templates-and-workflow.md) | 4 complete starter templates (Pythagorean explainer, Bubble Sort, Function plot, 3D sphere), project layout, `manim.cfg`, scene selection, render flags, color palettes, external docs/community links |
| [performance-and-troubleshooting.md](references/performance-and-troubleshooting.md) | Caching, render sections, M3 Pro scaling benchmarks, local parallelization & AST gate, Modal breakeven rules, troubleshooting (LaTeX, performance, imports, FFmpeg) |
| `templates/` (`basic-scene.py`, `math-equation.py`, `graph-plot.py`, `3d-scene.py`) | Ready-to-copy Python scene files in this skill directory |
| `scripts/` (`check-tools.sh`, `render.sh`, `preview.sh`) & `examples/` | Local helper scripts and example overview |
