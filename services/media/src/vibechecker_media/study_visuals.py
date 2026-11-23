"""Trusted Manim templates for the visual track of a study video."""

from __future__ import annotations

import math
import textwrap
from pathlib import Path
from threading import Lock

from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Arrow,
    Axes,
    FadeIn,
    Line,
    MathTex,
    Rectangle,
    RoundedRectangle,
    Scene,
    Text,
    VGroup,
    VMobject,
    tempconfig,
)

from .generated_storyboard import Scene as StudyScene

_PAPER = "#FAF8F4"
_INK = "#171512"
_LILAC = "#C8BCF6"
_PURPLE = "#54409A"
_LIME = "#D8FF3E"
_FONT = "Noto Sans CJK HK"
_RENDER_LOCK = Lock()
_FUNCTIONS = {
    "linear": lambda x: x,
    "quadratic": lambda x: x * x,
    "sine": math.sin,
    "cosine": math.cos,
}
_TEX_SYMBOL = {
    "×": r"\times",
    "÷": r"\div",
    "−": "-",
    "±": r"\pm",
    "≈": r"\approx",
    "≤": r"\le",
    "≥": r"\ge",
    "π": r"\pi",
    "∞": r"\infty",
    "∑": r"\sum",
    "∫": r"\int",
    "α": r"\alpha",
    "β": r"\beta",
    "γ": r"\gamma",
    "δ": r"\delta",
    "θ": r"\theta",
    "λ": r"\lambda",
    "μ": r"\mu",
    "σ": r"\sigma",
    "φ": r"\phi",
    "ω": r"\omega",
    "²": "^{2}",
    "³": "^{3}",
}
_TEX_PLAIN = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,=+-*/()[]<>"
)


class VisualRenderError(Exception):
    """A render failure that carries no storyboard content."""


def _fit(obj, width, height):
    if obj.width > width:
        obj.scale_to_fit_width(width)
    if obj.height > height:
        obj.scale_to_fit_height(height)
    return obj


def _text(value, *, width=7.4, size=44, columns=24, color=_INK):
    normalized = " ".join(value.replace("\x00", "").split())
    lines = "\n".join(textwrap.wrap(normalized, width=columns))
    return _fit(Text(lines, font=_FONT, font_size=size, color=color), width, 3.9)


def _boxed(title, body):
    words = VGroup(_text(title, color=_PURPLE), _text(body, size=35)).arrange(DOWN, buff=0.27)
    _fit(words, 6.8, 4.5)
    card = RoundedRectangle(
        width=7.6,
        height=words.height + 0.9,
        corner_radius=0.22,
        color=_PURPLE,
        fill_color=_LILAC,
        fill_opacity=0.78,
    )
    return VGroup(card, words.move_to(card))


def _axes(visual):
    axes = Axes(
        x_range=[-visual.xExtent, visual.xExtent, visual.xExtent / 2],
        y_range=[-visual.yExtent, visual.yExtent, visual.yExtent / 2],
        x_length=6.35,
        y_length=4.25,
        axis_config={"color": _INK},
        tips=False,
    )
    x_label = _text(visual.xLabel, size=26).next_to(axes, DOWN, buff=0.3)
    y_label = _text(visual.yLabel, size=26).next_to(axes, UP, buff=0.3)
    return axes, VGroup(axes, x_label, y_label)


def _plot(visual):
    axes, group = _axes(visual)
    fn = _FUNCTIONS[visual.family]
    connected = []
    for i in range(241):
        x = visual.xExtent * (i - 120) / 120
        y = visual.scale * fn(x - visual.shift) + visual.offset
        if abs(y) <= visual.yExtent:
            connected.append(axes.c2p(x, y))
        else:
            if len(connected) >= 2:
                group.add(VMobject(color=_PURPLE, stroke_width=5).set_points_as_corners(connected))
            connected = []
    if len(connected) >= 2:
        group.add(VMobject(color=_PURPLE, stroke_width=5).set_points_as_corners(connected))
    return group


def _equation(expression):
    expression = expression.strip()
    if (
        expression
        and all(
            i and (expression[i - 1].isalnum() or expression[i - 1] in ")]")
            for i, char in enumerate(expression)
            if char in "²³"
        )
        and all(char in _TEX_PLAIN or char in _TEX_SYMBOL for char in expression)
    ):
        trusted = "".join(
            _TEX_SYMBOL[char] + " " if char in _TEX_SYMBOL else char for char in expression
        )
        return _fit(MathTex(trusted, color=_INK, font_size=61), 7.3, 4.2)
    return _text(expression, size=55, columns=20)


def _arrow(visual):
    start = _boxed(visual.source, " ").scale(0.34).move_to(LEFT * 2.65)
    end = _boxed(visual.destination, " ").scale(0.34).move_to(RIGHT * 2.65)
    arrow = Arrow(start.get_right(), end.get_left(), color=_PURPLE, buff=0.18)
    label = _text(visual.label, width=3.8, size=31).next_to(arrow, UP, buff=0.48)
    return VGroup(start, end, arrow, label)


def _number_line(visual):
    out = VGroup(Line(LEFT * 3.45, RIGHT * 3.45, color=_INK))
    for index in range(visual.ticks):
        x = 6.6 * index / (visual.ticks - 1) - 3.3
        position = RIGHT * x
        tick = Line(position + UP * 0.13, position + DOWN * 0.13, color=_PURPLE)
        value = visual.origin + index * visual.step
        label = _text(f"{value:.4g}", width=0.73, size=26).next_to(tick, DOWN, buff=0.16)
        out.add(tick, label)
    out.add(_text(visual.label, size=35).next_to(out, UP, buff=0.44))
    return out


def _bar_chart(visual):
    top = max(1, *(bar.value for bar in visual.bars))
    step = 6.8 / len(visual.bars)
    base = Line(LEFT * 3.4, RIGHT * 3.4, color=_INK)
    out = VGroup(base)
    for index, bar in enumerate(visual.bars):
        bottom = RIGHT * (step * (index + 0.5) - 3.4)
        height = bar.value / top * 3.65
        if height > 0:
            out.add(
                Rectangle(
                    width=step * 0.6,
                    height=height,
                    stroke_width=0,
                    fill_color=_LILAC if index % 2 == 0 else _PURPLE,
                    fill_opacity=1,
                ).move_to(bottom + UP * (height / 2))
            )
        out.add(
            _text(f"{bar.value:.4g}", width=step * 0.85, size=27).move_to(
                bottom + UP * (height + 0.27)
            )
        )
        out.add(
            _text(bar.label, width=step * 0.9, size=27, columns=10).next_to(bottom, DOWN, buff=0.23)
        )
    out.add(_text(visual.yLabel, size=32).next_to(out, UP, buff=0.34))
    return out


def _highlight(visual):
    term = _text(visual.term, width=6.25, size=51, color=_INK)
    stamp = RoundedRectangle(
        width=term.width + 0.55,
        height=term.height + 0.36,
        corner_radius=0.17,
        color=_LIME,
        fill_color=_LIME,
        fill_opacity=1,
    )
    lines = VGroup(
        _text(visual.before, size=32),
        VGroup(stamp, term.move_to(stamp)),
        _text(visual.after, size=32),
    )
    return lines.arrange(DOWN, buff=0.32)


def _visual(visual):
    match visual.type:
        case "axes":
            return _axes(visual)[1]
        case "functionPlot":
            return _plot(visual)
        case "equation":
            return _equation(visual.expression)
        case "labelledBox":
            return _boxed(visual.label, visual.body)
        case "arrow":
            return _arrow(visual)
        case "numberLine":
            return _number_line(visual)
        case "barChart":
            return _bar_chart(visual)
        case "highlight":
            return _highlight(visual)
        case "text":
            return _text(visual.text)
        case _:
            raise VisualRenderError("unsupported_visual")


def render_study_scene(scene: StudyScene, output_dir: Path, frames: int) -> Path:
    """Render the top 1080 × 960 panel into the caller's temporary directory."""
    if not 2 <= frames <= 2700:
        raise VisualRenderError("invalid_duration")

    class StudyScenePanel(Scene):
        def construct(self):
            graphic = _fit(_visual(scene.visual), 7.7, 6.5).move_to([0, 0, 0])
            seconds = frames / 30
            entrance = min(12, frames // 2) / 30
            self.play(FadeIn(graphic), run_time=entrance)
            self.wait(seconds - entrance)

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        with (
            _RENDER_LOCK,
            tempconfig(
                {
                    "media_dir": str(output_dir),
                    "output_file": "animation",
                    "format": "mp4",
                    "renderer": "cairo",
                    "pixel_width": 1080,
                    "pixel_height": 960,
                    "frame_width": 9,
                    "frame_height": 8,
                    "frame_rate": 30,
                    "background_color": _PAPER,
                    "preview": False,
                    "disable_caching": True,
                    "progress_bar": "none",
                    "verbosity": "CRITICAL",
                }
            ),
        ):
            panel = StudyScenePanel()
            panel.render()
            path = Path(panel.renderer.file_writer.movie_file_path)
    except Exception:  # noqa: BLE001 - Manim failures can carry rendered text.
        raise VisualRenderError("animation_failed") from None
    if not path.is_file() or not path.is_relative_to(output_dir):
        raise VisualRenderError("animation_failed")
    return path
