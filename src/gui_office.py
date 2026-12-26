# SPDX-License-Identifier: MPL-2.0
"""Night Shift and two pixel portals on a common grid. Only aggregate transfer rates drive the streams."""

import math
from array import array
from functools import lru_cache

import cairo

FPS = 25
HEIGHT = 31
CENTER = HEIGHT // 2


def palette(colors):
    return tuple(0xFF000000 | int(rgb, 16) for rgb in colors.split())


VIOLET = palette("271940 342055 462971 5d3599 7746c5 935bed a774ff bf96ff d3b5ff efe1ff")
ORCHID = palette("311939 452051 602770 7f3593 a043ba bb58d3 d571eb e58cf6 f2b1ff ffdeff")
STOPPED = palette("2b2132 34293b 403449 4f415b 60506b 706078 827189 95839a a795ab bdacbf")
LOST = palette("311c32 422138 562742 73304c 8f3856 a84b63 c45b76 e2798c f397a4 ffb9c2")


def ellipse():
    # Project both rings onto the same upright, foreshortened circle.
    for dy in range(-12, 13):
        for dx in range(-8, 9):
            u = dx * 8.1 / 5.25
            radius = math.hypot(u, dy)
            if radius <= 12.55:
                angle = math.atan2(dy, u)
                yield dx, dy, radius, 2 * angle, max(0, math.cos(angle)) ** 4


RING = tuple(ellipse())


def rim(pixels, cols, x, direction, colors, phase, energy):
    for dx, dy, radius, angle, facing in RING:
        index = (CENTER + dy) * cols + x + dx * direction
        # The near edge occludes streams as they enter or leave the opening.
        if pixels[index] and radius <= 8.5:
            continue
        light = 0.5 + 0.5 * math.cos(angle - phase)
        response = energy * facing
        edge = 0.55 if dx >= 0 else 0
        if radius > 11.65:
            value = 2.1 + light + response
        elif radius > 10.55:
            value = 5.1 + 2.9 * light + response + edge
        elif radius > 9.6:
            value = 4.4 + 3.8 * light**4 + 1.15 * response + edge
        elif radius > 8.5:
            value = 2.4 + 1.5 * light + 0.7 * response
        elif radius > 7.5:
            value = 1.1 + light**4 + 0.8 * response
        else:
            wave = 0.5 + 0.5 * math.cos(radius * 1.35 - phase * 3)
            value = (radius - 5) / 2.1 + energy * wave**2 * 1.95
        shade = round(value)
        if shade >= 0:
            pixels[index] = colors[min(9, shade)]


# Short groups of blocks share a transit time. The level controls how many
# groups are visible, with independent timing for upstream and downstream.
BURSTS = (0, 1, 2, 3, 5, 7, 10, 14)
LANES = (2, 4, 3, 6, 2, 4, 1, 3, 5, 2, 6, 4, 3)


def stream(pixels, cols, origin, distance, direction, colors, level, frame):
    sending = receiving = 0
    for i in range(BURSTS[level]):
        trip = 23 + i % 4
        age = (frame + 11 + i * 31 + (5 if direction < 0 else 0)) % 55
        for part in range(1 + i % 3):
            elapsed = age - part * 2
            if not 0 <= elapsed < trip:
                continue
            fraction = elapsed / trip
            sending += max(0, 1 - 4 * fraction)
            receiving += max(0, 4 * fraction - 3)
            lane = LANES[(i * 3 + part) % len(LANES)]
            length = 2 + (i + part) % 3 if lane in (2, 3, 4) else 1
            lead = round(fraction * (distance + length))
            for j in range(length + 3):
                step = lead - j
                if not 0 <= step <= distance:
                    continue
                fade = min(1, (min(step, distance - step) + 1) / 6)
                x = origin + direction * step
                y = CENTER - direction * lane
                shade = 9 - j - (2 if length == 1 else 0) if j < length else 4 - (j - length)
                for row in range(2 if j < length and length >= 3 else 1):
                    index = (y - direction * row) * cols + x
                    pixels[index] = max(pixels[index], colors[round((shade - row) * fade)])
    return sending, receiving


# The mascot is rasterized directly from the Night Shift launcher paths.
# These coordinates register its eyelids with the same pixel grid as the rims.
ICON_STEP = 17.9
ACCENT = "#69e8ad"
INK = "#2c1725"
FUR = "#ffa142"
MILK = "#ffe7bc"
ALERT = "#ff758e"
SHADE_TIME = FPS * 2


@lru_cache(maxsize=1)
def _rsvg():
    # Keep the existing portal-only renderer available on minimal GTK installs.
    try:
        import gi

        gi.require_version("Rsvg", "2.0")
        gi.require_foreign("cairo")
        from gi.repository import Rsvg
    except (ImportError, ValueError):
        return None
    return Rsvg


@lru_cache(maxsize=16)
def _icon(left, right, cursor, nod):
    """Rasterize each combination once, then reuse it across frames."""
    from distribution import ICONS

    svg = ICONS["Night Shift"]
    svg = svg[: svg.index("<rect ")] + svg[svg.index("<defs>") :]
    # Hint subpixel strokes so the eyes, nose, mouth and prompt survive sampling.
    for path, width, dx, dy in (("M274 ", 6, -1, 1), ("M425 ", 8, 2, 1), ("M430 ", 1.5, -3, -7)):
        svg = svg.replace(
            f'<path d="{path}',
            f'<path transform="translate({dx} {dy})" stroke="{INK}" stroke-width="{width}" stroke-linejoin="round" d="{path}',
        )
    svg = svg.replace(
        f'<path fill="{ACCENT}"',
        f'<path stroke="{ACCENT}" stroke-linejoin="round" stroke-width="5" fill="{ACCENT}"',
    )
    if not cursor:
        svg = svg.replace("M226 510H290V526H226Z", "")
    svg = svg.replace('<path d="M276 ', f'<path stroke="{MILK}" stroke-width="8" d="M276 ')
    if nod:
        svg = svg.replace(
            f'<path fill="{FUR}"', f'<g transform="translate(0 {ICON_STEP})"><path fill="{FUR}"', 1
        )
        svg = svg.replace('<path fill="#c26636"', '</g><path fill="#c26636"', 1)
    # The original finger details contain both paws in a single path.
    svg = svg.replace("    M444 398L435", f'"/><path fill="{INK}" stroke="none" d="M444 398L435')
    svg = svg.replace("    M419 407Q418", '"/><path fill="none" d="M419 407Q418')
    for paths, pressed in ((("M161 ", "M219 ", "M180 "), left), (("M419 ", "M444 "), right)):
        if pressed:
            for path in paths:
                svg = svg.replace(f'd="{path}', f'transform="translate(0 {ICON_STEP})" d="{path}')

    rsvg = _rsvg()
    doc = rsvg.Handle.new_from_data(svg.encode())
    samples = 3
    raw = cairo.ImageSurface(cairo.FORMAT_ARGB32, HEIGHT * samples, HEIGHT * samples)
    view = rsvg.Rectangle()
    view.width = view.height = 552 / ICON_STEP * samples
    view.x = ((62 - 332) / ICON_STEP + 15.5) * samples
    view.y = ((25 - 235.5) / ICON_STEP + 12.5) * samples
    doc.render_document(cairo.Context(raw), view)
    sprite = cairo.ImageSurface(cairo.FORMAT_ARGB32, HEIGHT, HEIGHT)
    g = cairo.Context(sprite)
    g.scale(1 / samples, 1 / samples)
    g.set_source_surface(raw, 0, 0)
    g.get_source().set_filter(cairo.FILTER_NEAREST)
    g.paint()
    return sprite


def reaction(state, age, change):
    """All durations are frames from the start of an event, never from the latest poll."""
    if state in ("lost", "stopped", "checking"):
        return state
    if 0 <= change < SHADE_TIME:
        return "success"
    if state == "slow" and age < 3 * FPS:
        return "slow"
    if state == "idle" and age >= 10 * FPS:
        return "nap"
    return "work"


def paws(frame, level, pose, wild):
    if pose == "lost":
        beat = frame % (4 if wild else 8)
        return beat < 2, (2 if wild else 4) <= beat < (4 if wild else 6)
    if pose == "checking":
        return frame % 10 < 3, 5 <= frame % 10 < 8
    if pose != "work" or not level:
        return False, False
    # Keep the original uneven tapping pattern, with pauses between bursts.
    t = (frame * (1 if level < 4 else 2 if level < 7 else 3) // 2) % 125
    return (
        any(0 <= t - n < 3 for n in (6, 17, 28, 47, 58, 66, 79, 103, 114)),
        any(0 <= t - n < 3 for n in (11, 22, 32, 52, 62, 73, 83, 108, 119)),
    )


def _night_shift(cr, frame, level, pose, wild, elapsed, moving):
    """Draw on whole cells. Short-lived expressions never modify the cached icon."""

    def block(color, x, y, w=1, h=1):
        cr.set_source_rgb(*(v / 255 for v in bytes.fromhex(color[1:])))
        cr.rectangle(x, y, w, h)
        cr.fill()

    resting = pose in ("nap", "stopped")
    blink = moving and frame % 157 in (74, 75, 76, 151, 152)
    # Panic starts with a flurry of taps, then breaks into short bursts.
    frantic = pose == "lost" and (elapsed < 2 * FPS or elapsed % 75 < 25)
    nod = (
        pose == "stopped"
        or (pose == "nap" and elapsed % 60 < 40)
        or (moving and frantic and wild and elapsed % 10 < 3)
    )
    left, right = paws(frame, level, pose, wild) if moving else (False, False)
    if pose == "lost" and not frantic:
        left = right = False
    cursor = pose == "work" and (not moving or frame % FPS < 16)
    cr.set_source_surface(_icon(left, right, cursor, nod), 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()

    # Small changes to the eyes and muzzle are relative to the head, not the keyboard.
    cr.save()
    cr.translate(0, int(nod))
    if pose == "success":
        # Drop the shades into place, sweep a glint across the lenses, then lift them.
        offset = min(0, min(elapsed, SHADE_TIME - 1 - elapsed) * 2 - 5)
        cr.save()
        cr.translate(0, offset)
        block(INK, 10, 11, 16)
        for x, w in ((12, 7), (21, 5)):
            block(INK, x, 11, w, 3)
            block(INK, x + 1, 14, w - 2)
            block("#523858", x + 1, 12, w - 2)
            dx = (elapsed - 4) // 2
            if 0 < dx < w - 1:
                block("#ffe4f9", x + dx, 12)
                block("#bf95fd", x + dx - 1, 13)
        cr.restore()
        if 11 <= elapsed < 22:
            block("#fff0c1", 26, 10)
            if 13 <= elapsed < 19:
                block("#fff0c1", 26, 9, 1, 3)
                block("#fff0c1", 25, 10, 3)
    elif pose in ("lost", "slow"):
        for x, w in ((12, 7), (21, 5)):
            if pose == "lost":
                block(INK, x, 11, w, 3)
                block("#fff7e6", x + 1, 11, w - 2, 3)
                block(INK, x + 2 + int(elapsed % 28 < 15), 12, 1, 2)
            else:
                block(INK, x, 11, w)
                block(MILK, x, 12, w, 2)
                block(INK, x + w - 3, 12, 2, 2)
        if pose == "lost":
            block(MILK, 19, 16, 5, 2)
            block(INK, 20, 16, 4, 2)
            block(INK, 21, 18, 2)
            block(ALERT, 21, 17, 2)
        drop = elapsed % 30
        if drop < 23:
            y = 10 + drop // 4
            block("#61c8ff", 9, y, 1, 3)
            block("#61c8ff", 8, y + 1, 3, 2)
            block("#c6f3ff", 9, y + 1)
    elif resting or blink:
        for x, w in ((12, 7), (21, 5)):
            block(FUR, x, 12, w, 2)
            block(INK, x + 1, 13, w - 2)
            block(INK, x, 12)
            block(INK, x + w - 1, 12)
    elif pose == "checking":
        for x, w in ((12, 7), (21, 5)):
            block(MILK, x, 13, w - 1)
            block(INK, x + int((elapsed // 10) % 2) * (w - 3), 13, 2)
    cr.restore()

    if resting:
        # A floating Z drifts clear of the ear.
        y = 5 - (elapsed // 10) % 4 if pose == "nap" else 3
        block("#c5afff", 3, y, 4)
        block("#c5afff", 5, y + 1)
        block("#c5afff", 4, y + 2)
        block("#c5afff", 3, y + 3, 4)
    elif pose == "success":
        for i, y in enumerate((26, 27, 28, 27, 26, 25, 24)):
            if elapsed >= i * 2:
                block(ACCENT, 13 + i, y)
    elif pose == "lost":
        for i in range(5):
            block(ALERT, 13 + i, 24 + i)
            block(ALERT, 13 + i, 28 - i)
        if wild:
            block(ALERT, 4, 5, 2, 4)
            block(ALERT, 4, 10, 2)
    elif pose == "slow":
        block("#ffbd67", 14, 24, 2, 3)
        block("#ffbd67", 14, 28, 2)
    elif pose == "checking":
        for i in range(3):
            block("#d4afff" if i == (elapsed // 5) % 3 else "#775091", 12 + i * 4, 26, 2, 2)


def render(
    cr,
    width,
    height,
    *,
    online,
    lost,
    levels,
    frame,
    change,
    mode="Professional",
    state="work",
    age=0,
    moving=True,
):
    if not moving:
        frame, age, change = 0, 0, SHADE_TIME
    if width < 48 or height < HEIGHT:
        return
    mascot = mode != "Professional" and width >= 96 and _rsvg() is not None
    scale = max(1, min(height // HEIGHT, width // (96 if mascot else 74)))
    cols = width // scale
    if mascot:
        pad = max(12, round((cols - 34) * 12 / 95))
        left, right = 34 + pad, cols - 1 - pad
    else:
        left = max(10, round(cols * 15 / 109))
        right = cols - 1 - left
    pixels = array("I", [0]) * (cols * HEIGHT)
    if online:
        distance = right - left - 4
        sent, arrived = stream(pixels, cols, left + 2, distance, 1, VIOLET, levels[0], frame)
        back, returned = stream(pixels, cols, right - 2, distance, -1, ORCHID, levels[1], frame)
        pulse = max(0, 1 - change / FPS)
        energy = (pulse + 0.42 * (sent + returned), pulse + 0.42 * (back + arrived))
        colors = (VIOLET, ORCHID)
    else:
        energy = (0, 0)
        colors = (LOST if lost else STOPPED,) * 2
    phase = math.tau * (frame % (5 * FPS)) / (5 * FPS)
    rim(pixels, cols, left, 1, colors[0], phase, min(1, energy[0]))
    rim(pixels, cols, right, -1, colors[1], phase, min(1, energy[1]))

    image = cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_ARGB32, cols, HEIGHT)
    cr.save()
    cr.translate((width - cols * scale) // 2, (height - HEIGHT * scale) // 2)
    cr.scale(scale, scale)
    cr.set_source_surface(image, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    if mascot:
        cr.translate(2, 0)
        pose = reaction(state, age, change)
        elapsed = change if pose == "success" else age
        _night_shift(cr, frame, max(levels), pose, mode == "Unhinged", elapsed, moving)
    cr.restore()
