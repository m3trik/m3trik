#!/usr/bin/python
# coding=utf-8
"""Each hand-set curve of the source held to the channel it arrived on, in
whichever app it landed: the same keys, and the same motion between them.

Pure pythontk, so both drivers import it. A driver hands :func:`tally` the
source's curves (``KeyCurve.to_dict`` data, ``{node: {attr: curve}}``) and,
per node, what each candidate channel holds: ``(label, its keys, play, own)``,
*play* the channel's value at a frame as the app evaluates it, *own* whether
it holds the very number the source's does. Another may be the source's under
a unit change or a swapped axis (``KeyCurve.mapped_onto`` measures it), so a
curve is held to the channel that plays it, whatever its name there.
"""

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import pythontk as ptk

#: Two key times within this are one (frames).
TIME = 1e-3
#: Played values within this share of the curve's swing are one (32-bit
#: carriers keep about that much).
SHARE = 2e-3
#: How many disagreements a row lists.
LISTED = 12

#: ``(label, key times, play, own)``: one arrived channel.
Channel = Tuple[str, Sequence[float], Callable[[float], float], bool]


def frames_of(curve: "ptk.KeyCurve", lo: float, hi: float) -> List[float]:
    """Every half frame over the curve's keys and the scene's range."""
    times = curve.times()
    start, end = min(times[0], lo), max(times[-1], hi)
    count = int(round((end - start) * 2))
    return [start + i / 2.0 for i in range(count + 1)]


def verdict(curve: "ptk.KeyCurve", channels: Sequence[Channel], lo: float, hi: float) -> Tuple[str, str]:
    """``(kind, what)``: ``("same", label)`` where a channel plays *curve*
    (a scale and an offset apart, but on its own channel) and keys where it does; ``("refit",
    label)`` where none plays it alone but one keys where it does (a turn the
    landing composed with another); else ``("off", why)``."""
    frames = frames_of(curve, lo, hi)
    want = curve.times()
    wanted = [curve.evaluate(t) for t in frames]
    swing = max(wanted) - min(wanted)
    keyed = None
    for label, times, play, own in channels:
        same_keys = len(times) == len(want) and all(abs(a - b) <= TIME for a, b in zip(times, want))
        played = [play(t) for t in frames]
        if not all(map(math.isfinite, played)):
            return "off", f"{label} plays no number"
        lo_v, hi_v = min(played), max(played)
        near = SHARE * (hi_v - lo_v) + 2e-6 * max(1.0, abs(lo_v), abs(hi_v))
        measured = curve.mapped_onto(frames, played, near) if swing > 0 or hi_v - lo_v <= near else None
        # Bug, fixed 2026-12-23: a channel that came back five times its numbers was the same.
        if own and not all(abs(a - b) <= near for a, b in zip(played, wanted)):
            if measured is not None:
                return "off", f"{label} plays it {measured[0]:.6g} times over, {measured[1]:.6g} on"
        if measured is not None and (swing > 0 or same_keys):
            if same_keys:
                return "same", label
            return "off", f"{label} keys {_short(times)}, not {_short(want)}"
        if same_keys and keyed is None:
            keyed = label
    if keyed is not None:
        return "refit", keyed
    return "off", "no channel plays it"


def _short(times: Sequence[float]) -> str:
    shown = ", ".join(f"{t:g}" for t in list(times)[:8])
    return f"[{shown}{', ...' if len(times) > 8 else ''}] ({len(times)})"


def tally(
    source: Dict[str, Dict[str, dict]],
    arrived: Callable[[str, str], Optional[List[Channel]]],
    lo: float,
    hi: float,
) -> Dict[str, object]:
    """A row's ``keys`` entry: how many of the source's curves arrived as
    they were (``same``), refit at their keys, or otherwise (``off``, the
    first :data:`LISTED` with why); a curve whose node did not arrive
    (``absent``, a rig's machinery) counts apart.

    Parameters:
        source: ``{node: {attr: KeyCurve data}}``.
        arrived: ``arrived(node, attr)``: the candidate channels, or None
            where the node did not arrive.
        lo, hi: The scene's range, measured over besides the keys.
    """
    counts = {"same": 0, "refit": 0, "off": 0, "absent": 0}
    off = []
    for node in sorted(source):
        for attr in sorted(source[node]):
            curve = ptk.KeyCurve.from_dict(source[node][attr])
            channels = arrived(node, attr)
            if channels is None:
                counts["absent"] += 1
                continue
            kind, what = verdict(curve, channels, lo, hi)
            counts[kind] += 1
            if kind == "off":
                off.append(f"{node}.{attr}: {what}")
    return dict(counts, off_at=off[:LISTED])


#: A channel's family: the attributes an axis conversion may swap it with.
FAMILIES = {
    "translate": ("translateX", "translateY", "translateZ"),
    "rotate": ("rotateX", "rotateY", "rotateZ"),
    "scale": ("scaleX", "scaleY", "scaleZ"),
}


def family(attr: str) -> Tuple[str, ...]:
    """The attributes *attr* may land on: its family's, its own first."""
    for name, members in FAMILIES.items():
        if attr in members:
            return (attr,) + tuple(m for m in members if m != attr)
    return (attr,)
