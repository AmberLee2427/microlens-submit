"""Shared Drive connection for the publishing scripts."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gdrive/src"))
from gdrive.auth import connect

ROOT = "1o8XTabtu-kY8b5wzIi4pAaFu4gF4q9JF"


def tree(s, folder=ROOT, prefix=""):
    for f in (
        s.files()
        .list(
            q=f"'{folder}' in parents and trashed=false",
            fields="files(id,name,mimeType,size,md5Checksum,parents,shared,permissions(role,type))",
            pageSize=200,
        )
        .execute()["files"]
    ):
        yield prefix + f["name"], f
        if f["mimeType"].endswith(".folder"):
            yield from tree(s, f["id"], prefix + f["name"] + "/")


if __name__ == "__main__":
    s, _ = connect()
    for folder in (ROOT, "1rzVo5T6l-7BvvEFQBBnL7xNEPokMAvLo"):
        print(
            "==",
            folder,
            [
                (p["role"], p["type"])
                for p in s.files().get(fileId=folder, fields="permissions(role,type)").execute().get("permissions", [])
            ],
        )
        for p, f in sorted(tree(s, folder), key=lambda x: x[0]):
            print(p, f.get("size"), f["id"], f.get("shared"))
