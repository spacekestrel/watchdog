# SPDX-License-Identifier: MPL-2.0
"""Scalable Watchdog artwork and time-based plots, painted locally by GTK."""

import math
import re
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_foreign("cairo")
from gi.repository import Gtk

import gui_office

AMBER = "#ffb356"
MINT = "#70efb0"


def rgb(code):
    return tuple(i / 255 for i in bytes.fromhex(code[1:]))


def flag(cc):
    if not cc or not re.fullmatch("[A-Z]{2}", cc):
        return "◎"
    return "".join(chr(ord(c) - 65 + 0x1F1E6) for c in cc)


class Portals(Gtk.DrawingArea):
    """Refresh the art only while Overview is visible. Network data arrives with normal polls."""

    def __init__(self):
        super().__init__(hexpand=True)
        self.visual = None
        self.selection = None
        self.changed_at = None
        self.recovering = False
        self.start = self.state_since = time.monotonic()
        self.frame = 0
        self.tick = None
        self.set_draw_func(self.draw_portals)
        self.set_tooltip_text(
            "Violet moves right for downloads. Orchid moves left for uploads. "
            "More blocks mean higher traffic on the current route."
        )
        self.connect("map", self.sync_motion)
        self.connect("unmap", self.sync_motion)

    def sync_motion(self, *_):
        animate = (
            self.visual is not None
            and (
                self.visual["online"]
                or (
                    self.visual["mode"] != "Professional"
                    and self.visual["state"] in ("lost", "checking")
                )
            )
            and self.get_mapped()
            and self.get_settings().get_property("gtk-enable-animations")
        )
        if animate and self.tick is None:
            self.tick = self.add_tick_callback(self.advance)
        elif not animate and self.tick is not None:
            self.remove_tick_callback(self.tick)
            self.tick = None
            self.frame = 0
            self.changed_at = None

    def advance(self, widget, clock):
        frame = int((time.monotonic() - self.start) * gui_office.FPS)
        if frame != self.frame:
            self.frame = frame
            self.queue_draw()
        return True

    def update(self, visual, selection):
        now = time.monotonic()
        if not visual or not self.visual or visual["state"] != self.visual["state"]:
            self.state_since = now
        self.visual = visual
        self.sync_motion()
        if not visual or visual["state"] == "stopped":
            self.selection = None
            self.recovering = False
            self.changed_at = None
        elif visual["lost"]:
            self.recovering = True
            self.changed_at = None
        elif visual["online"] and visual["state"] != "checking":
            switched = (
                self.selection is not None and selection is not None and selection != self.selection
            )
            if (switched or self.recovering) and self.tick:
                self.changed_at = now
            self.selection = selection
            self.recovering = False
        self.queue_draw()

    def draw_portals(self, widget, cr, width, height):
        if self.visual and width > 0 and height > 0:
            now = time.monotonic()
            age = int((now - self.state_since) * gui_office.FPS) if self.tick else 0
            change = gui_office.SHADE_TIME
            if self.changed_at is not None and self.tick:
                change = int((now - self.changed_at) * gui_office.FPS)
                if change >= gui_office.SHADE_TIME:
                    self.changed_at = None
            gui_office.render(
                cr,
                width,
                height,
                **self.visual,
                frame=self.frame,
                change=change,
                age=age,
                moving=bool(self.tick),
            )


class Plot(Gtk.DrawingArea):
    def __init__(self, cols):
        super().__init__(hexpand=True, vexpand=True, content_height=90)
        self.cols = cols
        self.samples = []
        self.set_draw_func(self.draw)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self.tooltip)

    def update(self, rows, gap):
        self.samples = rows
        self.gap = gap
        if rows:
            self.start, self.end = rows[0][0], rows[-1][0]
        self.queue_draw()

    def tooltip(self, widget, x, y, keyboard, tip):
        if not self.samples:
            return False
        import console2

        t = self.start + (self.end - self.start) * x / max(self.get_width(), 1)
        row = min(self.samples, key=lambda r: abs(t - r[0]))
        if abs(row[0] - t) > self.gap:
            return False
        label = (
            (f"{row[1]} ms" if row[1] is not None else "No reading")
            if len(row) == 2
            else (f"↓ {console2.size(row[1])}/s   ↑ {console2.size(row[2])}/s")
        )
        tip.set_text(time.strftime("%H:%M:%S", time.localtime(row[0])) + "     " + label)
        return True

    def draw(self, area, cr, w, h):
        cr.set_source_rgba(1, 0.75, 0.9, 0.20)
        cr.set_line_width(1)
        cr.set_dash([4, 3])
        for i in (0.12, 0.44, 0.76):
            cr.move_to(0, round(h * i) + 0.5)
            cr.line_to(w, round(h * i) + 0.5)
        cr.stroke()
        cr.set_dash([])
        if not self.samples:
            return
        top = max([1] + [val for row in self.samples for val in row[1:] if val is not None])

        def segment(points, color):
            if not points:
                return
            cr.set_source_rgb(*rgb(color))
            if len(points) == 1:
                cr.arc(*points[0], 3, 0, math.tau)
                cr.fill()
                return
            cr.move_to(*points[0])
            for point in points[1:]:
                cr.line_to(*point)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.set_line_width(2.6)
            cr.stroke_preserve()
            cr.line_to(points[-1][0], h)
            cr.line_to(points[0][0], h)
            gradient = cairo.LinearGradient(0, min(p[1] for p in points) - 1, 0, h)
            gradient.add_color_stop_rgba(0, *rgb(color), 0.54)
            gradient.add_color_stop_rgba(1, *rgb(color), 0.035)
            cr.set_source(gradient)
            cr.fill()

        for i, color in enumerate(self.cols, 1):
            points = []
            prev = self.start
            for row in self.samples:
                stamp, value = row[0], row[i]
                if value is None or stamp - prev > self.gap:
                    segment(points, color)
                    points = []
                if value is not None:
                    x = 2 + (w - 4) * (stamp - self.start) / max(1, self.end - self.start)
                    points.append((x, h - 5 - (h - 12) * value / top))
                prev = stamp
            segment(points, color)


def signal(ms, ok):
    def paint(widget, cr, w, h):
        if ms is None:
            return
        for i in range(4):
            high = ok and i < sum(ms < t for t in (math.inf, 1000, 500, 200))
            cr.set_source_rgba(*rgb(MINT if high else "#ad89a0"), 1 if high else 0.5)
            cr.rectangle(5 * i, h - 4 - i * 4, 3, 4 + i * 4)
            cr.fill()

    view = Gtk.DrawingArea(content_width=18, content_height=16, valign=Gtk.Align.CENTER)
    view.set_draw_func(paint)
    return view
