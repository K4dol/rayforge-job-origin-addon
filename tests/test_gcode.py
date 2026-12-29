"""Tests for the G-code rewriting; plain Python, no Rayforge needed."""

import re
import unittest

from job_origin.gcode import start_at_head, start_at_head_mapped

JOB = """\
G21 ;Set units to mm
G90 ;Absolute positioning
G54
T0
G0 X260.83 Y231.32
M4 S10
G1 Y431.32 F6000
M5
M5 ;Ensure laser is off
G0 X0 Y0 ;Return to origin
"""


def simulate(gcode, head, wcs=(0.0, 0.0)):
    """Machine positions of all moves on a GRBL with G54 and G92."""
    pos, g92, moves = list(head), [0.0, 0.0], []
    for line in gcode.splitlines():
        line = line.split(";")[0].strip()
        words = dict(re.findall(r"([XY])(-?[\d.]+)", line))
        if line.startswith("G92.1"):
            g92 = [0.0, 0.0]
        elif line.startswith("G92"):
            for i, axis in enumerate("XY"):
                g92[i] = pos[i] - wcs[i] - float(words[axis])
        elif re.match(r"G[0-3]\b", line):
            for i, axis in enumerate("XY"):
                if axis in words:
                    pos[i] = float(words[axis]) + wcs[i] + g92[i]
            moves.append(tuple(round(v, 3) for v in pos))
    return moves, g92


class StartAtHeadTest(unittest.TestCase):
    def test_job_runs_around_the_head_and_returns(self):
        head = (100.0, 50.0)
        out = start_at_head(JOB, (273.33, 231.32))  # bottom centre
        moves, g92 = simulate(out, head)
        self.assertEqual(moves[0], (87.5, 50.0))  # bottom left corner
        self.assertEqual(moves[1], (87.5, 250.0))
        self.assertEqual(moves[-1], head)
        self.assertEqual(g92, [0.0, 0.0])

    def test_wcs_offset_does_not_matter(self):
        out = start_at_head(JOB, (273.33, 231.32))
        moves, _g92 = simulate(out, (100.0, 50.0), wcs=(30.0, 40.0))
        self.assertEqual(moves[0], (87.5, 50.0))

    def test_g92_comes_after_setup_and_before_first_move(self):
        lines = start_at_head(JOB, (1, 2)).splitlines()
        self.assertEqual(lines[4], "G92 X1.000 Y2.000")
        self.assertTrue(lines[5].startswith("G0 X260.83"))
        self.assertNotIn("G0 X0 Y0 ;Return to origin", lines)
        self.assertEqual(lines[-3:], ["M5", "G0 X1.000 Y2.000", "G92.1"])

    def test_gcode_without_moves_is_unchanged(self):
        self.assertEqual(start_at_head("G21\nM5\n", (1, 2)), "G21\nM5\n")

    def test_g90_and_g92_lines_are_no_moves(self):
        lines = start_at_head("G90\nG92.1\nG1 X5\n", (0, 0)).splitlines()
        self.assertEqual(lines[2], "G92 X0.000 Y0.000")

    def test_every_old_line_keeps_its_place(self):
        text, new_lines = start_at_head_mapped(JOB, (1, 2))
        old, new = JOB.splitlines(), text.splitlines()
        self.assertEqual(len(new_lines), len(old))
        for i, line in enumerate(old[:-1]):
            self.assertEqual(new[new_lines[i]], line)
        # The dropped return move is done when the new one is.
        self.assertEqual(new[new_lines[-1]], "G0 X1.000 Y2.000")


if __name__ == "__main__":
    unittest.main()
