import importlib.metadata
import math

import VBMicrolensing

LENSES = [(0.0, 0.0, 1.0), (-4.5, -1.0, 4e-4), (-3600.0, 4350.0, 3.3)]
RHO = 3e-4
Y = (0.5501240, -0.5203780)


def rot(x, y, p):
    return x * math.cos(p) - y * math.sin(p), x * math.sin(p) + y * math.cos(p)


def mag(phi, tol=1e-4):
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.Tol, v.RelTol, v.a1 = tol, tol / 100, 0.0
    g = []
    for x, y, q in LENSES:
        g += [*rot(x, y, phi), q]
    v.SetLensGeometry(g)
    return v.MultiMag2(*rot(*Y, phi), RHO)


print("VBM", importlib.metadata.version("VBMicrolensing"), "ref", f"{mag(0, 1e-7):.10f}")
for name, phi in [
    ("0", 0),
    ("-0.01020304", -0.01020304),
    ("+0.01020304", 0.01020304),
    ("-0.02040608", -0.02040608),
    ("pi/2-0.0102", math.pi / 2 - 0.01020304),
]:
    print(f"{name:>14} {mag(phi):.10f}")
