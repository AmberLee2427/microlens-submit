"""Translate one fixed lens configuration by offsets D*(cos,sin) and report
VBM MultiMag2 magnification and centroid relative to the translation.
A translation-invariant code gives identical rows."""

import importlib.metadata
import json
import math
import sys

import VBMicrolensing

case = next(c for c in json.load(open(sys.argv[1])) if c["id"] == sys.argv[2])
drop = sys.argv[3:] and sys.argv[3] == "drop_companion"
lens0 = case["lens"][0]
lens = [[x - lens0[0], y - lens0[1]] for x, y in case["lens"]]
src = [case["source_xy"][0] - lens0[0], case["source_xy"][1] - lens0[1]]
q = list(case["q"])
if drop:
    lens, q = lens[:2], q[:2]
print("VBM", importlib.metadata.version("VBMicrolensing"), case["id"], "lenses", len(q))
for D in [0, 1, 10, 100, 1000, 4000, 10000]:
    ang = math.radians(-50.2)  # direction of the barycentric offset in the original case
    ox, oy = D * math.cos(ang), D * math.sin(ang)
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.Tol, v.RelTol, v.a1, v.astrometry = 1e-4, 1e-6, 0.0, True
    g = []
    for (x, y), qi in zip(lens, q):
        g += [x + ox, y + oy, qi]
    v.SetLensGeometry(g)
    A = v.MultiMag2(src[0] + ox, src[1] + oy, case["rho"])
    print(f"D={D:6d}  A={A:.12f}  centroid-offset=({v.astrox1-ox:+.9f}, {v.astrox2-oy:+.9f})")
