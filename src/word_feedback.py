"""Cancellable native presentation of already-committed Classic word scores.

This module never changes a game's words, score, usage counters, or persistence.
Native implicit tweens do the travel/fade; the Python task only advances phases.
"""
from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass
from typing import Callable

import flet as ft
import flet.canvas as cv

POINT = "#f5aad6"
MARKER = "#fff3b6"
MOTION_SPEED = 3  # Intentional visual timing only; native frame/layout guards stay intact.
FADE_MS = round(1050 / MOTION_SPEED)
MOUNT_SECONDS = .016
# Current three-tile/three-column sequence (for example FOX), including mounts.
LETTER_PHASE_SECONDS = 3 * (MOUNT_SECONDS + .680 / MOTION_SPEED)
COMBINE_PHASE_SECONDS = 3 * (MOUNT_SECONDS + .220 / MOTION_SPEED)


@dataclass(frozen=True)
class AcceptedWord:
    word: str
    path: tuple[tuple[int, int], ...]
    before_usage: dict[tuple[int, int], int]
    before_points: int
    points: int


def arrow_polygon(a, b, tile_width):
    """Study geometry: original endpoints; wider shafts, not longer arrows."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    distance = math.hypot(dx, dy)
    if not distance:
        return []
    shrink = tile_width * .46 / max(abs(dx), abs(dy))
    x1, y1 = a[0] + dx * shrink, a[1] + dy * shrink
    x2, y2 = b[0] - dx * shrink, b[1] - dy * shrink
    length = math.hypot(x2 - x1, y2 - y1)
    u, v = dx / distance, dy / distance
    diagonal = dx != 0 and dy != 0
    shaft = tile_width * (.16 if diagonal else 1 / 3)
    head = tile_width * (.24 if diagonal else .45)
    neck = length - min(7.5, length * .6)
    return [(x1 + u * along - v * across, y1 + v * along + u * across)
            for along, across in ((0, -shaft / 2), (neck, -shaft / 2),
                                  (neck, -head / 2), (length, 0),
                                  (neck, head / 2), (neck, shaft / 2),
                                  (0, shaft / 2))]


def polygon(points, color=MARKER):
    return cv.Path([cv.Path.MoveTo(*points[0]),
                    *[cv.Path.LineTo(*p) for p in points[1:]], cv.Path.Close()],
                   paint=ft.Paint(color=color, style=ft.PaintingStyle.FILL))


class WordFeedback:
    """A page-scoped, interaction-transparent overlay; no detached tile references."""

    def __init__(self, page, *, enabled: Callable, render: Callable,
                 show_points: Callable, reconcile: Callable, tile_width: Callable,
                 padding_top: Callable, publish: Callable | None = None):
        self.page, self.enabled, self.render = page, enabled, render
        self.publish = publish or (lambda **kwargs: page.update())
        self.show_points, self.reconcile = show_points, reconcile
        self.tile_width, self.padding_top = tile_width, padding_top
        self.generation = 0
        self.active = False
        self.phase = "idle"
        self.sizes = {}
        self.visited = []
        self.columns = [0] * 4
        self.source = None
        self.task = None
        self._clock = time.monotonic
        self._deadline = None
        self.marks = cv.Canvas(left=0, top=0, right=0, bottom=0,
                               on_resize=self.measure("overlay"),
                               animate_opacity=ft.Animation(FADE_MS, ft.AnimationCurve.EASE_OUT))
        self.edge = cv.Canvas(left=0, top=0, right=0, bottom=0,
                              opacity=0, animate_opacity=ft.Animation(round(330 / MOTION_SPEED), ft.AnimationCurve.EASE_OUT))
        self.sprite = ft.Container(width=4, height=4, border_radius=2,
                                   bgcolor=POINT, left=0, top=0, visible=False)
        self.tallies = [ft.Container(
            ft.Text("", color=POINT, size=13, weight=ft.FontWeight.BOLD,
                    font_family="headersfont", text_align=ft.TextAlign.CENTER),
            width=48, height=22, alignment=ft.Alignment.CENTER,
            left=0, top=0, visible=False) for _ in range(4)]
        self.total = ft.Container(
            ft.Text("", size=14, weight=ft.FontWeight.BOLD, color="#29243a",
                    font_family="headersfont", text_align=ft.TextAlign.CENTER,
                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            width=130, height=24, bgcolor="#f1b7d9", border_radius=8,
            alignment=ft.Alignment.CENTER, left=0, top=0, visible=False)
        self.layer = ft.TransparentPointer(
            ft.Stack([self.marks, self.edge, *self.tallies, self.total, self.sprite],
                     clip_behavior=ft.ClipBehavior.NONE),
            left=0, top=0, right=0, bottom=0)

    def measure(self, name):
        def changed(e):
            size = (float(e.width), float(e.height))
            old = self.sizes.get(name)
            self.sizes[name] = size
            # The top-aligned board does not move when the adjacent thermometer
            # reports a transient height during submission/settings reconciliation.
            geometry_changed = old != size and (name != "grid_container" or old is None or old[0] != size[0])
            if self.active and self.phase != "queued" and geometry_changed:
                self.cancel()
        return changed

    def geometry(self):
        required = ("overlay", "header", "score", "controls", "grid_container", "grid")
        if not all(name in self.sizes for name in required):
            return None  # An unmeasured surface must never hold up acceptance/input.
        width, height = self.sizes["overlay"]
        grid_container_w, grid_container_h = self.sizes["grid_container"]
        grid_w, grid_h = self.sizes["grid"]
        tile = self.tile_width()
        if width <= 0 or height <= 0 or tile <= 0 or width > height:
            return None  # Android is portrait; preserve the existing alternate layout.
        score_y = self.sizes["header"][1] + 10
        grid_y = score_y + self.sizes["score"][1] + 10 + self.sizes["controls"][1] + 10
        pad = self.padding_top()
        grid_y += pad
        # Row: expanding grid,10px gap,25px thermometer,15px right padding.
        grid_x = (width - grid_container_w) / 2 + (grid_container_w - 15 - grid_w - 35) / 2
        left = grid_x + (grid_w - (4 * tile + 15)) / 2
        return {"left": left, "top": grid_y, "tile": tile,
                "score": (width / 2, score_y + 46), "total": (width / 2, grid_y - 12)}

    def cancel(self, refresh=True):
        was_active = self.active
        self.generation += 1
        self.active = False
        self._deadline = None
        self.phase = "idle"
        self.visited = []
        self.columns = [0] * 4
        self.source = None
        self.marks.animate_opacity = None
        self.marks.opacity = 1
        self.marks.shapes = []
        self.edge.animate_opacity = None
        self.edge.opacity = 0
        self.edge.shapes = []
        self.sprite.visible = self.total.visible = False
        for tally in self.tallies:
            tally.visible = False
        self.reconcile()  # Reconcile actual score even when refresh is deferred.
        if was_active and refresh:
            self.render(set(), None, True, 120)
            self.publish(board=True, score=True)
        return was_active

    def prepare(self, before_points):
        """Hold the HUD before acceptance refreshes, without delaying the real score/save."""
        self.cancel(refresh=False)
        if not self.enabled() or self.geometry() is None:
            return False
        self.show_points(before_points)
        return True

    def start(self, jobs):
        if not jobs:
            self.cancel(refresh=False)
            return False
        if not self.prepare(jobs[0].before_points):
            return False
        self.active = True
        self.phase = "queued"
        token = self.generation
        self.task = self.page.run_task(self._play, tuple(jobs), token)
        return True

    def _live(self, token):
        if token != self.generation or not self.active:
            raise asyncio.CancelledError
        if not self.enabled():
            self.cancel()
            raise asyncio.CancelledError

    async def _pause(self, seconds, token, *, guard=False):
        self._live(token)
        delay = seconds
        if self._deadline is not None:
            self._deadline += seconds
            delay = max(0, self._deadline - self._clock())
        # Native mount/tween arming still needs a real frame even when behind.
        if guard:
            delay = max(seconds, delay)
        await asyncio.sleep(delay)
        self._live(token)

    def _duration(self, seconds):
        """Native travel ends on the same deadline as its Python phase."""
        return seconds if self._deadline is None else max(0, self._deadline + seconds - self._clock())

    @staticmethod
    def _center(pos, geo):
        row, col = pos
        return (geo["left"] + col * (geo["tile"] + 5) + geo["tile"] / 2,
                geo["top"] + row * (geo["tile"] + 5) + geo["tile"] / 2)

    def _marker_color(self):
        # Keep the approved pale marks in dark mode; use the same purple family
        # in light mode so the short, broad arrows remain visible in the gutters.
        return MARKER if getattr(self.page, 'theme_mode', ft.ThemeMode.DARK) == ft.ThemeMode.DARK else "#493146"

    def _path(self, path, geo):
        shapes = []
        first = self._center(path[0], geo)
        cx, cy = first[0] - geo["tile"] / 2 + 12, first[1] - geo["tile"] / 2 + 13
        star = [(cx + math.cos(-math.pi / 2 + k * math.pi / 5) * (3.4 if k % 2 else 7.5),
                 cy + math.sin(-math.pi / 2 + k * math.pi / 5) * (3.4 if k % 2 else 7.5))
                for k in range(10)]
        shapes.append(polygon(star, self._marker_color()))
        for a, b in zip(path, path[1:]):
            shapes.append(polygon(arrow_polygon(self._center(a, geo), self._center(b, geo), geo["tile"]), self._marker_color()))
        return shapes

    async def _move(self, control, points, duration, token):
        self._live(token)
        control.animate_position = None
        control.left, control.top = points[0][0] - control.width / 2, points[0][1] - control.height / 2
        control.visible = True
        self.publish()
        await self._pause(MOUNT_SECONDS, token, guard=True)  # Mount before the native tween.
        lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
        total = sum(lengths)
        for target, length in zip(points[1:], lengths):
            seconds = duration * length / total if total else duration
            control.animate_position = ft.Animation(round(self._duration(seconds) * 1000), ft.AnimationCurve.EASE_OUT)
            control.left, control.top = target[0] - control.width / 2, target[1] - control.height / 2
            self.publish()
            await self._pause(seconds, token)
        control.visible = False  # The caller publishes arrival and its tally/HUD together.

    async def _play(self, jobs, token):
        try:
            # Submission also reconciles layout. Let its native size events settle
            # off the input path before taking this presentation's coordinates.
            await self._pause(.120, token)
            for job_index, job in enumerate(jobs):
                self._live(token)
                geo = self.geometry()
                if geo is None:
                    self.cancel()
                    return
                # Valid solver paths encode one scoring token per tile, including '*'.
                # Never invent a multiplier if an unexpected path cannot explain the score.
                if not job.path or len(job.path) != job.points:
                    self.cancel()
                    return
                self._deadline = self._clock()
                # Divide fixed phase budgets, not fixed per-letter/per-column delays.
                letter_motion = max(0, LETTER_PHASE_SECONDS / len(job.path) - MOUNT_SECONDS)
                charge = letter_motion * .280 / .680
                flight = letter_motion * .330 / .680
                gap = letter_motion * .070 / .680
                combine = max(0, COMBINE_PHASE_SECONDS / len({c for r, c in job.path}) - MOUNT_SECONDS)
                self.visited = []
                self.columns = [0] * 4
                self.phase = "letters"
                self.marks.animate_opacity = None
                self.marks.opacity = 1
                self.marks.shapes = []
                if job_index:
                    self.show_points(job.before_points)
                usage = dict(job.before_usage)
                for index, pos in enumerate(job.path):
                    self._live(token)
                    self.visited.append(pos)
                    usage[pos] = job.before_usage.get(pos, 0) + 1
                    self.render(set(self.visited), usage, True, 120)
                    self.marks.shapes = self._path(self.visited, geo)
                    if index == len(job.path) - 1:
                        x, y = self._center(pos, geo)
                        self.marks.shapes.append(cv.Circle(x + geo["tile"] / 2 - 11,
                                                          y + geo["tile"] / 2 - 11, 4.5,
                                                          paint=ft.Paint(color=self._marker_color())))
                    x, y = self._center(pos, geo)
                    right = x + geo["tile"] / 2
                    self.source = pos
                    # Arm the native fade while fully charged, before departure.
                    self.edge.animate_opacity = ft.Animation(round((MOUNT_SECONDS + flight) * 1000), ft.AnimationCurve.EASE_OUT)
                    self.edge.opacity = 1
                    self.edge.shapes = [cv.Line(right, y - geo["tile"] * .32,
                                                right, y + geo["tile"] * .32,
                                                paint=ft.Paint(color=ft.Colors.with_opacity(alpha, POINT),
                                                               stroke_width=stroke))
                                        for alpha, stroke in ((.15, 7), (.45, 3), (1, 1.5))]
                    self.publish(board=True)
                    await self._pause(charge, token)
                    self.phase = "flight"
                    self.edge.animate_opacity = ft.Animation(round((MOUNT_SECONDS + flight) * 1000), ft.AnimationCurve.EASE_OUT)
                    self.edge.opacity = 0
                    col = pos[1]
                    target = self._center((0, col), geo)[0], geo["top"] - 12
                    await self._move(self.sprite, [(right - 6, y), (right + 2.5, y),
                                                  (right + 2.5, target[1]), target], flight, token)
                    self.edge.shapes = []
                    self.source = None
                    self.columns[col] += 1
                    tally = self.tallies[col]
                    tally.content.value = f"+{self.columns[col]}"
                    tally.left, tally.top = target[0] - tally.width / 2, target[1] - tally.height / 2
                    tally.visible = True
                    self.phase = "letters"
                    self.publish()
                    await self._pause(gap, token)
                self.phase = "combine"
                for col, value in enumerate(self.columns):
                    if not value:
                        continue
                    self.tallies[col].visible = False
                    self.total.width = 48
                    self.total.content.value = f"+{value}"
                    source = self._center((0, col), geo)[0], geo["top"] - 12
                    await self._move(self.total, [source, geo["total"]], combine, token)
                self.total.width = 130
                self.total.content.value = f"{job.word.replace('*', 'qu').upper()} +{job.points}"
                self.total.animate_position = None
                self.total.left, self.total.top = geo["total"][0] - self.total.width / 2, geo["total"][1] - self.total.height / 2
                self.total.visible = True
                self.publish()
                await self._pause(.180 / MOTION_SPEED, token)
                self.phase = "score"
                await self._move(self.total, [geo["total"], geo["score"]], .300 / MOTION_SPEED, token)
                self.show_points(job.before_points + job.points)
                self.publish(score=True)
                await self._pause(.380 / MOTION_SPEED, token)
                self.phase = "fading"
                self.columns = [0] * 4
                # Changing from a plain Container to AnimatedContainer at the same
                # instant as its colour resets the tween. Mount the tween first.
                self.marks.animate_opacity = ft.Animation(FADE_MS, ft.AnimationCurve.EASE_OUT)
                self.render(set(self.visited), usage, False, FADE_MS)
                self.publish(board=True)
                await self._pause(.032, token, guard=True)
                # Finish the native fade inside the same fixed word deadline.
                fade_ms = min(FADE_MS, max(0, round((self._duration(1.100 / MOTION_SPEED) - .050 / MOTION_SPEED) * 1000)))
                self.marks.animate_opacity = ft.Animation(fade_ms, ft.AnimationCurve.EASE_OUT)
                self.marks.opacity = 0
                self.render(set(), usage, False, fade_ms)
                self.publish(board=True)
                await self._pause(1.100 / MOTION_SPEED, token)
            self._live(token)
            self.cancel()
        except asyncio.CancelledError:
            # Cancellation owns cleanup. An old generation must never touch the new one.
            return
        except Exception:
            if token == self.generation:
                self.cancel()
            raise
