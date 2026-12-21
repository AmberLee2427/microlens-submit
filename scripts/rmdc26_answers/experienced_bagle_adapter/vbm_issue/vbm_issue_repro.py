"""Nopoly MultiMag2 returns a magnification ~5e-3 too high in a narrow
window for a triple lens with one very distant massive lens (seen in 5.6, 5.6.1
and dev 4b452c2; not in 5.5 or earlier). References: MultiMag0 (point source;
rho is tiny and the source is far from any caustic) and Nopoly at Tol=1e-7."""

import importlib.metadata

import VBMicrolensing

# [x, y, q] per lens, coordinates in units of the total-mass Einstein radius.
# Lens 0 at the origin, a planet ~4.6 away, a 3.3x more massive star ~5650 away.
LENSES = [0.0, 0.0, 1.0, -4.5, -1.0, 4e-4, -3600.0, 4350.0, 3.3]
RHO = 3e-4


def mag(y1, y2, tol):
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.Tol, v.RelTol, v.a1 = tol, tol / 100, 0.0
    v.SetLensGeometry(LENSES)
    return v.MultiMag2(y1, y2, RHO)


def mag0(y1, y2):
    v = VBMicrolensing.VBMicrolensing()
    v.SetMethod(v.Method.Nopoly)
    v.SetLensGeometry(LENSES)
    return v.MultiMag0(y1, y2)


print("VBMicrolensing", importlib.metadata.version("VBMicrolensing"))
print(f"{'k':>3} {'y1':>10} {'y2':>11} {'Tol=1e-4':>14} {'Tol=1e-7':>14} {'MultiMag0':>14} {'Tol=1e-4 minus 1e-7':>20}")
# Short straight source path through the affected window.
for k in range(-6, 7):
    y1 = 0.5501240 + k * 0.0000031
    y2 = -0.5203780 - k * 0.00000945
    a, b, c = mag(y1, y2, 1e-4), mag(y1, y2, 1e-7), mag0(y1, y2)
    print(
        f'{k:3d} {y1:10.7f} {y2:11.7f} {a:14.10f} {b:14.10f} {c:14.10f} {a - b:+20.2e}{"  <--" if abs(a - b) > 1e-3 else ""}'
    )

# Moving only the distant lens: the error appears for a band of distances.
print("\nscale distant-lens position by f, source at k=0")
for f in (0.5, 0.9, 1.0, 1.1, 2.0):
    LENSES[6], LENSES[7] = -3600.0 * f, 4350.0 * f
    a, b = mag(0.5501240, -0.5203780, 1e-4), mag(0.5501240, -0.5203780, 1e-7)
    print(f"f={f:<4} Tol=1e-4: {a:.10f}  Tol=1e-7: {b:.10f}  diff {a - b:+.2e}")
