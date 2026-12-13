#
# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
from __future__ import annotations

import io

import drjit as dr
import mitsuba as mi
import numpy as np
import matplotlib.colors
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects


class Normalize:
    """
    Minimal DrJit alternative to matplotlib.colors.Normalize.
    """

    def __init__(self, vmin: float, vmax: float):
        self.vmin = vmin
        self.vmax = vmax

    def __call__(self, value: mi.TensorXf) -> mi.TensorXf:
        return (value - self.vmin) / (self.vmax - self.vmin)


class DrColormap:
    def __init__(self, color_map: matplotlib.colors.Colormap):
        if not isinstance(color_map, matplotlib.colors.ListedColormap):
            raise NotImplementedError(
                f"color_map must be a matplotlib.colors.ListedColormap, found {type(color_map)}"
            )
        color_map._init()
        self.N = color_map.N
        self.lut = mi.Float(color_map._lut.ravel())
        self.idx_under = color_map._i_under
        self.idx_over = color_map._i_over

    def __call__(self, value: mi.TensorXf) -> mi.TensorXf:
        sh = value.shape
        value = value.array
        is_under = value < 0.0
        is_over = value >= 1.0
        quantized = dr.select(
            is_under,
            self.idx_under,
            dr.select(is_over, self.idx_over, mi.UInt32(value * self.N)),
        )
        # Note: indices of out-of-range values are mapped to valid indices, so we do want
        # to gather even those entries.
        colors = dr.gather(mi.Vector4f, self.lut, quantized)
        return mi.TensorXf(
            dr.ravel(colors),
            shape=(*sh, 4),
        )


def bin_boundaries(vmin: float, vmax: float, step: float | None) -> np.ndarray | None:
    """
    Boundaries of the discrete color bins covering [vmin, vmax] with the
    requested width, or None if discrete bins are disabled (step is None
    or not positive) or the range is empty.
    """
    if step is None or step <= 0 or vmax <= vmin:
        return None
    boundaries = np.arange(vmin, vmax, step, dtype=np.float64)
    boundaries = np.append(boundaries, vmax)
    return boundaries


def probe_cell_from_local(
    local_x: float, local_y: float, shape: tuple[int, int]
) -> tuple[int, int] | None:
    """
    Cell (row, col) of a planar radio map for a point in plane-local
    coordinates, where the plane spans [-1, 1] x [-1, 1] and row 0 is
    at local_y = -1. Returns None for points outside the plane.
    """
    height, width = shape
    if height <= 0 or width <= 0:
        return None
    if not (-1.0 <= local_x <= 1.0 and -1.0 <= local_y <= 1.0):
        return None
    col = min(int((local_x + 1.0) * 0.5 * width), width - 1)
    row = min(int((local_y + 1.0) * 0.5 * height), height - 1)
    return row, col


def bin_range(
    value: float, vmin: float, vmax: float, step: float | None
) -> tuple[float, float] | None:
    """
    Range [low, high] of the discrete color bin containing `value`,
    where bins of width `step` start at `vmin`. Returns None if bins
    are disabled or the value is outside [vmin, vmax].
    """
    if step is None or step <= 0 or not (vmin <= value < vmax):
        return None
    low = vmin + np.floor((value - vmin) / step) * step
    return float(low), float(min(low + step, vmax))


def _quantize_to_bin_center(
    values: mi.TensorXf, vmin: float, vmax: float, step: float
) -> mi.TensorXf:
    """
    Replace each value by the center of its bin, where bins of width
    `step` start at `vmin`. Values at or above `vmax` are kept as-is
    and values below `vmin` map to bin centers below the range, so the
    color map's under/over colors still apply to out-of-range values.
    The center of a partial last bin is clamped inside the range.
    """
    bin_index = dr.floor((values - vmin) / step)
    centers = vmin + (bin_index + 0.5) * step
    centers = dr.minimum(centers, vmax - 1e-3)
    return dr.select(values >= vmax, values, centers)


def _contour_mask(
    values: mi.TensorXf,
    opacity: mi.TensorXf,
    vmin: float,
    step: float,
) -> mi.TensorXf:
    """
    Mask (1.0 on contour cells, 0.0 elsewhere) of the cells where the
    value crosses a contour level, i.e. a multiple of `step` relative
    to `vmin`, towards the right or bottom neighbor cell. Only cells
    where both sides hold valid data are marked, so the outline of
    invalid (transparent) regions is not drawn.
    """
    height, width = values.shape
    if height == 0 or width == 0:
        return mi.TensorXf.zeros(shape=values.shape)

    bin_index = dr.floor((values.array - vmin) / step)
    valid = opacity.array

    indices = np.arange(height * width).reshape(height, width)
    right_indices = indices.copy()
    right_indices[:, :-1] = indices[:, 1:]
    down_indices = indices.copy()
    down_indices[:-1, :] = indices[1:, :]

    def gather(source, index_array):
        return dr.gather(mi.Float, source, mi.UInt32(index_array.ravel()))

    crosses_right = (
        (bin_index != gather(bin_index, right_indices))
        & (valid > 0.0)
        & (gather(valid, right_indices) > 0.0)
    )
    crosses_down = (
        (bin_index != gather(bin_index, down_indices))
        & (valid > 0.0)
        & (gather(valid, down_indices) > 0.0)
    )
    mask = dr.select(crosses_right | crosses_down, 1.0, 0.0)
    return mi.TensorXf(mask, shape=values.shape)


def radio_map_texture(
    rm_values: mi.TensorXf,
    db_scale: bool = True,
    rm_cmap: str | callable | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
    premultiply_alpha: bool = True,
    color_step_db: float | None = None,
    show_contours: bool = False,
    contour_step_db: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Build the RGB texture for a radio map.

    If `color_step_db` is positive, values are quantized into discrete
    color bins of that width [dB] (starting at `vmin`) instead of a
    continuous gradient. If `show_contours` is set and
    `contour_step_db` is positive, white contour lines are drawn where
    the value crosses a multiple of `contour_step_db` (relative to
    `vmin`). Both steps only apply when `db_scale` is enabled.
    """
    # Leave zero-valued regions as transparent
    valid = rm_values > 0.0
    opacity = mi.TensorXf(valid)

    # Color mapping of real values
    rm_values_db, normalizer, color_map = radio_map_color_mapping(
        rm_values, db_scale=db_scale, cmap=rm_cmap, vmin=vmin, vmax=vmax
    )
    # Effective vmin, which may have been computed from the data.
    vmin = normalizer.vmin

    values_for_color = rm_values_db
    if db_scale and color_step_db is not None and color_step_db > 0:
        values_for_color = _quantize_to_bin_center(
            rm_values_db, vmin, normalizer.vmax, color_step_db
        )

    texture = color_map(normalizer(values_for_color))
    # Eliminate alpha channel
    texture = texture[..., :3]
    # Colors from the color map are gamma-compressed, go back to linear
    texture = dr.srgb_to_linear(texture)

    if (
        db_scale
        and show_contours
        and contour_step_db is not None
        and contour_step_db > 0
    ):
        mask = _contour_mask(rm_values_db, opacity, vmin, contour_step_db)
        # Blend towards white (in linear space) on contour cells.
        texture = texture * (1.0 - mask[..., None]) + mask[..., None]

    if premultiply_alpha:
        # Pre-multiply alpha to avoid fringe
        texture *= opacity[..., None]

    return texture, opacity


def radio_map_color_mapping(
    radio_map: mi.TensorXf,
    db_scale: bool = True,
    cmap: str | callable | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
):
    """
    Prepare a Matplotlib color maps and normalizing helper based on the
    requested value scale to be displayed.
    Also applies the dB scaling to a copy of the radio map, if requested.

    Note that if vmin or vmax are not provided, they will be computed from
    the data, which requires a reduction.
    """
    valid = (radio_map > 0.0) & (dr.isfinite(radio_map))
    if db_scale:
        radio_map = dr.select(
            valid,
            10.0 * dr.log(radio_map) / dr.log(10.0),
            radio_map,
        )

    if (vmin is None) or (vmax is None):
        any_valid = dr.any(valid)
    if vmin is None:
        vmin = dr.min(radio_map[valid]) if any_valid else 0
    if vmax is None:
        vmax = dr.min(radio_map[valid]) if any_valid else 0

    normalizer = Normalize(vmin=vmin, vmax=vmax)

    # Make sure that invalid values are outside the color map range.
    radio_map = dr.select(valid, radio_map, vmin - 1)

    if cmap is None:
        color_map = matplotlib.colormaps.get_cmap("viridis")
    elif isinstance(cmap, str):
        color_map = matplotlib.colormaps.get_cmap(cmap)
    else:
        raise TypeError(f"Unsupported `cmap` type: {type(cmap)}")

    color_map = DrColormap(color_map)
    return radio_map, normalizer, color_map


def radio_map_colorbar_to_image(
    cmap: str,
    vmin: float,
    vmax: float,
    dpi: int = 100,
    color_step_db: float | None = None,
    unit: str = "dB",
) -> np.ndarray:
    """
    Returns a numpy array of the colorbar image in linear floating point RGBA format,
    with premultiplied alpha.

    If `color_step_db` is positive, the colorbar shows the same discrete
    color bins as the radio map texture, with ticks on the bin
    boundaries.
    """

    fig = plt.figure(figsize=(6, 0.2), dpi=dpi)
    ax = fig.add_axes([0.01, 0.01, 0.98, 0.8])

    boundaries = bin_boundaries(vmin, vmax, color_step_db)
    if boundaries is not None:
        # One color per bin, sampled at the same bin centers that the
        # texture quantization uses, so colors match between the radio
        # map and the colorbar.
        base_cmap = matplotlib.colormaps.get_cmap(cmap)
        centers = vmin + (np.arange(len(boundaries) - 1) + 0.5) * color_step_db
        centers = np.minimum(centers, vmax - 1e-3)
        discrete_cmap = matplotlib.colors.ListedColormap(
            base_cmap((centers - vmin) / (vmax - vmin))
        )
        colorbar = matplotlib.colorbar.Colorbar(
            ax=ax,
            cmap=discrete_cmap,
            norm=matplotlib.colors.BoundaryNorm(boundaries, discrete_cmap.N),
            boundaries=boundaries,
            orientation="horizontal",
        )
        # Label at most about 11 boundaries to keep the labels readable.
        stride = max(1, int(np.ceil((len(boundaries) - 1) / 10)))
        ticks = boundaries[::stride]
        if ticks[-1] != boundaries[-1]:
            ticks = np.append(ticks, boundaries[-1])
        colorbar.set_ticks(ticks)
    else:
        _ = matplotlib.colorbar.Colorbar(
            ax=ax,
            cmap=cmap,
            norm=matplotlib.colors.Normalize(vmin=vmin, vmax=vmax),
            orientation="horizontal",
        )

    # Adjust text color, size, and add outline
    ax.tick_params(labelcolor="black", grid_color="black", which="both", labelsize=14)
    for spine in ax.spines.values():
        spine.set_color("white")
    for label in ax.get_xticklabels():
        label.set_path_effects(
            [
                path_effects.withStroke(linewidth=4, foreground="white"),
            ]
        )

    # Add unit label
    unit_text = ax.text(
        1.02,
        0.5,
        unit,
        transform=ax.transAxes,
        fontsize=14,
        color="black",
        verticalalignment="center",
        horizontalalignment="left",
    )
    unit_text.set_path_effects(
        [path_effects.withStroke(linewidth=3, foreground="white")]
    )

    renderer = fig.canvas.get_renderer()
    tight_bbox = fig.get_tightbbox(renderer)

    with io.BytesIO() as buff:
        fig.savefig(
            buff, format="raw", bbox_inches="tight", pad_inches=0.1, transparent=True
        )
        buff.seek(0)
        data = np.frombuffer(buff.getvalue(), dtype=np.uint8)
    plt.close(fig)

    w, h = (tight_bbox.width + 0.2) * dpi, (tight_bbox.height + 0.2) * dpi
    data = data.reshape((int(h), int(w), 4)).copy()

    data = (data / 255.0).astype(np.float32)
    data[..., :3] *= data[..., 3:4]
    return data
