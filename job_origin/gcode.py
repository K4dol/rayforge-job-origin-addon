"""G-code rewriting that makes a job start at the current head position.

Kept free of Rayforge imports so that it can be tested on its own.
"""

import re

_MOTION = re.compile(r"^G0*[0-3](?!\d)")
_RETURN = re.compile(r"^G0+ ?X0(\.0*)? ?Y0(\.0*)?\s*(;.*)?$")


def start_at_head(gcode: str, point: tuple[float, float]) -> str:
    """Makes the current head position count as point for this job.

    G92 before the first move declares where the head is. The final return
    to the origin goes to point instead, and G92.1 clears the offset so that
    jogging and zeroing work as before. A soft reset (cancel) clears it too.
    """
    lines = gcode.rstrip().splitlines()
    first = next((i for i, li in enumerate(lines) if _MOTION.match(li)), None)
    if first is None:
        return gcode
    while lines and _RETURN.match(lines[-1]):
        lines.pop()
    xy = f"X{point[0]:.3f} Y{point[1]:.3f}"
    lines.insert(first, f"G92 {xy}")
    lines += ["M5", f"G0 {xy}", "G92.1"]
    return "\n".join(lines) + "\n"
