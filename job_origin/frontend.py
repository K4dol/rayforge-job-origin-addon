"""Starts jobs at the laser head's current position, like LightBurn.

The design stays where it is on the canvas. The G-code declares the head's
current position to be the chosen point of the design (G92), so framing and
lasering happen around the head, and the head returns there at the end.
"""

import json
import logging
import math
from dataclasses import replace
from gettext import gettext as _

from gi.repository import Gio, GLib

from rayforge.config import CONFIG_DIR
from rayforge.core.hooks import hookimpl
from rayforge.doceditor.transform_cmd import TransformCmd
from rayforge.machine.cmd import MachineCmd
from rayforge.machine.models.coordspace import MachineSpace
from rayforge.ui_gtk.action_registry import MenuPlacement
from rayforge.ui_gtk.canvas2d.elements.dot import DotElement

from .gcode import start_at_head

logger = logging.getLogger(__name__)

ADDON_NAME = "job_origin"
SETTINGS = CONFIG_DIR / "job_origin.json"
MODES = {
    "top_left": (_("Job origin: top left"), (0.0, 1.0)),
    "top_center": (_("Job origin: top center"), (0.5, 1.0)),
    "top_right": (_("Job origin: top right"), (1.0, 1.0)),
    "left_center": (_("Job origin: left center"), (0.0, 0.5)),
    "center": (_("Job origin: center"), (0.5, 0.5)),
    "right_center": (_("Job origin: right center"), (1.0, 0.5)),
    "bottom_left": (_("Job origin: bottom left"), (0.0, 0.0)),
    "bottom_center": (_("Job origin: bottom center"), (0.5, 0.0)),
    "bottom_right": (_("Job origin: bottom right"), (1.0, 0.0)),
    "canvas": (_("Job origin off: use canvas position"), None),
}
MARKER_PX = 16.0
MARKER_INTERVAL_MS = 200
# Off by default: installing the addon must not move anyone's jobs.
DEFAULT_MODE = "canvas"
PATCHED = ("_run_frame_action", "_run_send_action")
_originals = {}


def load_mode():
    try:
        mode = json.loads(SETTINGS.read_text())["start"]
        return mode if mode in MODES else DEFAULT_MODE
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_MODE


def save_mode(mode):
    SETTINGS.write_text(json.dumps({"start": mode}))


def is_trace_only(layer) -> bool:
    """Layers whose steps all run at 0 % power only trace an outline."""
    workflow = getattr(layer, "workflow", None)
    steps = [
        s
        for s in (workflow.steps if workflow else ())
        if getattr(s, "visible", True)
    ]
    return bool(steps) and all(getattr(s, "power", 1) == 0 for s in steps)


def machine_point(machine, doc, anchor):
    """The anchor of the visible design, in machine coordinates."""
    layers = [la for la in doc.layers if la.visible]
    items = [i for la in layers for i in la.get_content_items()]
    if not items:
        return None
    # A trace-only outline defines the piece; images may overhang it.
    outline = [
        i for la in layers if is_trace_only(la) for i in la.get_content_items()
    ]
    x0, y0, x1, y1 = TransformCmd.group_bbox_world(outline or items)
    world = (
        x0 + (x1 - x0) * anchor[0],
        y0 + (y1 - y0) * anchor[1],
        0.0,
        1.0,
    )
    matrix = MachineSpace.from_machine(machine).get_world_to_machine_matrix()
    return matrix @ world


def start_point(machine, doc, anchor):
    """The anchor of the visible design, in G-code coordinates."""
    layers = [la for la in doc.layers if la.visible]
    if any(la.wcs and la.wcs != machine.active_wcs for la in layers):
        raise ValueError(
            _(
                "A layer uses its own coordinate system. Switch the job "
                "origin off to send this job."
            )
        )
    point = machine_point(machine, doc, anchor)
    if point is None:
        return None
    to_command = MachineSpace.from_machine(
        machine
    ).get_machine_to_command_matrix(
        wcs_offset=machine.get_command_wcs_offset(),
        wcs_is_workarea_origin=machine.wcs_origin_is_workarea_origin,
    )
    point = to_command @ point
    return float(point[0]), float(point[1])


class StartMarker(DotElement):
    """Red ring with a centre dot at the chosen start point."""

    def draw(self, ctx):
        c = self.width / 2
        ctx.set_source_rgb(0.95, 0.0, 0.0)
        ctx.set_line_width(self.width * 0.14)
        ctx.arc(c, c, self.width * 0.42, 0.0, 2 * math.pi)
        ctx.stroke()
        ctx.arc(c, c, self.width * 0.16, 0.0, 2 * math.pi)
        ctx.fill()


def update_marker(marker, surface, doc, mode):
    """Moves the marker to the start point; redraws only on changes."""
    machine, anchor = surface.machine, MODES[mode][1]
    point = None
    if machine and anchor:
        point = machine_point(machine, doc, anchor)
    scale = abs(surface.get_view_scale()[0])
    children = surface.root.children
    if marker not in children:
        surface.root.add(marker)
    on_top = children[-1] is marker
    if not on_top:
        children.remove(marker)
        children.append(marker)
    if point is None or scale < 1e-9:
        state = None
    else:
        x, y = surface._machine_coords_to_canvas(
            float(point[0]), float(point[1])
        )
        size = MARKER_PX / scale
        state = (x - size / 2, y - size / 2, size)
    if on_top and state == getattr(marker, "start_state", False):
        return
    marker.start_state = state
    marker.set_visible(state is not None)
    if state:
        marker.set_size(state[2], state[2])
        marker.set_pos(state[0], state[1])
    surface.queue_draw()


def _wrap(original):
    async def action(self, artifact, machine, *args, **kwargs):
        anchor = MODES[load_mode()][1]
        point = anchor and start_point(machine, self._editor.doc, anchor)
        if not point:
            return await original(self, artifact, machine, *args, **kwargs)
        if not machine.driver.uses_gcode:
            raise ValueError(
                _("The job origin only works with G-code machines.")
            )

        driver = machine.driver
        run = type(driver).run

        async def run_at_head(encoded, *run_args, **run_kwargs):
            shifted = replace(encoded, text=start_at_head(encoded.text, point))
            return await run(driver, shifted, *run_args, **run_kwargs)

        driver.run = run_at_head
        try:
            return await original(self, artifact, machine, *args, **kwargs)
        finally:
            driver.__dict__.pop("run", None)

    return action


def patch_jobs():
    if _originals:
        return
    if not all(hasattr(MachineCmd, name) for name in PATCHED):
        logger.error("Job origin unavailable: the Rayforge API differs")
        return
    for name in PATCHED:
        _originals[name] = getattr(MachineCmd, name)
        setattr(MachineCmd, name, _wrap(_originals[name]))


@hookimpl
def on_unload():
    for name, original in _originals.items():
        setattr(MachineCmd, name, original)
    _originals.clear()


@hookimpl
def register_actions(action_registry):
    patch_jobs()
    if not _originals:
        return
    actions = {}

    def select(_action, _param, mode):
        save_mode(mode)
        for other, action in actions.items():
            action.set_state(GLib.Variant.new_boolean(other == mode))

    window = action_registry.window
    marker = StartMarker(0, 0, 1.0)

    def tick():
        if not _originals:  # Addon unloaded
            marker.set_visible(False)
            window.surface.queue_draw()
            return GLib.SOURCE_REMOVE
        try:
            mode = next(m for m, a in actions.items() if a.get_state().unpack())
            update_marker(marker, window.surface, window.doc_editor.doc, mode)
        except Exception:
            # Try again on the next tick, but log the problem only once.
            if not getattr(marker, "failed", False):
                logger.exception("Start point marker not updated")
            marker.failed = True
        return GLib.SOURCE_CONTINUE

    current = load_mode()
    for priority, (mode, (label, _anchor)) in enumerate(MODES.items()):
        name = f"job_origin_{mode}"
        action = Gio.SimpleAction.new_stateful(
            name, None, GLib.Variant.new_boolean(mode == current)
        )
        action.connect("activate", select, mode)
        actions[mode] = action
        action_registry.register(
            action_name=name,
            action=action,
            addon_name=ADDON_NAME,
            label=label,
            menu=MenuPlacement(menu_id="machine", priority=priority),
        )
    GLib.timeout_add(MARKER_INTERVAL_MS, tick)
