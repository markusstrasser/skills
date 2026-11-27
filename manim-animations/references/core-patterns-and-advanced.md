# Manim — Core Concepts, Common Animation Patterns, and Advanced Techniques

> Moved faithfully from `manim-animations/SKILL.md`. Consult when implementing mobjects, equations, plots, cameras, 3D scenes, derivations, vector fields, updaters, value trackers, or custom LaTeX templates.

## Core Concepts

### 1. Mobjects (Mathematical Objects)

Everything in Manim is a `Mobject`:

```python
from manim import *

class MobjectDemo(Scene):
    def construct(self):
        # Text
        title = Text("Mobjects")

        # Math equations (LaTeX)
        equation = MathTex(r"e^{i\pi} + 1 = 0")

        # Geometric shapes
        circle = Circle(radius=1, color=BLUE)
        square = Square(side_length=2, color=RED)

        # Position objects
        title.to_edge(UP)
        equation.next_to(title, DOWN)

        # Animate
        self.play(Write(title))
        self.play(Write(equation))
        self.play(Create(circle), Create(square))
        self.wait()
```

### 2. Animations

Manim provides rich animation primitives:

```python
class AnimationDemo(Scene):
    def construct(self):
        square = Square()

        # Creation animations
        self.play(Create(square))          # Draw shape
        self.play(FadeIn(square))          # Fade in
        self.play(Write(square))           # Write text/shape

        # Transformation animations
        self.play(Transform(square, Circle()))  # Morph
        self.play(ReplacementTransform(square, Circle()))  # Replace

        # Movement animations
        self.play(square.animate.shift(RIGHT * 2))
        self.play(square.animate.rotate(PI / 4))
        self.play(square.animate.scale(2))

        # Opacity and color
        self.play(square.animate.set_opacity(0.5))
        self.play(square.animate.set_color(RED))

        # Removal
        self.play(FadeOut(square))
        self.play(Uncreate(square))
```

### 3. Mathematical Expressions

Manim excels at mathematical typesetting using LaTeX:

```python
class MathDemo(Scene):
    def construct(self):
        # Simple equation
        eq1 = MathTex(r"f(x) = x^2")

        # Multi-line equations
        eq2 = MathTex(
            r"\int_0^\infty e^{-x^2} dx",
            r"=",
            r"\frac{\sqrt{\pi}}{2}"
        )

        # Color specific parts
        eq3 = MathTex(
            r"\nabla \times \mathbf{E}",
            r"= -\frac{\partial \mathbf{B}}{\partial t}"
        )
        eq3[0].set_color(BLUE)  # Color the curl
        eq3[1].set_color(RED)   # Color the derivative

        # Transforming equations
        self.play(Write(eq1))
        self.wait()
        self.play(TransformMatchingTex(eq1, eq2))
        self.wait()
```

### 4. Graphs and Plots

```python
class GraphDemo(Scene):
    def construct(self):
        # Create axes
        axes = Axes(
            x_range=[-3, 3, 1],
            y_range=[-3, 3, 1],
            x_length=6,
            y_length=6,
            axis_config={"include_tip": True}
        )

        # Add labels
        labels = axes.get_axis_labels(x_label="x", y_label="f(x)")

        # Plot function
        graph = axes.plot(lambda x: x**2, color=BLUE)
        graph_label = axes.get_graph_label(graph, label="x^2")

        # Animate
        self.play(Create(axes), Write(labels))
        self.play(Create(graph), Write(graph_label))
        self.wait()
```

### 5. Camera Movement

```python
class CameraDemo(MovingCameraScene):
    def construct(self):
        square = Square()

        self.play(Create(square))

        # Zoom in
        self.play(self.camera.frame.animate.scale(0.5))

        # Move camera
        self.play(self.camera.frame.animate.shift(RIGHT * 2))

        # Zoom out
        self.play(self.camera.frame.animate.scale(2))

        self.wait()
```

### 6. 3D Scenes

```python
class ThreeDDemo(ThreeDScene):
    def construct(self):
        # 3D axes
        axes = ThreeDAxes()

        # 3D surface
        surface = Surface(
            lambda u, v: axes.c2p(u, v, u**2 + v**2),
            u_range=[-2, 2],
            v_range=[-2, 2],
            resolution=(20, 20)
        )

        self.set_camera_orientation(phi=75 * DEGREES, theta=30 * DEGREES)
        self.play(Create(axes))
        self.play(Create(surface))

        # Rotate camera
        self.begin_ambient_camera_rotation(rate=0.2)
        self.wait(5)
        self.stop_ambient_camera_rotation()
```

## Common Animation Patterns

### Highlighting and Focus

```python
class HighlightDemo(Scene):
    def construct(self):
        equation = MathTex(r"a^2 + b^2 = c^2")

        # Indicate (temporary highlight)
        self.play(Indicate(equation[0]))  # Highlight a^2

        # Circumscribe (draw attention)
        self.play(Circumscribe(equation[4], color=RED))  # Circle c^2

        # Flash
        self.play(Flash(equation[2]))  # Flash the equals sign

        # Wiggle
        self.play(Wiggle(equation))
```

### Step-by-Step Derivations

```python
class DerivationDemo(Scene):
    def construct(self):
        steps = [
            MathTex(r"x^2 - 4 = 0"),
            MathTex(r"x^2 = 4"),
            MathTex(r"x = \pm 2")
        ]

        # Position all at same location
        for step in steps:
            step.move_to(ORIGIN)

        # Animate through steps
        self.play(Write(steps[0]))
        self.wait()

        for i in range(len(steps) - 1):
            self.play(TransformMatchingTex(steps[i], steps[i + 1]))
            self.wait()
```

### Function Transformations

```python
class TransformGraphDemo(Scene):
    def construct(self):
        axes = Axes(x_range=[-3, 3], y_range=[-3, 3])

        # Original function
        f1 = axes.plot(lambda x: x**2, color=BLUE)
        label1 = MathTex(r"f(x) = x^2").to_edge(UP)

        # Transformed function
        f2 = axes.plot(lambda x: -(x**2), color=RED)
        label2 = MathTex(r"f(x) = -x^2").to_edge(UP)

        self.play(Create(axes))
        self.play(Create(f1), Write(label1))
        self.wait()

        self.play(
            Transform(f1, f2),
            TransformMatchingTex(label1, label2)
        )
        self.wait()
```

### Vector Fields

```python
class VectorFieldDemo(Scene):
    def construct(self):
        # Define vector field function
        def field_func(pos):
            x, y = pos[:2]
            return np.array([y, -x, 0])

        # Create vector field
        field = ArrowVectorField(field_func)

        # Animate
        self.play(Create(field))
        self.wait()
```

## Advanced Techniques

### Custom Animations

```python
class CustomAnimationDemo(Scene):
    def construct(self):
        square = Square()

        # Custom rate function
        self.play(
            square.animate.shift(RIGHT * 3),
            rate_func=there_and_back,  # Goes right then back
            run_time=2
        )

        # Combine animations with different timings
        self.play(
            square.animate.rotate(PI),
            square.animate.set_color(RED),
            run_time=1.5
        )
```

### Updaters

```python
class UpdaterDemo(Scene):
    def construct(self):
        square = Square()
        label = Text("Square")

        # Label follows square
        label.add_updater(lambda m: m.next_to(square, UP))

        self.add(square, label)
        self.play(square.animate.shift(RIGHT * 3))
        self.play(square.animate.shift(UP * 2))

        label.clear_updaters()
```

### Value Trackers

```python
class ValueTrackerDemo(Scene):
    def construct(self):
        tracker = ValueTracker(0)

        # Create number that updates
        number = DecimalNumber(0)
        number.add_updater(lambda m: m.set_value(tracker.get_value()))

        # Create shape that scales with tracker
        circle = Circle()
        circle.add_updater(
            lambda m: m.set_width(2 * tracker.get_value() + 0.1)
        )

        self.add(number.to_edge(UP), circle)
        self.play(tracker.animate.set_value(3), run_time=3)
```

### LaTeX Templates

Customize LaTeX rendering:

```python
class CustomLatexDemo(Scene):
    def construct(self):
        # Use specific LaTeX packages
        myTemplate = TexTemplate()
        myTemplate.add_to_preamble(r"\usepackage{mathrsfs}")

        equation = MathTex(
            r"\mathscr{L}",
            tex_template=myTemplate
        )

        self.play(Write(equation))
```
