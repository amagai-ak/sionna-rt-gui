#
# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
import drjit as dr
import mitsuba as mi
import numpy as np
import pytest

from sionna_rt_gui.rm_utils import (
    bin_boundaries,
    bin_range,
    probe_cell_from_local,
    radio_map_texture,
    radio_map_colorbar_to_image,
)


def _texture_from_db(values_db, **kwargs):
    values = mi.TensorXf(
        np.power(10.0, np.asarray(values_db, dtype=np.float64) / 10.0).astype(
            np.float32
        )
    )
    texture, alpha = radio_map_texture(
        values, db_scale=True, rm_cmap="viridis", vmin=-100, vmax=-50, **kwargs
    )
    return texture.numpy(), alpha.numpy()


@pytest.mark.parametrize("db_scale", [True, False])
def test_radio_map_texture(db_scale: bool):
    rng = dr.random.Philox4x32Generator(seed=1234)

    rm_values = rng.uniform(mi.TensorXf, shape=(100, 100))
    texture, alpha = radio_map_texture(
        rm_values, db_scale=db_scale, rm_cmap="magma", vmin=-100, vmax=0
    )
    assert texture.shape == (100, 100, 3)
    assert alpha.shape == (100, 100)


def test_colorbar_image():
    image = radio_map_colorbar_to_image(cmap="magma", vmin=-100, vmax=0, dpi=100)
    assert image.shape == (66, 672, 4)
    assert np.mean(image[:, :, :3]) > 0.15
    assert np.mean(image[:, :, -1]) > 0.3


def test_bin_boundaries():
    assert bin_boundaries(-100, -50, None) is None
    assert bin_boundaries(-100, -50, 0) is None
    np.testing.assert_array_equal(
        bin_boundaries(-100, -50, 10), [-100, -90, -80, -70, -60, -50]
    )
    # A partial last bin still ends exactly at vmax.
    np.testing.assert_array_equal(
        bin_boundaries(-100, -52, 10), [-100, -90, -80, -70, -60, -52]
    )


def test_radio_map_texture_discrete_bins():
    # -99 and -96 dB fall into the same 5 dB bin starting at vmin=-100,
    # while -94 dB falls into the next bin.
    texture, _ = _texture_from_db([[-99, -96, -94]], color_step_db=5.0)
    np.testing.assert_allclose(texture[0, 0], texture[0, 1])
    assert not np.allclose(texture[0, 1], texture[0, 2])

    # Without a color step, all three colors differ (continuous).
    texture, _ = _texture_from_db([[-99, -96, -94]])
    assert not np.allclose(texture[0, 0], texture[0, 1])


def test_radio_map_texture_contours():
    # Contour levels every 10 dB from vmin=-100: every cell except the
    # bottom-right one borders a cell in another contour band and is
    # drawn white.
    texture, alpha = _texture_from_db(
        [[-100, -99], [-90, -80]],
        color_step_db=5.0,
        show_contours=True,
        contour_step_db=10.0,
    )
    np.testing.assert_allclose(alpha, 1.0)
    np.testing.assert_allclose(texture[0, 0], 1.0)
    np.testing.assert_allclose(texture[0, 1], 1.0)
    np.testing.assert_allclose(texture[1, 0], 1.0)
    assert not np.allclose(texture[1, 1], 1.0)


def test_probe_cell_from_local():
    shape = (10, 20)  # (rows, cols)
    assert probe_cell_from_local(-1.0, -1.0, shape) == (0, 0)
    assert probe_cell_from_local(1.0, 1.0, shape) == (9, 19)
    assert probe_cell_from_local(0.0, 0.0, shape) == (5, 10)
    assert probe_cell_from_local(-0.5, 0.5, shape) == (7, 5)
    assert probe_cell_from_local(1.1, 0.0, shape) is None
    assert probe_cell_from_local(0.0, -1.1, shape) is None


def test_bin_range():
    assert bin_range(-85.3, -120, -50, 5.0) == (-90.0, -85.0)
    assert bin_range(-120, -120, -50, 5.0) == (-120.0, -115.0)
    # Partial last bin ends at vmax.
    assert bin_range(-51, -120, -50, 5.0) == (-55.0, -50.0)
    assert bin_range(-49, -120, -50, 5.0) is None
    assert bin_range(-121, -120, -50, 5.0) is None
    assert bin_range(-85.3, -120, -50, 0) is None
    assert bin_range(-85.3, -120, -50, None) is None


def test_discrete_colorbar_image():
    image = radio_map_colorbar_to_image(
        cmap="viridis", vmin=-150, vmax=-50, dpi=100, color_step_db=5.0
    )
    assert image.ndim == 3
    assert image.shape[2] == 4
    assert np.mean(image[:, :, :3]) > 0.15
    assert np.mean(image[:, :, -1]) > 0.3
