# SPDX-License-Identifier: MPL-2.0
"""Watchdog's terminal views. Coordinates are display cells, including wide glyphs."""

import datetime
import functools
import os
import re
import statistics
import time
import unicodedata

import console2 as ui

# Both palettes leave the background and ordinary text to the terminal.
TEXT, STRONG, FAINT, GOOD, WARN, ERROR, GOLD, KEY, READY, RULE, BORDER, SHADE = range(12)
GOLD_FILL, MINT_FILL = 12, 13
STYLE = ("\033[0m", "\033[0;1m", "\033[0;2m", "\033[0;32m", "\033[0;33m", "\033[0;31m")


def foreground(color, bold=False):
    r, g, b = bytes.fromhex(color)
    return f"\033[0;{'1;' if bold else ''}38;2;{r};{g};{b}m"


def amber_palette(light):
    # FAINT through MINT_FILL. Charts use a quieter fill below the live edge.
    colors = (
        (
            "705567",
            "08694c",
            "995000",
            "a92128",
            "924900",
            "924900",
            "19725b",
            "b995aa",
            "aa673b",
            "ae9fa6",
            "e6bc89",
            "93d6c1",
        )
        if light
        else (
            "bda4b4",
            "75e6b4",
            "ffbb6c",
            "ff907c",
            "ffbb6c",
            "ffbb6c",
            "52b996",
            "815269",
            "bb795b",
            "76536a",
            "955532",
            "287663",
        )
    )
    return STYLE[:2] + tuple(
        foreground(color, i in (GOLD, GOOD)) for i, color in enumerate(colors, 2)
    )


AMBER = amber_palette(False)
AMBER_LIGHT = amber_palette(True)
TABS = ("Overview", "Servers", "History", "Settings")
PAGE_WIDTHS = (66, 110, 96, 88)
TEXT_WIDTH = 82
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FLAG = re.compile("[🇦-🇿]{2} *")


def spin():
    return SPIN[int(time.monotonic() * 9) % len(SPIN)]


@functools.lru_cache(maxsize=2048)
def width(c):
    if unicodedata.combining(c) or c in "\ufe0f\ufe0e":
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def length(text):
    return sum(map(width, text))


def flag_code(match):
    return "".join(chr(ord(ch) - 0x1F1E6 + 65) for ch in match[0][:2]) + " "


def clean(text):
    # GNOME's VTE prints missing glyphs for pairs of regional indicators.
    # Preserve real flags in terminals with native support.
    text = str(text)
    supports_flags = os.getenv("TERM_PROGRAM", "").lower() in (
        "wezterm",
        "iterm.app",
        "ghostty",
        "vscode",
    ) or os.getenv("KITTY_WINDOW_ID")
    if os.getenv("VTE_VERSION") or not supports_flags:
        text = FLAG.sub(flag_code, text).replace("🏳️", "◇").replace("🏳", "◇").replace("🏴", "◇")
    return "".join(c if c.isprintable() else " " for c in text)


def fit(text, n):
    if n <= 0:
        return ""
    text = clean(text)
    if length(text) <= n:
        return text
    left = n - 1
    for i, c in enumerate(text):
        left -= width(c)
        if left < 0:
            return text[:i] + "…"
    return text


def wrap_lines(lines, w):
    """Wrap messages at word boundaries, respecting terminal cell widths."""
    result = []
    for raw in lines:
        text = clean(raw).rstrip()
        if length(text) > w:
            text = text.lstrip()
        while length(text) > w:
            used = 0
            i = 0
            for ch in text:
                used += width(ch)
                if used > w:
                    break
                i += 1
            space = text.rfind(" ", 0, i + 1)
            split = space if space > 0 else i
            result.append(text[:split].rstrip())
            text = text[split:].lstrip()
        result.append(text)
    return result


def text_lines(body, columns):
    return wrap_lines(body, max(2, min(columns, TEXT_WIDTH) - 4))


class Canvas:
    """Only changed lines are written. Trailing spaces erase longer previous lines."""

    def __init__(self, w, h, *, amber=False):
        self.w, self.h = w, h
        self.amber = amber
        self.palette = STYLE
        if amber:
            light = os.getenv("COLORFGBG", "").split(";")[-1] in ("7", "15")
            self.palette = AMBER_LIGHT if light else AMBER
        self.focus = GOLD if amber else STRONG
        self.cells = [[(" ", TEXT)] * w for _ in range(h)]

    def put(self, x, y, text, style=TEXT, n=None):
        if not (0 <= y < self.h and 0 <= x < self.w):
            return
        row = self.cells[y]
        for c in fit(text, min(self.w - x, n if n is not None else self.w)):
            span = width(c)
            if not span:
                if x and row[x - 1][0]:
                    old = row[x - 1]
                    row[x - 1] = (old[0] + c, old[1])
                continue
            if row[x][0] == "" and x:
                row[x - 1] = (" ", TEXT)
            if x + span < self.w and row[x + span][0] == "":
                row[x + span] = (" ", TEXT)
            row[x] = (c, style)
            if span == 2:
                row[x + 1] = ("", style)
            x += span

    def right(self, x, y, text, style=TEXT, n=None):
        txt = fit(text, n if n is not None else x)
        self.put(x - length(txt), y, txt, style)

    def rule(self, y):
        self.put(2, y, "─" * (self.w - 4), RULE if self.amber else FAINT)

    def plain(self):
        return [s.rstrip() for s in self.lines(False)]

    def lines(self, color):
        if not color:
            return ["".join(c for c, _ in row) for row in self.cells]
        out = []
        for row in self.cells:
            buf = [STYLE[TEXT]]
            style = TEXT
            for c, new in row:
                if not c:
                    continue
                if c != " " and style != new:
                    buf.append(self.palette[new])
                    style = new
                buf.append(c)
            if style != TEXT:
                buf.append(STYLE[TEXT])
            out.append("".join(buf))
        return out


def draw_lines(lines, old):
    return "".join(
        f"\033[{i + 1};1H{line}" for i, line in enumerate(lines) if i >= len(old) or old[i] != line
    )


def plot(c, x, y, w, h, points, *, relative=False, style=TEXT, fill=None):
    """Dots mark missing readings. A short stroke represents a measured zero."""
    values = points[-w:]
    samples = [v for v in values if v is not None]
    # Keep steady latency near the bottom and leave space for spikes.
    # Traffic always has a zero baseline.
    low = min(samples, default=0) if relative else 0
    baseline = low * 0.9
    span = max(1, low * 0.5, max(samples, default=0) - baseline)
    for i in range(w):
        j = i + len(values) - w
        val = values[j] if j >= 0 else None
        if val is None:
            c.put(x + i, y + h - 1, "·", FAINT)
            continue
        level = max(1, round((val - baseline) / span * 8 * h))
        for r in range(h):
            units = min(8, level - 8 * r)
            if units <= 0:
                break
            tone = fill if fill is not None and level > 8 * (r + 1) else style
            c.put(x + i, y + h - 1 - r, "▁▂▃▄▅▆▇█"[units - 1], tone)


def keys(c, y, items, *, margin=2, spread=False):
    """Keep the primary controls in one bracketed row, including narrow windows."""
    items = list(items)

    def needed():
        return sum(length(hot) + length(label) + 4 for hot, label in items) - 1

    while len(items) > 1 and needed() > c.w:
        if items[-1][0] == "Q" and len(items) > 2:
            items.pop(-2)
        else:
            items.pop()
    x = min(margin, max(0, (c.w - needed()) // 2))
    gap = 1 + max(0, c.w - 2 * x - needed()) / max(1, len(items) - 1)
    if not spread:
        gap = min(4, int(gap))
    for hot, label in items:
        key_style = STRONG
        if c.amber:
            key_style = GOOD if hot == "Enter" else FAINT if hot == "Esc" else KEY
        c.put(round(x), y, "[" + hot + "]", key_style)
        x += length(hot) + 3
        c.put(round(x), y, label, STRONG if c.amber and hot == "Enter" else TEXT)
        x += length(label) + gap


def chrome(c, a, nav, plain):
    c.put(2, 0, a.voice.dog())
    caption = a.voice.caption()
    if nav == 1 and caption and length(caption) <= c.w - 15:
        c.put(14, 0, caption)
    else:
        c.put(14, 0, "WATCHDOG", STRONG)
        c.right(c.w - 4, 0, time.strftime("%H:%M:%S"))
        if nav > 1 and caption:
            c.put(2, 1, caption, FAINT, n=c.w - 4)
    names = TABS if c.w >= 53 else ("Home", "Hosts", "Log", "Prefs")
    tabs = [f"[{i + 1}] {name}" for i, name in enumerate(names)]
    gap = min(3, (c.w - 4 - sum(map(length, tabs))) // 3)
    x = 2
    for i, label in enumerate(tabs):
        if i == a.page and plain:
            c.put(x - 1, nav, "›")
        c.put(x, nav, label, STRONG if i == a.page else TEXT)
        x += length(label) + gap
    c.rule(nav + 1)


def event_summary(row):
    """Summarize a real log entry without exposing addresses or raw config."""
    kind = row["kind"]
    detail = clean(row["detail"])
    label = clean(row["label"] or "")
    if kind == "session":
        detail = f"{int(float(detail)) // 60} min healthy"
    if kind == "refresh":
        return {
            "validated": "Subscription checked",
            "rollback": "Subscription restored",
            "failed": "Subscription refresh failed",
        }.get(detail, "Subscription · " + detail)
    if kind == "switch":
        return "Connected to " + label if label else "Server changed"
    if kind == "health":
        return "Tunnel " + detail
    if kind in ("trial", "benchmark", "sniff", "standby"):
        subject = {"trial": "Test", "benchmark": "Benchmark", "sniff": "Scan", "standby": "Backup"}[
            kind
        ]
        result = (
            "verified"
            if detail == "ok" and kind == "standby"
            else "passed"
            if detail == "ok"
            else detail
        )
        return f"{subject} {result}" + (" · " + label if label else "")
    return " · ".join(v for v in (label, detail) if v) or kind.capitalize()


def traffic(c, a, y):
    down, up, total = "↓ " + a.down, "↑ " + a.up, "Total  " + a.total_day
    right = c.w - 4
    room = right - 2
    c.put(2, y, "TRAFFIC", STRONG)
    # On a narrow terminal move the total up instead of abbreviating units.
    if length(down) + length(up) + length(total) + 4 > room:
        c.right(right, y, total)
        middle = room // 2
    else:
        middle = min(room // 3, room - length(total) - length(up) - 2)
        c.right(right, y + 1, total)
    c.put(2, y + 1, down)
    c.put(2 + max(length(down) + 2, middle), y + 1, up)


def connection_status(status):
    if status == "verified":
        return "CONNECTED", GOOD
    return status.upper(), WARN if status in ("unverified", "pending", "waking") else ERROR


def overview(c, a, nav):
    w = c.w
    right = w - 6 if w >= 52 else w - 3
    # Keep the shortcuts just below Standby, steady while backups come and go.
    # Six rows cover connection, latency, traffic and the standby heading.
    available = c.h - 2 - (nav + 2)
    pool_rows = min(max(1, a.target, len(a.pool)), available - 6)
    spare = available - 6 - pool_rows
    top = nav + 2 + (spare >= 5)
    status, dot = connection_status(a.status)
    c.put(2, top, "●", dot)
    c.put(4, top, status, STRONG, n=min(25, w - 22))
    label_x = max(18, 6 + min(25, w - 22, length(status)))
    c.put(label_x, top, a.label, n=w - label_x - 3)
    c.put(2, top + 1, a.route, n=right - 14)
    c.right(right, top + 1, a.delay)
    y = top + 2 + (spare >= 3)
    inline_latency = spare == 0
    c.put(2, y, "LATENCY", STRONG)
    x = 12 if inline_latency else 2
    y += not inline_latency
    plot(c, x, y, min(w - x - 4, max(28, round((w - 4) * 0.71))), 1, a.latency, relative=True)
    y += 1 + (spare >= 4)
    traffic(c, a, y)
    y += 2 + (spare >= 2)
    c.put(2, y, "STANDBY", STRONG)
    if pool_rows < len(a.pool):
        c.put(12, y, f"First {pool_rows} shown", FAINT)
    c.right(right, y, f"{len(a.pool)}/{a.target}")
    y += 1
    footer = min(c.h - 2, y + pool_rows + 1)
    if not a.pool:
        text = "Checking backup routes…" if a.target else "Background checks disabled"
        c.put(2, y, text, n=w - 4)
    for item in a.pool[:pool_rows]:
        c.put(2, y, "●")
        c.put(4, y, item["label"], n=right - 15)
        delay = f"{item['ms']:.0f} ms" if item["ms"] is not None else "—"
        c.right(right, y, delay)
        y += 1
    return footer


def page_width(theme, page, columns):
    """Keep the same gutters on every Amber tab, including the traffic bins."""
    if theme == "Classic":
        return min(columns, PAGE_WIDTHS[page])
    gutter = 0 if columns < 60 else 1 + max(0, columns - 96) // 16
    return columns - 2 * gutter


def amber_footer(height):
    return height - 2 - (height >= 25) - (height >= 36)


def amber_chrome(c, a, nav, plain):
    pad = 2
    right = c.w - pad
    title = nav - 2 if nav > 1 else 0
    c.put(pad, title, a.voice.dog(), GOLD)
    c.put(pad + 12, title, "WATCHDOG", STRONG)
    c.right(right, title, time.strftime("%H:%M:%S"), FAINT)
    caption = a.voice.caption()
    if caption:
        if length(caption) <= right - pad - 36:
            c.put(pad + 23, title, "·  " + caption, FAINT)
        elif nav > 1:
            c.put(pad, title + 1, caption, FAINT, n=right - pad)
        elif length(caption) <= right - pad - 12:
            c.put(pad + 12, title, caption.ljust(right - pad - 12), FAINT)
    names = TABS if c.w >= 53 else ("Home", "Hosts", "Log", "Prefs")
    gap = (right - pad - sum(4 + length(s) for s in names)) / 3
    c.put(pad, nav + 1, "─" * (right - pad), RULE)
    x = pad
    for i, name in enumerate(names):
        start = round(x)
        here = a.page == i
        if here and plain:
            c.put(start - 1, nav, "›")
        c.put(start, nav, f"[{i + 1}]", GOLD if here else FAINT)
        c.put(start + 4, nav, name, STRONG if here else FAINT)
        if here:
            c.put(start, nav + 1, "━" * (4 + length(name)), KEY)
        x += 4 + length(name) + gap


def profile_name(c, x, y, label, room, active=False):
    """Accent only a country prefix already present in the provider label."""
    label = clean(label)
    prefix = re.match(r"^([A-Z]{2}(?=\s)|[🇦-🇿]{2})\s*(.+)$", label)
    if prefix and room > 6:
        c.put(x, y, prefix[1], GOLD if active else FAINT)
        x += 4
        room -= 4
        label = prefix[2]
    c.put(x, y, label, STRONG if active else TEXT, n=room)


def session_age(selected):
    if not selected:
        return "—"
    seconds = max(0, int(time.time() - selected))
    if seconds < 3600:
        return ui.elapsed(selected)
    hours, seconds = divmod(seconds, 3600)
    if hours >= 24:
        return f"{hours // 24}d {hours % 24}h"
    return f"{hours}h {seconds // 60:02d}m"


def amber_connection(c, a, left, right, y):
    status, tone = connection_status(a.status)
    badge = "● " + status
    c.put(left, y, "▌", tone)
    c.put(left, y + 1, "▌", tone)
    left += 3
    profile_name(c, left, y, a.label, right - left - length(badge) - 2, True)
    c.right(right, y, badge, tone)
    session = "Session  " + session_age(a.selected)
    if (
        a.status in ("verified", "unverified")
        and length(a.route) + length(session) + 2 <= right - left
    ):
        c.right(right, y + 1, session, FAINT)
    c.put(left, y + 1, a.route, FAINT, n=right - left)


def rate(c, x, y, right, arrow, label, values, tone):
    c.put(x, y, arrow, tone)
    c.put(x + 3, y, label)
    start = x + max(15, length(label) + 5)
    if right - start >= 5:
        plot(c, start, y, right - start, 1, values, style=tone)


def amber_metrics(c, a, left, right, y, spare):
    width = right - left
    c.put(left, y, "LATENCY", STRONG)
    checks = f"{a.passed} passed  ·  24h" if a.passed != "—" else "No checks in 24h"
    if width >= 78:
        # Leave six columns between the two independent graphs.
        mid = (left + right) // 2
        c.right(mid - 3, y, a.delay, GOLD)
        plot(c, left, y + 1, mid - 3 - left, 1, a.latency, relative=True, style=KEY)
        c.put(left, y + 2, checks, FAINT)
        c.put(mid + 3, y, "TRAFFIC", STRONG)
        c.right(right, y, a.total_day + "  ·  24h", FAINT)
        rate(c, mid + 3, y + 1, right, "↓", a.down, a.downloads, GOOD)
        rate(c, mid + 3, y + 2, right, "↑", a.up, a.uploads, KEY)
        return y + 3
    c.put(left + 10, y, a.delay, GOLD)
    if spare:
        if width >= length(checks) + length(a.delay) + 12:
            c.right(right, y, checks, FAINT)
        y += 1
        start = left
    else:
        start = left + 12 + length(a.delay)
    plot(c, start, y, right - start, 1, a.latency, relative=True, style=KEY)
    y += 1 + (spare >= 4)
    c.put(left, y, "TRAFFIC", STRONG)
    c.right(right, y, a.total_day + " total  ·  24h", FAINT)
    gap = 6 if width >= 54 else 2
    mid = (left + right) // 2
    rate(c, left, y + 1, mid - gap // 2, "↓", a.down, a.downloads, GOOD)
    rate(c, mid + gap // 2, y + 1, right, "↑", a.up, a.uploads, KEY)
    return y + 2


def chart(c, x, y, w, h, values, tone, latency=False):
    """Draw only measured samples, with a guide at the midpoint on taller plots."""
    if h >= 5:
        c.put(x, y + h // 2, "┄" * w, SHADE)
    if not any(v is not None for v in values[-w:]):
        c.put(x, y + h // 2, "Waiting for readings…".ljust(w), FAINT)
        if h <= 2:
            return
    plot(
        c,
        x,
        y,
        w,
        h,
        values,
        relative=latency,
        style=tone,
        fill=MINT_FILL if tone == GOOD else GOLD_FILL,
    )


def rate_chart(c, x, y, w, h, arrow, label, values, tone):
    if h == 1:
        rate(c, x, y, x + w, arrow, label, values, tone)
        return
    c.put(x, y, arrow, tone)
    c.put(x + 3, y, label, STRONG)
    high = max((v for v in values[-w:] if v is not None), default=None)
    if high is not None:
        peak = "Peak  " + ui.size(high) + "/s"
        if length(peak) + length(label) + 5 <= w:
            c.right(x + w, y, peak, FAINT)
    chart(c, x, y + 1, w, h - 1, values, tone)


def reading_times(times, w):
    interval = [t for t in times[-w:] if t is not None]
    if len(interval) < 2:
        return ""
    return " – ".join(
        time.strftime("%H:%M", time.localtime(t)) for t in (interval[0], interval[-1])
    )


def metric_width(width):
    """Width of one trace after accounting for the gap between charts."""
    return (width - max(6, width // 18)) // 2 if width >= 78 else width


def expanded_metrics(c, a, left, right, y, height):
    """Give graphs the space between the route and the reserved standby rows."""
    width = right - left
    wide = width >= 78
    w = metric_width(width)
    # On a narrow screen, stack both rates underneath the latency trace.
    latency_h = height if wide else height // 2
    checks = f"{a.passed} passed  ·  24h" if a.passed != "—" else "No checks in 24h"
    c.put(left, y, "LATENCY", STRONG)
    c.right(left + w, y, a.delay, GOLD)
    samples = [v for v in a.latency[-w:] if v is not None]
    detail = latency_h >= 6
    if detail and samples:
        c.put(left, y + 2, f"Median  {statistics.median(samples):.0f} ms", FAINT)
        c.right(left + w, y + 2, f"Peak  {max(samples):.0f} ms", FAINT)
    offset = 3 if detail else 1
    legend = 2 if latency_h >= 10 else 1
    chart(c, left, y + offset, w, latency_h - offset - legend, a.latency, KEY, latency=True)
    c.put(left, y + latency_h - 1, checks, FAINT)
    if w >= 37:
        c.right(left + w, y + latency_h - 1, reading_times(a.check_times, w), FAINT)
    if wide:
        left = right - w
    else:
        y += latency_h + 1
        height -= latency_h + 1
    c.put(left, y, "TRAFFIC", STRONG)
    c.right(right, y, a.total_day + "  ·  24h", FAINT)
    if height >= 10:
        height -= 2
        c.put(left, y + height + 1, a.daily_totals, FAINT)
        if length(a.daily_totals) + 15 <= w:
            c.right(right, y + height + 1, reading_times(a.rate_times, w), FAINT)
    gap = int(height >= 8)
    y += 1 + gap
    space = height - 1 - 2 * gap
    first = (space + 1) // 2
    rate_chart(c, left, y, w, first, "↓", a.down, a.downloads, GOOD)
    rate_chart(c, left, y + first + gap, w, space - first, "↑", a.up, a.uploads, KEY)


def score_bar(c, right, y, size, score, tone):
    filled = round(size * score / 100)
    start = right - size - 5
    c.put(start, y, "━" * filled, tone)
    c.put(start + filled, y, "─" * (size - filled), RULE)


def amber_standby(c, a, left, right, y, rows, *, stride=1, ruled=False):
    width = right - left
    mode = width >= 58
    checked = width >= 46
    expanded = width >= 108
    if expanded:
        mode_x = left + width * 30 // 100
        exit_end = left + width * 45 // 100
        passed_end = left + width * 55 // 100
        delay_end = left + width * 67 // 100
        checked_end = left + width * 80 // 100
        c.right(exit_end, y, "Exit", FAINT)
        c.right(passed_end, y, "Passed", FAINT)
        c.right(right, y, "Score", FAINT)
    else:
        mode_x = right - 34
        delay_end = right - 14 if checked else right
        checked_end = right
    label_end = mode_x - 2 if mode else delay_end - 11
    c.put(left, y, "STANDBY", STRONG)
    c.put(
        left + 9,
        y,
        f"{len(a.pool)}/{a.target}",
        GOOD if a.target and len(a.pool) >= a.target else FAINT,
    )
    if len(a.pool) > rows:
        c.put(left + 14, y, f"{rows} shown", FAINT)
    if mode:
        c.put(mode_x, y, "Mode", FAINT)
    c.right(delay_end, y, "Delay", FAINT)
    if checked:
        c.right(checked_end, y, "Checked", FAINT)
    if ruled:
        y += 1
        c.put(left, y, "─" * width, RULE)
    if not a.pool:
        text = "Checking backup routes…" if a.target else "Background checks disabled"
        c.put(left, y + 1, text, FAINT)
    for i, item in enumerate(a.pool[:rows]):
        line = y + 1 + i * stride
        c.put(left, line, "◆", READY)
        profile_name(c, left + 3, line, item["label"], label_end - left - 3)
        if mode:
            c.put(mode_x, line, item.get("transport", "—").upper(), FAINT, n=10)
        latency = f"{item['ms']:.0f} ms" if item["ms"] is not None else "—"
        c.right(delay_end, line, latency, n=10)
        if checked:
            age = ui.elapsed(item["at"]) + " ago" if item.get("at") else "—"
            c.right(checked_end, line, age, FAINT, n=12)
        if expanded:
            c.right(exit_end, line, item.get("cc") or "—", FAINT, n=4)
            passes = f"{item['passed']}/{item['count']}" if item.get("count") else "—"
            c.right(passed_end, line, passes)
            score = item.get("score")
            if score is not None:
                score_bar(c, right, line, min(20, right - checked_end - 9), score, READY)
                c.right(right, line, str(score), STRONG)


def amber_overview(c, a, nav):
    pad = 2
    right = c.w - pad
    available = c.h - 2 - (nav + 2)
    rows = min(max(1, a.target, len(a.pool)), available - 6)
    spare = available - 6 - rows
    if spare >= 9:
        # Reserve by target, not by the number of backups currently available.
        gap = 1 + (spare >= 18) + (spare >= 32)
        stride = 2 if spare >= 20 else 1
        ruled = spare >= 14
        end = amber_footer(c.h)
        table = end - gap - 2 - ruled - (rows - 1) * stride
        y = nav + 2 + gap
        amber_connection(c, a, pad, right, y)
        y += 2 + gap
        expanded_metrics(c, a, pad, right, y, table - gap - y)
        amber_standby(c, a, pad, right, table, rows, stride=stride, ruled=ruled)
        return end
    y = nav + 2 + (spare >= 5)
    amber_connection(c, a, pad, right, y)
    y = amber_metrics(c, a, pad, right, y + 2 + (spare >= 3), spare)
    y += spare >= 2
    amber_standby(c, a, pad, right, y, rows)
    return min(c.h - 2, max(amber_footer(c.h), y + rows + 2))


def visible(size, cursor, room):
    start = max(0, min(cursor - room // 2, size - room))
    return range(start, min(size, start + room))


def servers(c, a, y, end):
    w = c.w
    c.put(2, y, f"{len(a.rows)} SERVERS", STRONG)
    c.put(15, y, "↕ " + a.sort)
    c.right(w - 2, y, f"{len(a.marked)} marked")
    y += 1 + (end - y >= 14)
    c.put(5, y, "Profile", FAINT)
    cols = [("Score", w - 2, 5)]
    if w >= 47:
        cols.append(("Delay", w - 10, 8))
    if w >= 57:
        cols.append(("Mbit/s", w - 20, 8))
    if w >= 73:
        cols.append(("Passed", w - 30, 9))
    if w >= 86:
        cols.append(("Exit", w - 41, 5))
    if w >= 99:
        cols.append(("Mode", w - 48, 10))
    # Spread the spare columns between the values, leaving room for long names.
    extra = max(0, w - 104) if c.amber else 0
    bar = min(20, extra // 4) if extra >= 32 else 0
    if extra:
        cols = [
            (title, right - ((bar + (extra - bar) * i // 7) if i else 0), n)
            for i, (title, right, n) in enumerate(cols)
        ]
    stop = cols[-1][1] - cols[-1][2] - 2
    for title, right, _ in cols:
        c.right(right, y, title, FAINT)
    y += 1
    for line, i in enumerate(visible(len(a.rows), a.cursor, end - y - 2), y):
        row = a.rows[i]
        chosen = i == a.cursor
        active = row["path"] == a.current
        selected = row["path"] in a.marked
        if chosen:
            c.put(1, line, "›", c.focus)
        glyph, style = (
            ("●", GOOD)
            if active
            else ("✓", c.focus)
            if selected
            else ("×", ERROR)
            if row["blocked"]
            else ("◆", READY if c.amber else TEXT)
            if row["ready"]
            else ("◷", FAINT)
            if row["cooldown"]
            else ("·", FAINT)
        )
        c.put(3, line, glyph, style)
        c.put(5, line, row["label"], STRONG if chosen else TEXT, n=stop - 5)
        values = (
            str(row["score"]),
            f"{row['ms']:.0f} ms" if row["ms"] is not None else "—",
            f"{row['speed']:.1f}" if row["speed"] else "—",
            f"{row['passed']}/{row['count']}" if row["count"] else "—",
            row["cc"] or "—",
            row["transport"],
        )
        for j, (_, right, n) in enumerate(cols):
            c.right(right, line, values[j], STRONG if chosen else TEXT, n=n)
        if bar:
            score_bar(
                c, w - 2, line, bar, row["score"], GOLD if chosen else READY if active else FAINT
            )
    if not a.rows:
        c.put(2, y, "No matches. Press / to search.")
    else:
        r = a.rows[a.cursor]
        state = (
            "Current"
            if r["path"] == a.current
            else "Blocked"
            if r["blocked"]
            else "Ready"
            if r["ready"]
            else "Cooling down"
            if r["cooldown"]
            else "Available"
        )
        location = f"{a.cursor + 1}/{len(a.rows)}  {state}"
        mode = f"{r['transport']} / {r['security']}"
        if r.get("metered"):
            mode = "Metered · " + r["transport"]
        if w < 55:
            mode = mode.replace(" ", "")
        line = ("  " if w < 55 else "  ·  ").join(
            [location, r["cc"] or "?", mode, ui.elapsed(r["at"])]
        )
        c.put(2, end - 2, line, n=w - 4)
    line = "● Current  ◆ Ready  ✓ Marked  ◷ Cooldown  × Blocked"
    if w < length(line) + 4:
        line = "● Live ◆ Ready ✓ Mark ◷ Wait × Blocked"
    if a.query:
        line = "Filter  " + a.query
    c.put(2, end - 1, line, FAINT, n=w - 4)


def history(c, a, y, end):
    w = c.w
    x = 2
    events = "Recent Events" if w >= 48 else "Recent"
    for i, label in enumerate(("Activity", events, "Traffic")):
        c.put(x, y, ("› " if i == a.section else "  ") + label, c.focus if i == a.section else TEXT)
        x += length(label) + 4
    c.right(w - 2, y, a.period)
    y += 1
    if a.section == 2:
        if end - y >= 11:
            y += 1
        c.put(2, y, "TRANSFER", STRONG)
        c.right(w - 2, y, a.total)
        limit = max(5, (end - y) // 3) if c.amber else 5
        chart_h = min(limit, max(1, end - y - 8))
        if c.amber and chart_h > 5:
            chart(c, 2, y + 1, w - 4, chart_h, a.series, KEY)
        else:
            plot(c, 2, y + 1, w - 4, chart_h, a.series, style=KEY if c.amber else TEXT)
        y += 1 + chart_h
        c.put(2, y, "−" + a.observed, FAINT)
        c.right(w - 2, y, "now", FAINT)
        y += 1 + (end - y >= 9)
        for line in a.stats[: min(3, end - y - 2)]:
            c.put(2, y, line, n=w - 4)
            y += 1
        if end - y >= 4:
            y += 1
        c.put(2, y, "BY PROFILE", STRONG)
        y += 1
        for line, i in enumerate(visible(len(a.usage), a.cursor, max(0, end - y)), y):
            label, rx, tx = a.usage[i]
            if i == a.cursor:
                c.put(1, line, "›", c.focus)
            c.put(3, line, label, n=w - 31)
            c.right(w - 2, line, f"↓ {ui.size(rx)}   ↑ {ui.size(tx)}")
        return
    hint = "Newest first   ·   [/] Search" if w >= 46 else "Newest first · [/] Find"
    c.put(2, y, "Filter  " + a.query if a.query else hint, FAINT, n=w - 17)
    if a.log:
        c.right(w - 2, y, f"{a.cursor + 1}/{len(a.log)}")
    y += 1 + (end - y >= 12)
    if not a.log:
        c.put(2, y, "No events in this view")
    for line, i in enumerate(visible(len(a.log), a.cursor, end - y - 1), y):
        row = a.log[i]
        stamp = datetime.datetime.fromtimestamp(row["at"]).strftime("%m-%d %H:%M")
        if i == a.cursor:
            c.put(1, line, "›", c.focus)
        c.put(3, line, stamp)
        wide = c.amber and w >= 110
        if wide:
            c.right(w - 2, line, ui.elapsed(row["at"]) + " ago", FAINT, n=12)
        c.put(
            16,
            line,
            event_summary(row),
            STRONG if i == a.cursor else TEXT,
            n=w - (32 if wide else 18),
        )
    if a.log:
        c.put(2, end - 1, ui.format_event(a.log[a.cursor]), FAINT, n=w - 4)


def settings(c, a, y, end):
    w = c.w
    c.put(2, y, "PREFERENCES", STRONG)
    c.right(w - 2, y, f"{a.cursor + 1}/{len(a.fields)}")
    y += 1 + (end - y >= 10)
    prior = None
    explain = c.amber and w >= 136
    value_end = w // 2 if explain else w - 2
    room = end - y - int(not explain)
    breaks = sum(a.fields[i][0] != a.fields[i - 1][0] for i in range(1, len(a.fields)))
    spaced = c.amber and room >= len(a.fields) + breaks
    line = y
    for i in visible(len(a.fields), a.cursor, room):
        group, key, label, desc = a.fields[i]
        here = i == a.cursor
        if spaced and prior and prior != group:
            line += 1
        if here:
            c.put(1, line, "›", c.focus)
        x = 3
        if w >= 66:
            if prior != group:
                c.put(x, line, group.upper(), FAINT, n=14)
            x = 19
        prior = group
        c.put(x, line, label, STRONG if here else TEXT, n=value_end - x - 12)
        c.right(
            value_end,
            line,
            a.value(group, key),
            c.focus if here else TEXT,
            n=max(10, value_end - x - length(label) - 3),
        )
        if explain:
            c.put(value_end + 6, line, desc, TEXT if here else FAINT, n=w - value_end - 8)
        line += 1
    if not explain:
        c.put(2, end - 1, a.fields[a.cursor][3], FAINT, n=w - 4)


def dialog_title(c, a, title):
    mood = a.mood if a.popup in ("job", "text") else None
    c.put(2, 0, a.voice.dog(mood), GOLD if c.amber else TEXT)
    if length(title) <= c.w - 30:
        c.put(14, 0, "WATCHDOG", STRONG)
        c.put(25, 0, "/  " + title, STRONG, n=c.w - 27)
    else:
        c.put(14, 0, title, STRONG, n=c.w - 16)
    c.rule(1)


def hop_content(a):
    mode = "Marked servers" if a.picks else a.modes[a.mode]
    count = len(a.picks) if a.picks else (a.number or "0") if not a.mode else "First pass"
    country = "As marked" if a.picks else a.country or "Any"
    fields = (("Mode", mode), ("Servers", str(count)), ("Country", country))
    n = len(a.picks) if a.picks else 0 if a.mode else int(a.number or 0)
    if a.picks:
        hint = "Benchmarks only your marked servers"
    elif a.field == 2:
        hint = "Type two letters or * for any exit"
    else:
        hint = "↑↓ Field   ←→ Change   0–9 Set count"
    actions = [("Enter", "Test only")] if a.preview else [("Enter", "Connect"), ("T", "Test only")]
    return fields, n, hint, actions + [("Esc", "Cancel")]


def hop_dialog(c, a):
    dialog_title(c, a, "BENCHMARK" if a.preview else "HOP")
    w = c.w
    c.put(2, 3, "Choose a route", STRONG)
    fields, n, hint, actions = hop_content(a)
    for i, (label, value) in enumerate(fields):
        line = 5 + i
        focused = not a.picks and a.field == i
        if focused:
            c.put(2, line, "›", c.focus)
        c.put(4, line, label, c.focus if focused else TEXT)
        c.put(19, line, value if a.picks else f"‹  {value}  ›", c.focus if focused else TEXT)
    message = f"{a.eligible()} eligible"
    if n:
        message += f"  ·  ~{n * 9}s  ·  ≤ {64 * n} MiB"
    c.put(2, 9, message, n=w - 4)
    c.put(2, 10, hint, FAINT, n=w - 4)
    c.put(
        2,
        12,
        a.error or "Tests keep the current route in place.",
        ERROR if a.error else TEXT,
        n=w - 4,
    )
    if a.error and a.quip:
        c.put(2, 13, a.quip, FAINT, n=w - 4)
    footer = min(c.h - 1, 15)
    c.rule(footer - 1)
    keys(c, footer, actions)


def amber_hop(c, a):
    fields, n, hint, actions = hop_content(a)
    c.put(4, 2, "Choose a route", STRONG)
    c.right(c.w - 4, 2, f"{a.eligible()} eligible", FAINT)
    x = c.w - 29
    for i, (label, value) in enumerate(fields):
        focused = not a.picks and a.field == i
        tone = GOLD if focused else FAINT
        if focused:
            c.put(2, 4 + i, "›", GOLD)
        c.put(4, 4 + i, label, GOLD if focused else TEXT)
        if not a.picks:
            c.put(x, 4 + i, "‹", tone)
            c.put(x + 17, 4 + i, "›", tone)
        c.put(x + (18 - length(value)) // 2, 4 + i, value, GOLD if focused else STRONG)
    c.put(4, 8, hint, FAINT)
    if a.error:
        lines = wrap_lines([a.error], c.w - 8)
        for i, line in enumerate(lines[:2], 10):
            c.put(4, i, line, ERROR)
        if len(lines) == 1 and a.quip:
            c.put(4, 11, a.quip, FAINT, n=c.w - 8)
    else:
        estimate = (
            f"~{n * 9} s   ·   Up to {n * 64} MiB" if n else "Stop at the first passing server."
        )
        c.put(4, 10, estimate)
        note = (
            "Your current route stays active during testing."
            if c.w >= 54
            else "Tests keep the current route in place."
        )
        c.put(4, 11, note, FAINT)
    c.put(4, 12, "─" * (c.w - 8), RULE)
    keys(c, 13, actions, margin=4, spread=True)


def overlay(c, a):
    """Place an action dialog over a muted page, without setting a background."""
    hop = a.popup == "hop"
    box = (
        Canvas(min(74, c.w - 4), min(c.h - 2, 19), amber=True)
        if a.popup == "proxy"
        else Canvas(min(60, c.w - 4), 16 if hop else 14, amber=True)
    )
    if hop:
        title = "BENCHMARK" if a.preview else "HOP"
        amber_hop(box, a)
    else:
        title = a.title
        dialog(box, a, framed=True)
    box.put(0, 0, "╭" + "─" * (box.w - 2) + "╮", BORDER)
    box.put(3, 0, " " + title + " ", GOLD, n=box.w - 6)
    box.put(0, box.h - 1, "╰" + "─" * (box.w - 2) + "╯", BORDER)
    for y in range(1, box.h - 1):
        box.put(0, y, "│", BORDER)
        box.put(box.w - 1, y, "│", BORDER)
    left = (c.w - box.w) // 2
    top = (c.h - box.h) // 2
    end = left + box.w
    for y, row in enumerate(c.cells):
        for x, (char, _) in enumerate(row):
            if char != " ":
                row[x] = (char, SHADE)
        if top <= y < top + box.h:
            # Remove both cells if a wide background glyph straddles the frame.
            if row[left][0] == "":
                row[left - 1] = (" ", TEXT)
            if row[end][0] == "":
                row[end] = (" ", TEXT)
            row[left:end] = box.cells[y - top]


def running(c, a):
    dialog_title(c, a, a.task_title)
    w = c.w - 4
    total = len(a.labels)
    n = len(a.results)
    done = a.job is None
    status = (
        ("Finished" if a.rc == 0 else "Cancelled" if a.rc == 130 else "Stopped")
        if done
        else spin() + (" Cancelling…" if a.job.cancelled else " Testing…" if total else " Working…")
    )
    c.put(2, 3, status, ERROR if done and a.rc not in (0, 130) else STRONG)
    c.right(w + 2, 3, f"{n}/{total}   {int(a.seconds)}s" if total else f"{int(a.seconds)}s")
    amount = int(w * n / total) if total else (w if done else 0)
    if a.winner is not None and not a.task.get("best"):
        amount = w
    c.put(2, 4, "━" * amount, KEY if c.amber else TEXT)
    c.put(2 + amount, 4, "─" * (w - amount), FAINT)
    victory = done and a.rc == 0 and a.winner is not None
    if done:
        text = a.message
        if victory and a.task.get("preview") and length(text) > w:
            text = "Preview complete · no switch"
        message = wrap_lines([text], w)[:3]
    elif a.task.get("preview") or a.action == "sniff":
        message = [
            "Preview only · current route stays active" if w >= 41 else "Preview only · no switch"
        ]
    elif a.action == "hop":
        message = ["Testing before any switch"]
    else:
        message = ["Waiting for results…"]
    quip = wrap_lines([a.quip], w) if done and a.quip else []
    # Keep errors, action keys and the selected row visible even at 42 × 16.
    space = c.h - 3 - len(message) - int(victory) - len(quip)
    start = 5 if space - 6 < total else 6
    room = max(1, min(max(2, total), space - start))
    for line, i in enumerate(visible(total, a.focus, room), start):
        result = a.results.get(i)
        if result is not None:
            speed = result.get("speed")
            cc = result.get("country")
            if not result["ok"] or (a.task.get("best") and not speed):
                mark, tone, detail = "×", ERROR, result.get("reason") or "Failed"
            elif a.task.get("country") and cc != a.task["country"]:
                mark, tone, detail = "–", WARN, "Exit " + (cc or "unknown")
            else:
                mark, tone = "✓", GOOD
                detail = (
                    (f"{speed:.1f} Mbit/s" if speed else f"{result.get('ms', '—')} ms")
                    + "  "
                    + (cc or "??")
                )
        elif i == a.testing and not done:
            mark, tone, detail = spin(), TEXT, "Testing…"
        else:
            mark, tone, detail = "·", FAINT, "Skipped" if done else "Waiting"
        if i == a.winner and (not done or victory):
            mark, tone = "★", GOOD
        if done and i == a.focus:
            c.put(1, line, "›")
        c.put(2, line, mark, tone)
        c.put(4, line, a.labels[i], STRONG if i == a.winner else TEXT, n=w - 22)
        c.right(w + 2, line, detail, n=19)
    y = start + room + 1
    for line in message:
        c.put(2, y, line, WARN if done and a.rc else TEXT, n=w)
        y += 1
    if victory:
        prefix = "★  WINNER    " if a.task.get("best") else "✓  SELECTED  "
        c.put(2, y, prefix, STRONG)
        c.put(2 + length(prefix), y, a.labels[a.winner], STRONG, n=w - length(prefix))
        y += 1
    if quip:
        if y + len(quip) + 3 < c.h:
            y += 1
        for line in quip:
            c.put(2, y, line, FAINT, n=w)
            y += 1
    if y + 2 < c.h:
        y += 1
    c.rule(y)
    if done:
        controls = [("↑↓", "Scroll")] if total > room else []
        keys(c, y + 1, controls + [("Enter", "Continue")])
    elif a.cancellable():
        keys(c, y + 1, [("Esc", "Cancel")])
    else:
        c.put(2, y + 1, "Finishing safely…")


def proxy_dialog(c, a, framed):
    f = a.form
    if not framed:
        dialog_title(c, a, "ADD PROXY")
    x = 3 if c.w >= 52 else 2
    w = c.w - 2 * x
    foot = min(c.h - 3, 16)
    compact = w < 48
    c.put(x, foot - 1, "─" * w, RULE)

    def line(y, text, style=TEXT):
        c.put(x, y, text, style, n=w)

    if f.phase == "edit":

        def field(y, key, label, value, faded=False):
            focused = f.focus == key
            col = 15 if w >= 48 else 13
            c.put(x, y, "›" if focused else " ", c.focus)
            c.put(x + 2, y, label, STRONG if focused else FAINT, n=col - 2)
            v = value + ("▏" if focused and key in f.values else "")
            c.put(x + col, y, v, c.focus if focused else FAINT if faded else TEXT, n=w - col)

        def mask(key):
            return "•" * min(10, len(f.values[key]))

        if f.parts:
            line(2, "Separate fields   ·   Ctrl+F Paste", STRONG)
            for i, (key, label) in enumerate(
                (
                    ("host", "Host / IP"),
                    ("port", "Port"),
                    ("user", "Username"),
                    ("password", "Password"),
                ),
                3,
            ):
                value = mask(key) if key in ("user", "password") else f.values[key]
                field(i, key, label, value or ("Optional" if i >= 5 else "Required"), not value)
        else:
            line(
                2,
                "Paste one address or a list"
                if compact
                else "Paste a proxy address or a list, one per line",
                STRONG,
            )
            text = f.values["address"]
            n = sum(bool(s.strip()) and not s.lstrip().startswith("#") for s in text.splitlines())
            hidden = mask("address") + f"  {n} " + ("entry" if n == 1 else "entries")
            field(4, "address", "Address", hidden if text else "Paste here · hidden", not text)
            line(
                5,
                "Ctrl+F Fields   ·   Ctrl+U Clear"
                if compact
                else "Tab to move   ·   Ctrl+F Separate fields   ·   Ctrl+U Clear",
                FAINT,
            )
        field(7, "name", "Name", f.values["name"] or "Automatic", not f.values["name"])
        field(8, "protocol", "Protocol", "‹ " + f.mode() + " ›")
        field(9, "metered", "Residential", "On · metered" if f.metered else "Off")
        info = "No speed or standby tests" if f.metered else "Speed sample · up to 1 MiB"
        if f.focus == "name":
            info = "Public name · never enter passwords"
        elif f.focus == "protocol" or f.mode() == "Choose":
            info = "← →  HTTP / HTTPS / SOCKS5"
        elif not f.parts and n > 1:
            info = "Bulk · save working entries only"
        if f.unencrypted():
            if foot >= 15 and w >= 42:
                line(foot - 4, "HTTP and SOCKS5 send logins in the clear", WARN)
            elif f.focus not in ("name", "protocol"):
                info = "HTTP / SOCKS5 · unencrypted login"
        line(foot - 3, info, FAINT)
        line(
            foot - 2,
            f.error
            or (
                "Ctrl+R Metered   ·   ←→ Protocol"
                if compact
                else "←→ Protocol    Ctrl+R Residential    ↑↓ Move"
            ),
            ERROR if f.error else FAINT,
        )
        keys(
            c,
            foot,
            [("Enter", "Test & Add"), ("Tab", "Next"), ("Esc", "Cancel")],
            margin=x,
            spread=True,
        )
        return
    passed = sum(bool(r["ok"]) for r in f.results)
    review = f.phase == "review"
    heading = {
        "checking": spin() + " Checking proxies",
        "review": "✓ Proxy working" if f.count == 1 else "Review proxies",
        "saving": "Saving…",
        "cancelling": "Cancelling…",
    }[f.phase]
    line(2, heading, GOOD if review else STRONG)
    c.right(c.w - x, 2, f"{len(f.results)}/{f.count}" if f.count else "Preparing", FAINT)
    amount = int(w * len(f.results) / max(1, f.count))
    line(3, "─" * w, RULE)
    c.put(x, 3, "━" * amount, GOOD if review else KEY)
    if f.count == 1 and f.results:
        row = f.results[0]
        line(5, row["label"], STRONG)
        speed = f" · {row['speed']:.1f} Mbit/s" if row.get("speed") else ""
        line(
            6,
            f"{row['mode'].upper()} · {row['ms']} ms" + speed if row["ok"] else "Connection failed",
        )
        line(
            8,
            "Exit  " + (row["country"] or "Unverified") + ("  ·  Metered" if f.metered else ""),
            FAINT,
        )
    elif f.results:
        for y, i in enumerate(visible(len(f.results), f.index, foot - 8), 5):
            row = f.results[i]
            focused = f.index == i
            c.put(x, y, "›" if focused else " ", c.focus)
            c.put(x + 2, y, "✓" if row["ok"] else "×", GOOD if row["ok"] else ERROR)
            c.put(x + 4, y, row["label"], STRONG if focused else TEXT, n=w - 25)
            c.right(c.w - x - 18, y, row["country"] or "—", FAINT)
            c.right(c.w - x - 10, y, row["mode"].upper(), FAINT)
            result = (
                f"{row['ms']} ms"
                if row["ok"]
                else "Blocked"
                if row["reason"] == "blocked exit"
                else "Failed"
            )
            c.right(c.w - x, y, result, FAINT if row["ok"] else ERROR)
    elif f.phase == "checking":
        line(6, "Testing on a private port…", STRONG)
        line(7, "Your connection stays active.", FAINT)
    if f.skipped:
        line(foot - 3, f"{f.skipped} duplicate{'s' if f.skipped != 1 else ''} skipped", FAINT)
    elif f.count > 1:
        line(foot - 3, f"{passed} passed   ·   {len(f.results) - passed} failed", FAINT)
    if review:
        line(
            foot - 2,
            f.error
            or (
                f"Save {passed} passing · ↑↓ pick one"
                if f.count > 1
                else "Save without switching with S"
            ),
            ERROR if f.error else FAINT,
        )
        keys(
            c,
            foot,
            [
                ("Enter", "Connect" if compact else "Connect now"),
                ("S", "Save" if compact else "Save only"),
                ("Esc", "Cancel"),
            ],
            margin=x,
            spread=True,
        )
    elif f.phase == "checking":
        keys(c, foot, [("Esc", "Cancel")], margin=x)


def dialog(c, a, *, framed=False):
    if a.popup == "proxy":
        return proxy_dialog(c, a, framed)
    if a.popup == "hop":
        return hop_dialog(c, a)
    if a.popup == "job":
        return running(c, a)
    if not framed:
        dialog_title(c, a, a.title)
    w = c.w - 4
    if a.popup == "text":
        if a.quip:
            c.put(2, 2, a.quip, FAINT, n=w)
        room = c.h - 5
        lines = text_lines(a.body, c.w)
        offset = min(a.offset, max(0, len(lines) - room))
        for i, line in enumerate(lines[offset : offset + room], 3):
            text = line.rstrip()
            trimmed = text.lstrip()
            if trimmed.startswith(("✓", "!")):
                c.put(2, i, trimmed[0], GOOD if trimmed[0] == "✓" else WARN)
                c.put(4, i, trimmed[2:], n=w - 2)
            else:
                c.put(2, i, text, n=w)
        end = min(c.h - 1, len(lines) + 5)
        c.rule(end - 1)
        if a.error:
            c.put(2, end, a.error, n=w)
        else:
            actions = [("C", "Copy report")] if a.report else []
            if len(lines) > room:
                actions.append(("↑↓", "Scroll"))
            keys(c, end, actions + [("Esc", "Close")])
        return
    c.put(2, 3, a.prompt, STRONG, n=w)
    if a.popup == "confirm":
        for y, line in enumerate(wrap_lines([a.note], w)[:4], 5):
            c.put(2, y, line, WARN if a.risk else TEXT, n=w)
    else:
        text = a.entry
        while length(text) > w - 3:
            text = text[1:]
        c.put(2, 5, "› " + text + "▏", STRONG, n=w)
        for y, line in enumerate(wrap_lines([a.note], w)[:2], 7):
            c.put(2, y, line, FAINT, n=w)
    for y, line in enumerate(wrap_lines([a.error], w)[:2], 9):
        c.put(2, y, line, ERROR, n=w)
    c.rule(11)
    keys(c, 12, [("Enter", a.button), ("Esc", "Cancel")])


def page(c, a, plain):
    h = c.h
    nav = 2 if h >= 20 else 1
    if c.amber:
        if h >= 25 or (a.page == 0 and h >= 22):
            nav = 3 + (h >= 40)
        amber_chrome(c, a, nav, plain)
    else:
        chrome(c, a, nav, plain)
    items = a.keys()
    if a.page == 0:
        end = amber_overview(c, a, nav) if c.amber else overview(c, a, nav)
        if c.amber and c.w >= 54:
            items.insert(-1, ("?", "Help"))
    else:
        end = amber_footer(h) - 1 if c.amber else h - 3
        (servers, history, settings)[a.page - 1](c, a, nav + 2 + (h >= 20), end)
        c.put(2, end, a.hints(), FAINT, n=c.w - 4)
        end += 1
    if a.flash and time.monotonic() < a.until:
        # Keep the shortcut row visible while showing a temporary message.
        c.put(2, end - 1, " " * (c.w - 4))
        c.put(2, end - 1, a.flash, WARN, n=c.w - 4)
    c.rule(end)
    keys(c, end + 1, items, spread=c.amber)


def render(a, w, h, plain=False):
    amber = a.theme == "Amber"
    c = Canvas(w, h, amber=amber)
    if w < 42 or h < 16:
        c.put(1, 0, "WATCHDOG", STRONG)
        c.put(1, 2, "Resize to 42 × 16 or larger")
        c.put(1, 3, "[Q] Quit   [Esc] Back")
        return c
    # Keep reports and job results full-height. Short action dialogs can float.
    floating = amber and w >= 54 and h >= 18 and a.popup in ("hop", "confirm", "editor", "proxy")
    if a.popup and not floating:
        c.w = min(w, TEXT_WIDTH if a.popup == "text" else 68)
        dialog(c, a)
    else:
        c.w = page_width(a.theme, a.page, w)
        page(c, a, plain)
        if floating:
            overlay(c, a)
    if amber and w > c.w:
        # Preserve a full-width frame so switching themes also clears the edges.
        pad = (w - c.w) // 2
        if pad:
            for row in c.cells:
                row[:] = [(" ", TEXT)] * pad + row[: w - pad]
    return c
