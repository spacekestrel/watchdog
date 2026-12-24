# SPDX-License-Identifier: MPL-2.0
"""Local Watchdog personality. Nothing here selects or changes a route."""

import random
import time
from collections import deque

import policy2 as policy

MODES = ("Professional", "Cheems", "Unhinged")
FACES = {
    "normal": "•ᴥ•",
    "testing": "◕ ᴥ ◕",
    "rejected": "ಠ ᴥ ಠ",
    "lost": ";ᴥ;",
    "happy": "ᵔᴥᵔ",
    "sleepy": "-ᴥ-",
}
ONLINE = ("verified", "unverified")
LOST = (
    "down",
    "offline",
    "DNS unavailable",
    "proxy failed",
    "proxy inactive",
    "xray failed",
    "xray inactive",
    "rollback · retry pending",
)
DAY = 86400
# The first line is the signature response. Later occurrences rotate.
CHEEMS = {
    "hello": ("Henlo, fren.", "Reporting for paw duty.", "I have sniffed the packets."),
    "hop": ("Such speed. Much wow.", "New route. Who dis?", "Much tunnel. Very connected."),
    "again": ("Ah shit, here we go again.", "We have met this server before."),
    "rejected": ("This one failed the sniff test.", "Bad server. Sit."),
    "none": ("Houston, we have a problem.", "The whole litter failed the sniff test."),
    "recovered": ("Reports of my death were greatly exaggerated.", "Guess who's back."),
    "current": ("Bro, we live here.", "You are here. Still."),
    "blocked": ("BONK.", "Straight to bonk jail."),
    "refresh": ("Fresh meat acquired.", "New menu just dropped."),
    "fast": ("I am speed.", "Much zoom. Very fast."),
    "day": ("Suffering from success.", "A whole day. Zero bonks."),
    "winner": ("Such speed. Much wow.", "We have a good boi.", "Fastest paws in the west."),
    "doctor": ("No bonks required.", "Good vitals. Good boi."),
    "warning": ("Bonk required. Check the ! lines.", "The ! lines need a human."),
    "redeemed": ("The redemption arc.", "A comeback for the ages."),
    "nice": ("Nice.",),
    "blaze": ("Blaze it.",),
    "missing": ("Latency not found.",),
    "seven": ("Perfectly balanced, as all things should be.",),
    "late": ("Shouldn't we be sleeping?",),
    "restless": ("Are we running from someone?",),
}
UNHINGED = {
    "hello": (
        "Wake the fuck up. We have packets.",
        "Who let the watchdog out?",
        "Bork first. Ask questions later.",
    ),
    "hop": (
        "New route, same questionable decisions.",
        "Get in, loser. We're routing.",
        "We fucking move.",
    ),
    "again": ("Ah shit, here we go again.", "This server owes me an apology."),
    "rejected": ("That server shit the bed.", "Skill issue. Server side."),
    "none": ("Houston, we're fucked.", "Every last one chose violence."),
    "recovered": ("I lived, bitch.", "Reports of my death were greatly exaggerated."),
    "current": ("Bro, we live here.", "WE ARE ALREADY FUCKING HERE."),
    "blocked": ("BONK. Straight to jail.", "Absolutely fucking not."),
    "refresh": ("Fresh meat acquired.", "New servers. New ways to disappoint me."),
    "fast": ("I'm fast as fuck, boi.", "I am speed.", "Somebody check those paws for steroids."),
    "day": ("Suffering from success.", "24 hours. Who touched absolutely nothing?"),
    "winner": (
        "I'm fast as fuck, boi.",
        "Average packet enjoyer.",
        "The others brought a spoon to a drag race.",
    ),
    "doctor": ("No bonks required. Suspicious.", "Everything works. Don't touch shit."),
    "warning": ("Who broke it? Check the ! lines.", "Well, shit. Check the ! lines."),
    "redeemed": ("The redemption arc.", "Somehow, this bastard returned."),
}
EGGS = {"404": "missing", "420": "blaze"}


def preference():
    try:
        mode = policy.limited(policy.STORE / "personality", 32).decode().strip()
        if mode in MODES:
            return mode
    except (OSError, ValueError):
        pass
    return "Cheems"


def stable_seconds(checks, now, interval):
    """Count only contiguous, successful observations, never a long gap or suspend."""
    last = now
    limit = max(90, interval * 2 + 10)
    for row in reversed(checks):
        if (
            row["state"] not in (*ONLINE, "pass")
            or row["recovery"] is not None
            or not 0 <= last - row["at"] <= limit
        ):
            break
        last = row["at"]
    return now - last


def qualified(result, task):
    return bool(
        result.get("ok")
        and (not task.get("best") or result.get("speed"))
        and (not task.get("country") or task["country"] == result.get("country"))
    )


class Personality:
    def __init__(self):
        self.mode = preference()
        self.status = None
        self.sleepy = False
        self.day = False
        self.outage = False
        self.delay = None
        self.event_at = None
        self.hops = deque(maxlen=5)
        self.reset()

    def reset(self):
        self.previous = {}
        self.last_line = float("-inf")
        self.comment = ""
        self.comment_until = self.expression_until = 0
        self.expression = "normal"

    def cycle(self, step):
        mode = MODES[(MODES.index(self.mode) + step) % len(MODES)]
        policy.write(policy.STORE / "personality", mode + "\n")
        self.mode = mode
        self.reset()
        self.outage = False
        self.event_at = time.time()

    def line(self, topic, *, ambient=False):
        """Choose once per event, never per repaint. Avoid consecutive repeats."""
        if self.mode == "Professional" or not topic:
            return ""
        now = time.monotonic()
        loud = self.mode == "Unhinged"
        if ambient and now - self.last_line < (8 if loud else 45):
            return ""
        lines = UNHINGED.get(topic, CHEEMS[topic]) if loud else CHEEMS[topic]
        previous = self.previous.get(topic)
        if previous:
            at, old = previous
            if now - at < (8 if loud else 60):
                return ""
            choices = [line for line in lines if line != old] or lines
            line = random.choice(choices)
        else:
            line = lines[0]
        self.last_line = now
        self.previous[topic] = (now, line)
        return line

    def react(self, topic, face=None, *, ambient=False, duration=9):
        if self.mode == "Professional":
            return
        now = time.monotonic()
        if face:
            self.expression = face
            self.expression_until = now + duration
        text = self.line(topic, ambient=ambient)
        if text:
            self.comment = text
            self.comment_until = now + 8

    def caption(self):
        if self.mode == "Professional" or time.monotonic() >= self.comment_until:
            return ""
        return self.comment

    def dog(self, mood=None):
        if self.mode == "Professional":
            mood = "normal"
        if (
            mood == "testing"
            and self.expression == "rejected"
            and time.monotonic() < self.expression_until
        ):
            mood = "rejected"
        if not mood:
            if self.status in LOST:
                mood = "lost"
            elif self.status == "blocked":
                mood = "rejected"
            elif time.monotonic() < self.expression_until:
                mood = self.expression
            else:
                mood = "sleepy" if self.sleepy else "normal"
        return "/ᐠ " + FACES[mood] + " ᐟ\\"

    def observe(self, status, delay, checks, events, now, interval, selected):
        """React only to new observations. Opening history must not replay old events."""
        first = self.status is None
        changed = status != self.status
        self.status = status
        if self.mode == "Professional":
            return
        online = status in ONLINE
        uptime = stable_seconds(checks, now, interval) if online else 0
        self.sleepy = uptime >= 6 * 3600 and bool(selected and now - selected >= 6 * 3600)
        clean_day = uptime >= DAY
        new = [
            r
            for r in events
            if self.event_at is not None and r["at"] > self.event_at and 0 <= now - r["at"] < 45
        ]
        self.event_at = max([self.event_at or now] + [r["at"] for r in events])
        topic = face = None
        if status in LOST or status == "blocked":
            self.outage = True
            if changed:
                self.comment = ""
                if status == "blocked":
                    topic = "blocked"
        elif online and (self.outage or any(r["kind"] == "recovery" for r in new)):
            self.outage = False
            topic, face = "recovered", "happy"
        elif first and time.localtime(now).tm_hour == 3:
            topic = "late"
        elif online and delay != self.delay and str(delay) in EGGS:
            topic = EGGS[str(delay)]
        elif any(r["kind"] == "refresh" and r["detail"] == "validated" for r in new):
            topic = "refresh"
        elif clean_day and not self.day:
            topic = "day"
        elif online and any(r["kind"] == "switch" for r in new):
            topic, face = "hop", "happy"
        elif first and online and (self.mode == "Unhinged" or random.random() < 0.18):
            topic = "hello"
        self.delay, self.day = delay, clean_day
        if topic:
            self.react(topic, face, ambient=True)

    def finish(self, action, task, results, winner, rc, message):
        """A benchmark result is provisional until the worker finishes successfully."""
        if self.mode == "Professional" or rc == 130:
            return ""
        if action == "ping":
            return self.line(
                "blocked"
                if message.startswith("Blocked exit")
                else EGGS.get(message.split(" ")[0])
                if not rc
                else None
            )
        if action not in ("hop", "sniff"):
            return ""
        failed = [r for r in results.values() if not r.get("ok")]
        if winner is None:
            topic = None
            if any(r.get("reason") == "blocked exit" for r in failed):
                topic = "blocked"
            elif failed and len(failed) == len(results):
                topic = (
                    "again"
                    if len(failed) == 1 and failed[0].get("prior_failures")
                    else "none"
                    if len(failed) > 1
                    else "rejected"
                )
            return self.line(topic)
        if rc or action != "hop":
            return ""
        best = results[winner]
        if not task.get("preview"):
            now = time.monotonic()
            self.hops.append(now)
            if len(self.hops) == 5 and now - self.hops[0] <= 120:
                return self.line("restless")
        if best.get("prior_failures", 0) >= 3:
            return self.line("redeemed")
        if (
            task.get("best") == 7
            and len(results) == 7
            and all(qualified(r, task) for r in results.values())
        ):
            return self.line("seven")
        speed = best.get("speed") or 0
        if f"{speed:.1f}" == "69.0":
            return self.line("nice")
        if str(best.get("ms")) in EGGS:
            return self.line(EGGS[str(best["ms"])])
        if speed >= 100:
            return self.line("fast")
        return self.line("winner" if task.get("best") else "hop")
