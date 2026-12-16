#
# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
import numpy as np

from sionna_rt_gui.selection import cir_stems, rx_power_dbm


def test_cir_stems():
    # a: [num_rx, num_rx_ant, num_tx, num_tx_ant, num_paths, num_time_steps]
    a = np.zeros((2, 1, 1, 2, 3, 1), dtype=complex)
    a[1, 0, 0, 0, :, 0] = [1.0, 0.5, 0.0]
    a[1, 0, 0, 1, :, 0] = [0.0, 0.5, 0.1]
    # tau: [num_rx, num_tx, num_paths] in seconds
    tau = np.zeros((2, 1, 3))
    tau[1, 0] = [100e-9, 0.0, 50e-9]

    delays_ns, power_db = cir_stems(a, tau, rx_index=1)
    # Sorted by delay; powers summed over tx antennas, relative to max.
    assert np.allclose(delays_ns, [0.0, 50.0, 100.0])
    assert np.allclose(
        power_db, [10 * np.log10(0.5), 10 * np.log10(0.01), 0.0]
    )

    # Receiver without paths and out-of-range index give empty stems.
    assert len(cir_stems(a, tau, rx_index=0)[0]) == 0
    assert len(cir_stems(a, tau, rx_index=5)[0]) == 0


def test_rx_power_dbm():
    # Two paths of amplitude 0.1, Tx power 30 dBm.
    a = np.zeros((1, 1, 1, 1, 2, 1), dtype=complex)
    a[0, 0, 0, 0, :, 0] = [0.1, 0.1]
    coherent, incoherent = rx_power_dbm(a, rx_index=0, tx_powers_dbm=[30.0])
    # In phase: |0.2|^2; incoherent: 2 * |0.1|^2.
    assert np.isclose(coherent, 30.0 + 20 * np.log10(0.2))
    assert np.isclose(incoherent, 30.0 + 10 * np.log10(0.02))

    # Opposite phase: coherent sum cancels.
    a[0, 0, 0, 0, :, 0] = [0.1, -0.1]
    coherent, incoherent = rx_power_dbm(a, rx_index=0, tx_powers_dbm=[30.0])
    assert coherent == float("-inf")
    assert np.isclose(incoherent, 30.0 + 10 * np.log10(0.02))
