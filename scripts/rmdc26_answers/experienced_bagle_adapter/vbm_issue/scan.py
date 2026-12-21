import importlib.metadata
import json
import sys

import VBMicrolensing

cases = json.load(open(sys.argv[1]))
shift = "--shift" in sys.argv
drop = "--drop" in sys.argv
out = []
for c in cases:
    l0 = c["lens"][0] if shift else [0, 0]
    lens = [[x - l0[0], y - l0[1]] for x, y in c["lens"]]
    s = [c["source_xy"][0] - l0[0], c["source_xy"][1] - l0[1]]
    q = c["q"]
    if drop:
        lens, q = lens[:2], q[:2]
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.Tol, v.RelTol, v.a1, v.astrometry = 1e-4, 1e-6, 0.0, True
    g = []
    for (x, y), qi in zip(lens, q):
        g += [x, y, qi]
    v.SetLensGeometry(g)
    A = v.MultiMag2(s[0], s[1], c["rho"])
    out.append([c["sim_day"], A, v.astrox1 + l0[0], v.astrox2 + l0[1]])
json.dump(
    dict(version=importlib.metadata.version("VBMicrolensing"), shift=shift, drop=drop, rows=out), open(sys.argv[2], "w")
)
