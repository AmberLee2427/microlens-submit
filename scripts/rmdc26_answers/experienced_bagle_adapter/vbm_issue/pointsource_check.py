"""Independent point-source check: find all images of the 3-point-mass lens
equation by Newton iteration (mpmath, 50 digits) from a dense set of starts,
then sum |det J|^-1 and the magnification-weighted image centroid.
Masses are q_i / sum(q) (Einstein radius of the total mass)."""

import json
import sys

import mpmath as mp
import numpy as np

mp.mp.dps = 50


def solve(case):
    z = [mp.mpc(x, y) for x, y in case["lens"]]
    q = [mp.mpf(v) for v in case["q"]]
    m = [v / sum(q) for v in q]
    w = mp.mpc(*case["source_xy"])
    # lens equation: w = zeta - sum m_i / conj(zeta - z_i)
    f = lambda t: t - sum(mi / mp.conj(t - zi) for mi, zi in zip(m, z)) - w

    def jac(t):
        d = sum(mi / mp.conj(t - zi) ** 2 for mi, zi in zip(m, z))  # d(conj-term)/d conj(t)
        return d

    starts = []
    for c in [w] + z:
        for r in [1e-6, 1e-4, 1e-3, 1e-2, 0.03, 0.1, 0.3, 1, 2]:
            for k in range(24):
                starts.append(c + r * mp.expj(2 * mp.pi * k / 24))
    imgs = []
    for t in starts:
        for _ in range(200):
            # Newton for f(t)=0 with f = t - g(conj t) - w ; df/dt = 1, df/dconj(t) = d
            F = f(t)
            d = jac(t)
            # solve dt + d*conj(dt) = -F
            det = 1 - abs(d) ** 2
            if det == 0:
                break
            dt = (-F + d * mp.conj(F)) / det
            t += dt
            if abs(dt) < mp.mpf(10) ** -40:
                break
        if abs(f(t)) < mp.mpf(10) ** -35 and all(abs(t - u) > 1e-20 for u in imgs):
            imgs.append(t)
    mus = [1 / abs(1 - abs(jac(t)) ** 2) for t in imgs]
    A = sum(mus)
    c = sum(mu * t for mu, t in zip(mus, imgs)) / A
    return dict(id=case["id"], n_images=len(imgs), magnification=float(A), centroid=[float(c.real), float(c.imag)])


cases = [c for c in json.load(open(sys.argv[1])) if c["id"] in sys.argv[2:]]
for c in cases:
    print(json.dumps(solve(c)), flush=True)
