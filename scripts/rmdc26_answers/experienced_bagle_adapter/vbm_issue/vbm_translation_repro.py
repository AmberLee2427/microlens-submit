"""MultiMag2 astrometry under a pure translation of lenses and source.
Planetary binary lens, source outside the caustics. The centroid relative to
the translation should not depend on D."""

import importlib.metadata
import math

import VBMicrolensing

LENSES = [(0.0, 0.0, 1.0), (-4.504439529546744, -1.0051808046991937, 0.000423840715205)]
SOURCE = (0.5505920062423684, -0.521488935446996)
RHO = 0.0003167271414642
# Independent point-source reference (all images found by Newton iteration at
# 50 digits, then sum of mu_i * z_i / sum mu_i): (0.764469296, -0.723969171)

print("VBMicrolensing", importlib.metadata.version("VBMicrolensing"))
for tol in (1e-4, 1e-6):
    for D in (0, 100, 1000, 4000, 10000):
        ox, oy = D * math.cos(math.radians(-50)), D * math.sin(math.radians(-50))
        v = VBMicrolensing.VBMicrolensing()
        v.SetMethod(v.Method.Nopoly)
        v.Tol, v.RelTol, v.a1, v.astrometry = tol, tol / 100, 0.0, True
        v.SetLensGeometry([c for x, y, q in LENSES for c in (x + ox, y + oy, q)])
        A = v.MultiMag2(SOURCE[0] + ox, SOURCE[1] + oy, RHO)
        print(f"Tol={tol:g} D={D:5d}  A={A:.10f}  centroid - offset = ({v.astrox1 - ox:+.9f}, {v.astrox2 - oy:+.9f})")
