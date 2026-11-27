# Manim — Performance Optimization, Scaling, and Troubleshooting

> Moved faithfully from `manim-animations/SKILL.md`. Consult when optimizing render speed, parallelizing across CPU cores, deciding whether to offload to Modal, or debugging LaTeX/FFmpeg/import issues.

## Performance Optimization

### Caching

Manim caches rendered objects to speed up iterations:

```python
class CachedDemo(Scene):
    def construct(self):
        # Complex object that's slow to render
        complex_tex = MathTex(
            r"\int_0^\infty \frac{\sin(x)}{x} dx = \frac{\pi}{2}"
        )
        # Manim automatically caches this between runs

        self.play(Write(complex_tex))
```

Clear cache when needed:
```bash
# Clear all cached files
manim --flush_cache myfile.py MyScene
```

### Render Sections

Use sections for faster iteration on specific parts:

```python
class SectionDemo(Scene):
    def construct(self):
        # Section 1
        self.next_section("Introduction")
        title = Text("Introduction")
        self.play(Write(title))

        # Section 2
        self.next_section("Main Content", skip_animations=False)
        content = Text("Main content here")
        self.play(Write(content))

        # Section 3
        self.next_section("Conclusion")
        conclusion = Text("Conclusion")
        self.play(Write(conclusion))
```

Render only specific sections:
```bash
manim --save_sections myfile.py MyScene
```

### Rendering at Scale: CPU, Parallelism, and Modal

**Manim is CPU-bound, not GPU-bound.** The default Cairo renderer is a software
rasterizer; ffmpeg encode is also CPU. There is no Metal backend, and the OpenGL
renderer (`--renderer=opengl`) is for interactive preview, not headless batch
output — on macOS it is deprecated GL-on-Metal and fragile. A discrete/integrated
GPU does essentially nothing for normal renders. The lever is **CPU cores**, used
as one process per scene.

**Measured anchors** (Apple M3 Pro, 6 perf + 6 eff cores, 1080p60, cold,
`--disable_caching`, manim 0.19; benchmark 2026-05-30):

| Scene type | render | playback | ratio | threading |
|---|---|---|---|---|
| 2D light | ~4s | 4.0s | ~0.9× | uses ~2 cores |
| 2D, 10 animations | ~7–10s | 14.8s | ~0.7× | uses ~2 cores |
| **3D surface, 16 animations** | **~195–211s** | 18.4s | **~11×** | single-threaded |

Process startup (`import manim`) is ~0.5s — negligible. The headline: **2D scenes
render faster than real-time; a 3D scene renders ~11× slower than real-time and is
single-threaded.** 3D is where time goes.

**Parallelize across cores locally first.** Render scenes as independent processes
(one manim invocation per scene), fanned out across cores. Enumerate the scene
classes per file (parse the AST, don't execute), then drive them through
`xargs -P` / GNU `parallel`:

```bash
# Pseudocode: for each (file, scene) pair, render concurrently
for f in *.py; do
  for s in $(python list_scene_classes.py "$f"); do printf '%s\t%s\n' "$f" "$s"; done
done | xargs -P6 -L1 sh -c 'manim -qh "$0" "$1"'
```

(See the `manimations` project's `tools/render_all.sh` + `make render-all` for a
working implementation of exactly this.) For a single slow 3D scene, split it into
time segments (`--from_animation_number` / `--to_animation_number`) and render the
segments in parallel — the only way to parallelize *within* one scene.

**Gate before you render.** A 3D render can cost minutes; don't spend it on a
script that won't parse or whose scene class doesn't exist. AST-validate first
(parse + scene-class-exists, no execution) and only render on success — the
`manimations` project's `tools/validate_scene.py` does this and `make render`
depends on it. Note: Manim CE has **no** video-codec CLI flag (`-c` is
`--config_file`), and the ffmpeg encode is a small fraction of render time anyway,
so there's no hardware-encode win worth chasing.

**Modal (cloud) — when it actually helps.** Manim renders fan out cleanly (one
container per scene, baked image with cairo/ffmpeg/TeX, `min_containers=0`).
But Modal adds ~25–35s of fixed overhead (container boot + script upload +
download partials + concat) that does not shrink. Net verdict from the measured
numbers above:

- **30s 1080p, 2D:** local serial ~28s, local parallel ~10s, Modal ~30s+.
  Modal is *slower* — do not use it.
- **30s 1080p, ≤6 heavy/3D scenes:** local 6-core parallel ≈ Modal (a wash);
  6 perf cores cover one wave.
- **Modal wins (~1.5–4×) only when:** >6 heavy/3D scenes (local serializes past
  core count), 4K (`-qk`, render ×4 makes overhead negligible), or batch jobs
  (many videos at once / CI offload / avoiding a local TeX install).

Rule of thumb: **render locally with `make -j6` unless you're doing 4K-heavy, many
heavy scenes, or large batches.** The cloud is a net loss at single-explainer scale.

## Troubleshooting

### LaTeX Errors

```bash
# Check LaTeX installation
which latex
pdflatex --version

# Test LaTeX rendering
manim -pql test.py LatexTest --tex_template <template>

# View LaTeX logs
# Check media/Tex/*.log files
```

### Performance Issues

```bash
# Use lower quality for testing
manim -ql myfile.py MyScene

# Disable preview window
manim -q myfile.py MyScene  # No -p flag

# Render at lower framerate
manim --frame_rate 15 myfile.py MyScene
```

### Import Errors

```bash
# Verify Manim installation
python -c "import manim; print(manim.__version__)"

# Reinstall if needed
uv sync --reinstall-package manim
```

### FFmpeg Issues

```bash
# Check FFmpeg
which ffmpeg
ffmpeg -version

# Reinstall if needed (macOS)
brew reinstall ffmpeg
```
