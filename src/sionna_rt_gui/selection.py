#
# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
from __future__ import annotations

from enum import Enum

import drjit as dr
import mitsuba as mi
import numpy as np
import polyscope as ps
import polyscope.imgui as psim
from sionna import rt
from sionna.rt.utils.geometry import rotation_matrix

from .animation import trajectory_gui
from .config import DEFAULT_SLICE_PLANE_NAME
from .sionna_utils import set_or_update_radio_devices_polyscope


class SelectionType(Enum):
    Transmitter = "Transmitter"
    Receiver = "Receiver"
    RadioMap = "Radio map"
    Path = "Path"
    Mesh = "Mesh"


GIZMO_SCALE = 40


def vec_str(vec: np.ndarray) -> str:
    vec = vec.squeeze()
    return f"({vec[0]:.2f}, {vec[1]:.2f}, {vec[2]:.2f})"


def cir_stems(
    a: np.ndarray, tau: np.ndarray, rx_index: int
) -> tuple[np.ndarray, np.ndarray]:
    """
    Stem data for a CIR plot of one receiver.

    `a` is the complex channel coefficients with shape
    [num_rx, num_rx_ant, num_tx, num_tx_ant, num_paths, num_time_steps]
    and `tau` the path delays [s] with shape [num_rx, num_tx, num_paths],
    as returned by `Paths.cir()`. Powers are summed over antenna
    elements and time steps. Returns (delays [ns], power [dB] relative
    to the strongest path), sorted by delay, with invalid paths removed.
    """
    if a.ndim != 6 or tau.ndim != 3 or rx_index >= a.shape[0]:
        return np.empty(0), np.empty(0)
    # Sum power over rx antennas, tx antennas and time steps:
    # [num_tx, num_paths]
    power = np.sum(np.abs(a[rx_index]) ** 2, axis=(0, 2, 4))
    delays = tau[rx_index]
    if power.shape != delays.shape:
        return np.empty(0), np.empty(0)
    power = power.ravel()
    delays = delays.ravel()
    valid = np.isfinite(delays) & np.isfinite(power) & (power > 0)
    if not np.any(valid):
        return np.empty(0), np.empty(0)
    delays = delays[valid] * 1e9
    power_db = 10.0 * np.log10(power[valid])
    power_db -= np.max(power_db)
    order = np.argsort(delays)
    return delays[order], power_db[order]


def rx_power_dbm(
    a: np.ndarray, rx_index: int, tx_powers_dbm: list[float]
) -> tuple[float, float] | None:
    """
    (coherent, incoherent) received power [dBm] for one receiver.

    `a` has shape [num_rx, num_rx_ant, num_tx, num_tx_ant, num_paths,
    num_time_steps] as returned by `Paths.cir()` (first time step is
    used). The coherent power sums the complex coefficients over tx
    antennas and paths before squaring, i.e. it is the received power
    at the carrier frequency including multipath interference. The
    incoherent power sums the per-path powers instead. Powers from
    different transmitters are added incoherently, and the result is
    averaged over rx antennas.
    """
    if a.ndim != 6 or rx_index >= a.shape[0]:
        return None
    if len(tx_powers_dbm) != a.shape[2]:
        return None
    # [num_rx_ant, num_tx, num_tx_ant, num_paths]
    coeffs = a[rx_index, :, :, :, :, 0]
    coherent_mw = 0.0
    incoherent_mw = 0.0
    for tx_index, power_dbm in enumerate(tx_powers_dbm):
        # Transmitter.power_dbm may be a 1-element array.
        power_dbm = float(np.asarray(power_dbm, dtype=float).ravel()[0])
        tx_power_mw = 10.0 ** (power_dbm / 10.0)
        # Coherent sum over tx antennas and paths, per rx antenna.
        h = np.sum(coeffs[:, tx_index], axis=(1, 2))
        coherent_mw += tx_power_mw * float(np.mean(np.abs(h) ** 2))
        incoherent_mw += tx_power_mw * float(
            np.mean(np.sum(np.abs(coeffs[:, tx_index]) ** 2, axis=(1, 2)))
        )
    if coherent_mw <= 0 and incoherent_mw <= 0:
        return None
    coherent_dbm = (
        10.0 * np.log10(coherent_mw) if coherent_mw > 0 else float("-inf")
    )
    incoherent_dbm = (
        10.0 * np.log10(incoherent_mw)
        if incoherent_mw > 0
        else float("-inf")
    )
    return float(coherent_dbm), float(incoherent_dbm)


def _cir_plot_gui(gui: "SionnaRtGui", rd: rt.Receiver):
    """CIR stem plot for the selected receiver, if paths are available."""
    if gui.paths is None:
        psim.Text("Compute paths to show the CIR.")
        return

    # Reuse the CIR computed with the paths if available; otherwise
    # compute it from the retained paths and cache it until the paths
    # object is replaced.
    if gui.paths_cir is not None:
        a, tau = gui.paths_cir
    elif getattr(gui, "_cir_cache_paths", None) is gui.paths:
        a, tau = gui._cir_cache
    else:
        a, tau = gui.paths.cir(normalize_delays=True, out_type="numpy")
        gui._cir_cache_paths = gui.paths
        gui._cir_cache = (a, tau)

    receiver_names = list(gui.scene._receivers.keys())
    if rd.name not in receiver_names:
        psim.Text("CIR: receiver not in scene.")
        return
    delays_ns, power_db = cir_stems(a, tau, receiver_names.index(rd.name))
    if len(delays_ns) == 0:
        psim.Text("CIR: no paths to this receiver.")
        return

    # --- Stem plot drawn with the window draw list
    width = psim.GetContentRegionAvail()[0]
    height = 160.0 * gui.ui_scale
    origin_x, origin_y = psim.GetCursorScreenPos()
    psim.Dummy((width, height))
    draw_list = psim.GetWindowDrawList()

    margin_left = 34.0 * gui.ui_scale
    margin_bottom = 18.0 * gui.ui_scale
    margin_top = 6.0 * gui.ui_scale
    margin_right = 6.0 * gui.ui_scale
    plot_x0 = origin_x + margin_left
    plot_x1 = origin_x + width - margin_right
    plot_y0 = origin_y + margin_top
    plot_y1 = origin_y + height - margin_bottom

    max_delay = max(float(delays_ns[-1]), 1.0)
    min_power = min(-40.0, float(np.min(power_db)))

    def to_screen(delay_ns: float, power: float) -> tuple[float, float]:
        x = plot_x0 + (delay_ns / max_delay) * (plot_x1 - plot_x0)
        y = plot_y1 - ((power - min_power) / (0.0 - min_power)) * (
            plot_y1 - plot_y0
        )
        return x, y

    axis_color = 0xFF808080
    stem_color = 0xFFD8B000  # cyan-ish in ABGR
    text_color = 0xFFC0C0C0
    draw_list.AddRect(
        (plot_x0, plot_y0), (plot_x1, plot_y1), axis_color, 0.0, 0, 1.0
    )
    for delay_ns, power in zip(delays_ns, power_db):
        x, y = to_screen(float(delay_ns), float(power))
        draw_list.AddLine((x, plot_y1), (x, y), stem_color, 1.5)
        draw_list.AddCircleFilled((x, y), 2.5 * gui.ui_scale, stem_color)
    draw_list.AddText(
        (origin_x, plot_y0 - 2.0 * gui.ui_scale), text_color, "0 dB"
    )
    draw_list.AddText(
        (origin_x, plot_y1 - 12.0 * gui.ui_scale),
        text_color,
        f"{min_power:.0f}",
    )
    draw_list.AddText(
        (plot_x0, plot_y1 + 2.0 * gui.ui_scale), text_color, "0"
    )
    max_label = f"{max_delay:.0f} ns"
    draw_list.AddText(
        (
            plot_x1 - psim.CalcTextSize(max_label)[0],
            plot_y1 + 2.0 * gui.ui_scale,
        ),
        text_color,
        max_label,
    )
    psim.Text(
        f"{len(delays_ns)} paths, max delay {max_delay:.0f} ns "
        f"(relative delay / relative power)"
    )
    tx_powers_dbm = [
        tx.power_dbm for tx in gui.scene._transmitters.values()
    ]
    powers = rx_power_dbm(a, receiver_names.index(rd.name), tx_powers_dbm)
    if powers is not None:
        coherent_dbm, incoherent_dbm = powers
        tx_powers_str = ", ".join(
            f"{float(np.asarray(p, dtype=float).ravel()[0]):.1f}"
            for p in tx_powers_dbm
        )
        psim.Text(
            f"Rx power: {coherent_dbm:.1f} dBm (coherent), "
            f"{incoherent_dbm:.1f} dBm (incoherent)"
        )
        psim.Text(f"(Tx power: {tx_powers_str} dBm)")


def selection_gui(
    gui: "SionnaRtGui",
    selected_object: rt.SceneObject | None,
    selected_type: SelectionType | None,
):
    if selected_object is None:
        return

    # Place window in the top-right corner of the screen
    window_resolution = ps.get_window_size()
    w, h = 375, 480
    psim.SetNextWindowSize(
        (w * gui.ui_scale, h * gui.ui_scale), psim.ImGuiCond_FirstUseEver
    )
    # Top right corner
    window_pos = (
        window_resolution[0] - (w + 10) * gui.ui_scale,
        10 * gui.ui_scale,
    )
    psim.SetNextWindowPos(window_pos, psim.ImGuiCond_FirstUseEver)

    _, keep_selection = psim.Begin("Selection##sionna", open=True)

    if not keep_selection:
        psim.End()
        gui.clear_selection()
        return

    rd_update_needed = False
    is_transmitter = selected_type == SelectionType.Transmitter
    if selected_type in (SelectionType.Transmitter, SelectionType.Receiver):
        rd = selected_object
        array = gui.scene.tx_array if is_transmitter else gui.scene.rx_array
        pattern = array.antenna_pattern

        changed, rd.color = psim.ColorEdit3(
            f"{selected_type.value} '{selected_object.name}'\n",
            rd.color,
            psim.ImGuiColorEditFlags_NoInputs,
        )
        rd_update_needed |= changed

        psim.SameLine()
        # "Remove" button (right-aligned)
        bw = 80
        psim.SetCursorPosX(
            psim.GetCursorPosX() + psim.GetContentRegionAvail()[0] - bw - 5
        )
        pressed_del = not psim.IsAnyItemActive() and psim.IsKeyPressed(
            psim.ImGuiKey_Delete, repeat=False
        )
        if psim.Button("Remove", (bw, 0)) or pressed_del:
            gui.remove_object(selected_object, selected_type)
            rd_update_needed = True
            gui.clear_selection()

        psim.NewLine()

        # TODO: do not trigger constant GPU -> CPU transfers
        if psim.TreeNodeEx(
            "Characteristics:##selection", psim.ImGuiTreeNodeFlags_DefaultOpen
        ):
            psim.Text(
                f"Position [m]: {vec_str(rd.position.numpy())}\n"
                f"Orientation (angles): {vec_str(rd.orientation.numpy())}\n"
                f"Velocity [m/s]: {vec_str(rd.velocity.numpy())}\n"
                + (f"Transmit power [W]: {rd.power[0]:.2f}\n" if is_transmitter else "")
            )
            psim.TreePop()

        psim.Spacing()
        if psim.TreeNodeEx(
            "Antenna array:##selection", psim.ImGuiTreeNodeFlags_DefaultOpen
        ):
            psim.Text(
                f"Type: {type(array).__name__}\n"
                f"Array size: {dr.width(array.normalized_positions)}\n"
                f"Pattern: {type(pattern).__name__}\n"
            )

            psim.TreePop()

        psim.Spacing()
        if psim.TreeNodeEx(
            "Animation:##selection", psim.ImGuiTreeNodeFlags_DefaultOpen
        ):
            trajectory_gui(gui, selected_object)
            psim.TreePop()

        if not is_transmitter:
            psim.Spacing()
            if psim.TreeNodeEx(
                "CIR:##selection", psim.ImGuiTreeNodeFlags_DefaultOpen
            ):
                _cir_plot_gui(gui, rd)
                psim.TreePop()

        # --- Transformation gizmo
        # Check that the selection wasn't cleared before updating the gizmo.
        if gui.selected_object is not None:
            # TODO: make RD's orientation visible while the gizmo is shown.
            if not ps.has_point_cloud("Gizmo"):
                struct = ps.register_point_cloud(
                    "Gizmo", rd.position.numpy().T, enabled=False
                )
                gizmo = struct.get_transformation_gizmo()
                gizmo.set_enabled(True)
                gizmo.set_allow_scaling(False)
                struct.set_ignore_slice_plane(DEFAULT_SLICE_PLANE_NAME, True)
            else:
                struct = ps.get_point_cloud("Gizmo")

            to_world = struct.get_transform()

            # Gizmo moved since the last frame
            if (gui.prev_gizmo_to_world is not None) and not np.allclose(
                gui.prev_gizmo_to_world, to_world
            ):
                # Apply transform to the selected object
                rd.position = mi.Point3f(to_world[:3, -1])
                target = to_world[:3, -1] + (
                    to_world[:3, 0] / np.linalg.norm(to_world[:3, 0])
                )
                rd.look_at(target)
                # For debugging:
                # ps.register_point_cloud("Gizmo target", target[None, :], color=(1, 0, 1))
                dr.make_opaque(rd.position, rd.orientation)
                rd_update_needed = True

            else:
                # Reset position & orientation of gizmo to match the selected object
                to_world = np.eye(4)
                to_world[:3, :3] = rotation_matrix(rd.orientation).numpy()[..., 0]
                to_world[:3, -1] = rd.position.numpy().squeeze()
                struct.set_transform(to_world)

            gui.prev_gizmo_to_world = to_world

    psim.Spacing()

    if rd_update_needed:
        # TODO: auto-pause animation if animated object was moved?

        set_or_update_radio_devices_polyscope(
            gui.scene.transmitters if is_transmitter else gui.scene.receivers,
            is_transmitter=is_transmitter,
            gui=gui,
        )
        if is_transmitter:
            # Note: receivers don't affect radio maps.
            gui.reset_radio_map()

        if gui.cfg.paths.auto_update:
            gui.update_paths(clear_first=True, show=True)

    psim.End()
