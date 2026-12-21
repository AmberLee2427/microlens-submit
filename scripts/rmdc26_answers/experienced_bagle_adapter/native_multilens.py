"""Use the custom VBM source in the local Gulls checkout for comparisons.

This private comparison backend does not change the BAGLE adapter or install a
replacement VBM package. Build it with ``python native_multilens.py --build``.
"""

import argparse
import ctypes
import functools
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
from paths import ROOT

SOURCE = ROOT / "gulls_mp/src/classes/VBMicrolensingLibrary.cpp"
HEADER = ROOT / "gulls_mp/src/headers/VBMicrolensingLibrary.h"
DRIVER = HERE / "native_multilens_driver.cpp"
LIBRARY = HERE / "native_multilens.dylib"
METADATA = HERE / "native_multilens_build.json"


def source_hash():
    return hashlib.sha256(b"".join(path.read_bytes() for path in (SOURCE, HEADER, DRIVER))).hexdigest()


def build():
    command = [
        "c++",
        "-O2",
        "-std=c++17",
        "-dynamiclib",
        "-fPIC",
        "-DGULLS_VBM_SHARED",
        "-I",
        str(HEADER.parent),
        str(DRIVER),
        str(SOURCE),
        "-o",
        str(LIBRARY),
    ]
    subprocess.run(command, check=True)
    metadata = dict(
        source=str(SOURCE),
        source_hash=source_hash(),
        command=command,
        version="5.3.3, custom Gulls copy",
        method="Nopoly",
    )
    METADATA.write_text(json.dumps(metadata, indent=2) + "\n")
    return metadata


@functools.lru_cache(maxsize=1)
def load_library():
    if not METADATA.exists() or not LIBRARY.exists():
        raise RuntimeError("Custom Gulls VBM has not been built: python native_multilens.py --build")
    if json.loads(METADATA.read_text())["source_hash"] != source_hash():
        raise RuntimeError("Custom Gulls VBM source changed: python native_multilens.py --build")
    library = ctypes.CDLL(str(LIBRARY))
    pointer = ctypes.c_void_p
    doubles = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
    library.gulls_vbm_new.argtypes = []
    library.gulls_vbm_new.restype = pointer
    library.gulls_vbm_delete.argtypes = [pointer]
    library.gulls_vbm_delete.restype = None
    library.gulls_vbm_configure.argtypes = [pointer, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_int]
    library.gulls_vbm_configure.restype = None
    library.gulls_vbm_geometry.argtypes = [pointer, ctypes.c_int, doubles]
    library.gulls_vbm_geometry.restype = ctypes.c_int
    library.gulls_vbm_evaluate.argtypes = [
        pointer,
        ctypes.c_int,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_double,
        doubles,
    ]
    library.gulls_vbm_evaluate.restype = ctypes.c_int
    library.gulls_vbm_error.argtypes = []
    library.gulls_vbm_error.restype = ctypes.c_char_p
    return library


class GullsVBM:
    """Small interface used by the private all-epoch comparison driver."""

    def __init__(self):
        self._library = load_library()
        self._pointer = self._library.gulls_vbm_new()
        if not self._pointer:
            raise RuntimeError(self._library.gulls_vbm_error().decode())
        self.Tol, self.RelTol, self.a1 = 1e-4, 1e-6, 0.0
        self.astrometry = True
        self.astrox1 = self.astrox2 = np.nan
        self._output = np.empty(3, dtype=np.float64)

    def SetMethod(self, method):
        if getattr(method, "name", str(method)) != "Nopoly":
            raise ValueError("This comparison uses the Nopoly method selected by Gulls.")

    def SetLensGeometry(self, parameters):
        values = np.ascontiguousarray(parameters, dtype=np.float64)
        if values.ndim != 1 or len(values) % 3:
            raise ValueError("Lens geometry must contain x, y, mass triples.")
        # General creates a new VBMlocal for each source/epoch MultiMag2 call.
        self._library.gulls_vbm_delete(self._pointer)
        self._pointer = self._library.gulls_vbm_new()
        if not self._pointer:
            raise RuntimeError(self._library.gulls_vbm_error().decode())
        if self._library.gulls_vbm_geometry(self._pointer, len(values) // 3, values):
            raise RuntimeError(self._library.gulls_vbm_error().decode())

    def _evaluate(self, single, x, y, rho):
        self._library.gulls_vbm_configure(self._pointer, self.Tol, self.RelTol, self.a1, self.astrometry)
        if self._library.gulls_vbm_evaluate(self._pointer, single, x, y, rho, self._output):
            raise RuntimeError(self._library.gulls_vbm_error().decode())
        mag, self.astrox1, self.astrox2 = self._output
        return float(mag)

    def MultiMag2(self, x, y, rho):
        return self._evaluate(0, x, y, rho)

    def ESPLMag2(self, u, rho):
        return self._evaluate(1, u, 0.0, rho)

    def __del__(self):
        pointer = getattr(self, "_pointer", None)
        if pointer:
            self._library.gulls_vbm_delete(pointer)
            self._pointer = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--build", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(build(), indent=2))
