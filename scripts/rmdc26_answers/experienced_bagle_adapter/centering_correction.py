"""Describe the Experienced binary-lens COM correction without changing truth.

The corrected trajectory reproduces the released binary curves with one
primary-to-COM translation. Its parallax and orbit references must stay at the
original tref, even though its closest-approach time changes.
"""

import numpy as np


def corrected_trajectory(row):
    """Return corrected t0/u0 and the extra event-frame displacement.

    t0 uses simulation days and u0 retains Gulls' right-of-motion sign.
    The vector from lens 1 to lens 2 is the answer table's reference vector,
    in total-system Einstein radii. No photometry is fitted.
    """
    if int(row.NLens) != 2:
        raise ValueError("the duplicate COM shift is specific to two lenses")
    q = float(row.Planet_0_q)
    delta = -q / (1 + q) * np.array([row.Planet_0_x0, row.Planet_0_y0])
    angle = np.deg2rad(row.alpha)
    direction = np.array([np.cos(angle), np.sin(angle)])
    right = np.array([direction[1], -direction[0]])
    return (float(row.t0lens1 - row.tE_ref * (delta @ direction)), float(row.u0lens1 + delta @ right), delta)
