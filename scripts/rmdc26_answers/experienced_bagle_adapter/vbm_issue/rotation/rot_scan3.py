import importlib.metadata
import math
import sys

import numpy as np
import VBMicrolensing

RHO = 3e-4
Y = (0.5501240, -0.5203780)


def rot(x, y, p):
    return x * math.cos(p) - y * math.sin(p), x * math.sin(p) + y * math.cos(p)


def mk(tol):
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.Tol, v.RelTol, v.a1 = tol, tol / 100, 0.0
    return v


v4, v7 = mk(1e-4), mk(1e-7)
for f in map(float, sys.argv[2:]):
    L = [(0.0, 0.0, 1.0), (-4.5, -1.0, 4e-4), (-3600.0 * f, 4350.0 * f, 3.3)]

    def mag(v, phi):
        g = []
        for x, y, q in L:
            g += [*rot(x, y, phi), q]
        v.SetLensGeometry(g)
        return v.MultiMag2(*rot(*Y, phi), RHO)

    ref = mag(v7, 0.0)
    N = int(sys.argv[1])
    phis = np.linspace(0, math.pi / 2, N, endpoint=False)
    err = np.array([mag(v4, p) - ref for p in phis])
    bad = np.abs(err) > 5e-4
    idx = np.flatnonzero(bad)
    print(
        "VBM",
        importlib.metadata.version("VBMicrolensing"),
        "companion x",
        f,
        "ref",
        round(ref, 8),
        "bad",
        int(bad.sum()),
        "/",
        N,
    )
    if len(idx):
        st = [idx[0]] + [b for a, b in zip(idx, idx[1:]) if b != a + 1]
        en = [a for a, b in zip(idx, idx[1:]) if b != a + 1] + [idx[-1]]
        for s, e in zip(st, en):
            print(
                f"   bad phi {math.degrees(phis[s]):.4f}..{math.degrees(phis[e]):.4f} deg  err {err[s:e+1].max():+.3e}"
            )
