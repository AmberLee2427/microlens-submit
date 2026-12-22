"""Standalone VBMicrolensing MultiMag2 reproducer.

Each case runs in a fresh subprocess so that a segfault/abort in one case is
recorded instead of killing the driver.

    python repro.py cases.json --method Nopoly [--shift] [--ids 0667_param ...]

--shift translates all lens and source coordinates so that lens 0 is at the
origin (a pure translation; the physical configuration is unchanged).
"""

import argparse
import json
import subprocess
import sys


def run_one(case, method, shift):
    import importlib.metadata

    import VBMicrolensing

    lens = [list(p) for p in case["lens"]]
    src = list(case["source_xy"])
    if shift:
        ox, oy = lens[0]
        lens = [[x - ox, y - oy] for x, y in lens]
        src = [src[0] - ox, src[1] - oy]
    geom = []
    for (x, y), q in zip(lens, case["q"]):
        geom += [x, y, q]
    vbm = VBMicrolensing.VBMicrolensing()
    vbm.SetMethod(getattr(VBMicrolensing.VBMicrolensing.Method, method))
    vbm.Tol, vbm.RelTol, vbm.a1, vbm.astrometry = 1e-4, 1e-6, 0.0, True
    vbm.SetLensGeometry(geom)
    mag = vbm.MultiMag2(src[0], src[1], case["rho"])
    out = dict(
        version=importlib.metadata.version("VBMicrolensing"),
        id=case["id"],
        method=method,
        shift=shift,
        magnification=mag,
        astrox1=vbm.astrox1,
        astrox2=vbm.astrox2,
    )
    if shift:
        out["astrox1_unshifted"] = vbm.astrox1 + case["lens"][0][0]
        out["astrox2_unshifted"] = vbm.astrox2 + case["lens"][0][1]
    print(json.dumps(out), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases")
    ap.add_argument("--method", default="Nopoly")
    ap.add_argument("--shift", action="store_true")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--child", help=argparse.SUPPRESS)
    a = ap.parse_args()
    cases = json.load(open(a.cases))
    if a.child:
        run_one(next(c for c in cases if c["id"] == a.child), a.method, a.shift)
        return
    for c in cases:
        if a.ids and c["id"] not in a.ids:
            continue
        cmd = [sys.executable, __file__, a.cases, "--method", a.method, "--child", c["id"]] + (
            ["--shift"] if a.shift else []
        )
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if p.returncode == 0:
                print(p.stdout.strip(), flush=True)
            else:
                print(
                    json.dumps(
                        dict(
                            id=c["id"],
                            method=a.method,
                            shift=a.shift,
                            returncode=p.returncode,
                            stderr=p.stderr.strip()[-300:],
                        )
                    ),
                    flush=True,
                )
        except subprocess.TimeoutExpired:
            print(json.dumps(dict(id=c["id"], method=a.method, shift=a.shift, status="timeout")), flush=True)


if __name__ == "__main__":
    main()
