"""Native multi-lens hierarchical Kepler positions from PARAMETER fields.

Returns event-plane positions in total Einstein radii. This is a private geometry
component, not a BAGLE model or a finite-source lensing implementation.
"""

import numpy as np
from moving import ZERO_MJD, kepler_axis


def lens_hierarchy(row):
    n = int(row.NLens) - 1
    mass = np.array([row[f"Planet_{i}_mass"] for i in range(n)], float)
    size = np.array([row[f"Planet_{i}_a"] for i in range(n)], float)
    typ = np.array([row[f"Planet_{i}_orbtype"] for i in range(n)], int)
    if (
        n not in (2, 3)
        or not np.isfinite(mass).all()
        or np.any(mass <= 0)
        or not np.isfinite(size).all()
        or np.any(size <= 0)
    ):
        raise ValueError("invalid multi-lens masses or semimajor axes")
    if np.sum(typ == -1) > 1 or (np.any(typ == 3) and typ[0] in (-1, 3)):
        raise ValueError("unsupported companion layout")
    order = np.argsort(size, kind="stable")
    coeff = np.zeros((n + 1, n))
    rates = np.zeros(n)
    moons = [i for i in order if typ[i] == 3]
    mb = mass[0]
    inside_moons = []
    for i in moons:
        q = mass[i] / mb
        coeff[i + 1, i] += 1 / (1 + q)
        coeff[1, i] -= q / (1 + q)
        for j in inside_moons:
            coeff[j + 1, i] -= q / (1 + q)
        mb += mass[i]
        rates[i] = 360 / np.sqrt(size[i] ** 3 / mb)
        inside_moons.append(i)
    moon_mass = mb
    mb = float(row.Lens_Mass)
    for pos, i in enumerate(order):
        if typ[i] == 3:
            continue
        m = moon_mass if moons and typ[i] != -1 else mass[i]
        q = m / mb
        coeff[i + 1, i] += 1 / (1 + q)
        coeff[0, i] -= q / (1 + q)
        if moons and typ[i] != -1:
            for j in moons:
                coeff[j + 1, i] += 1 / (1 + q)
        for j in order[:pos]:
            if typ[j] != 3:
                coeff[j + 1, i] -= q / (1 + q)
                # Preserve the inspected generator's literal jdx==1 condition.
                if j == 1:
                    for k in moons:
                        coeff[k + 1, i] -= q / (1 + q)
        mb += m
        rates[i] = 360 / np.sqrt(size[i] ** 3 / mb)
    axes = []
    for i in range(n):
        r = row.copy()
        for key in ("a", "e", "I", "L0", "w", "O"):
            r["Planet_0_" + key] = row[f"Planet_{i}_{key}"]
        r["Planet_0_dL"] = rates[i]
        axes.append(kepler_axis(r))

    def positions(t):
        vectors = np.stack([a(t) for a in axes], axis=1)
        return np.einsum("ij,tjk->tik", coeff, vectors)

    star = np.flatnonzero(typ == -1)
    if not len(star):
        classification = "single_star_moons" if moons else "single_star_planets"
    elif order[-1] == star[0]:
        classification = "distant_binary"
    elif next(i for i in order if typ[i] != 3) == star[0]:
        classification = "circumbinary"
    else:
        classification = "mixed_binary"
    return positions, {
        "order": order.tolist(),
        "types": typ.tolist(),
        "classification": classification,
        "rates_deg_per_year": rates.tolist(),
        "coefficients": coeff.tolist(),
    }
