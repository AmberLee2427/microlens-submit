"""Publish drive/ and output/ to the RMDC26 Answers folder. Dry run unless --go.

Existing files keep their IDs, so old links still work. Nothing is deleted:
superseded files move to the private archive folder.
"""

import hashlib
import io
import sys
import time
from pathlib import Path

import drive
from googleapiclient.http import MediaFileUpload

H = Path(__file__).resolve().parent
GO = "--go" in sys.argv
ARCHIVE = "1rzVo5T6l-7BvvEFQBBnL7xNEPokMAvLo"
X = "Experienced/RMDC26_Experienced_"
MOVE = {
    X + "binary_centering_corrections.csv": "two_lens_offsets.csv",
    X + "companion_centroid_cautions.csv": "companion_light_events.csv",
    X + "companion_astrometry_stacking_cautions.csv": "companion_light_significant.csv",
    X + "fixed_event_blend_filters.csv": "companion_light_blend_test.csv",
    X + "fixed_event_blend.html": "companion_light_plots.html",
}
RETIRE = ["Beginner/GullsBeginner.zip"] + [
    X + f"companion_astrometry_{k}.csv" for k in ("events", "filters", "epoch_review")
]
UPLOAD = {
    "README.md": "drive/README.md",
    "vbm_example.py": "vbm_example.py",
    "roman_ephemeris.txt": "output/roman_ephemeris.txt",
    "Known issues/README.md": "drive/Known issues/README.md",
}
for t in ("Beginner", "Experienced"):
    UPLOAD |= {
        f"{t}/README.md": f"drive/{t}/README.md",
        f"{t}/RMDC26_{t}_lightcurve_columns.md": f"drive/{t}/RMDC26_{t}_lightcurve_columns.md",
        f"{t}/RMDC26_{t}_VBM_parameters.parquet": f"output/RMDC26_{t}_VBM_parameters.parquet",
    }
TYPES = {".md": "text/markdown", ".py": "text/x-python", ".txt": "text/plain", ".parquet": "application/octet-stream"}
s, _ = drive.connect()
T = dict(drive.tree(s))
F = s.files()
backup = H / "drive_backup" / time.strftime("%Y%m%d-%H%M%S")


def folder(name, parent):
    q = F.list(q=f"name='{name}' and '{parent}' in parents and trashed=false", fields="files(id)").execute()["files"]
    if q:
        return q[0]["id"]
    print("new folder", name)
    return (
        F.create(
            body={"name": name, "parents": [parent], "mimeType": "application/vnd.google-apps.folder"}, fields="id"
        ).execute()["id"]
        if GO
        else None
    )


def move(path, target, name):
    if path not in T:
        print("already moved", path)
        return
    print("move", path, "->", name)
    if GO:
        F.update(
            fileId=T[path]["id"],
            addParents=target,
            removeParents=T[path]["parents"][0],
            body={"name": name},
            fields="id",
        ).execute()


issues = folder("Known issues", drive.ROOT)
old = folder("Superseded 2026-12-21", ARCHIVE)
for p, n in MOVE.items():
    move(p, issues, n)
for p in RETIRE:
    move(p, old, p.split("/")[-1])
parent = {"": drive.ROOT, "Known issues": issues, **{t: T[t]["id"] for t in ("Beginner", "Experienced")}}
for p, src in UPLOAD.items():
    src = H / src
    md5 = hashlib.md5(src.read_bytes()).hexdigest()
    media = MediaFileUpload(str(src), mimetype=TYPES[src.suffix], resumable=True)
    if p in T:
        if T[p]["md5Checksum"] == md5:
            print("same", p)
            continue
        print("replace", p)
        b = backup / p
        b.parent.mkdir(parents=True, exist_ok=True)
        b.write_bytes(F.get_media(fileId=T[p]["id"]).execute())
        r = F.update(fileId=T[p]["id"], media_body=media, fields="md5Checksum").execute() if GO else None
    else:
        print("new", p)
        d, _, n = p.rpartition("/")
        r = (
            F.create(body={"name": n, "parents": [parent[d]]}, media_body=media, fields="md5Checksum").execute()
            if GO
            else None
        )
    assert not GO or r["md5Checksum"] == md5, p
if GO:
    print("\nFinal contents")
    [print(p, f.get("size", "")) for p, f in sorted(drive.tree(s))]
