import io
import json
import sys
from pathlib import Path

import drive_ipv4

sys.path.append(str(Path(__file__).resolve().parents[4] / "gdrive/src"))
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from gdrive.auth import connect

service, _ = connect()
FILE = "1ARYuEkTCTjCG_vfw_6sKd_2B13wjFhMy"
SIZE = 47615951668


class RangeFile(io.RawIOBase):
    def __init__(self):
        self.pos = 0
        self.total = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0 if whence == 0 else self.pos if whence == 1 else SIZE) + offset
        if not 0 <= self.pos <= SIZE:
            raise ValueError("out of bounds")
        return self.pos

    def read(self, n=-1):
        if n < 0:
            raise ValueError("unbounded read")
        n = min(n, SIZE - self.pos)
        if not n:
            return b""
        if n > 64 * 1024 * 1024 or self.total + n > 800 * 1024 * 1024:
            raise ValueError("range budget exceeded")
        end = self.pos + n - 1
        req = service.files().get_media(fileId=FILE)
        response, content = service._http.request(req.uri, "GET", headers={"Range": f"bytes={self.pos}-{end}"})
        if (
            int(response.status) != 206
            or len(content) != n
            or response.get("content-range") != f"bytes {self.pos}-{end}/{SIZE}"
        ):
            raise RuntimeError(f"invalid range response status={response.status}, bytes={len(content)}, expected={n}")
        self.pos += n
        self.total += n
        return content


f = RangeFile()
pf = pq.ParquetFile(f)
name_index = pf.schema_arrow.names.index("name")
target = "RMDC26_000244"
groups = []
for i in range(pf.num_row_groups):
    stats = pf.metadata.row_group(i).column(name_index).statistics
    if stats and stats.has_min_max and stats.min <= target <= stats.max:
        groups.append(i)
print("candidate groups", groups, flush=True)
if len(groups) != 1:
    raise RuntimeError("unexpected event grouping")
table = pf.read_row_group(
    groups[0],
    columns=[
        "name",
        "Simulation_time",
        "Source_mu",
        "Source_x_thE",
        "Source_y_thE",
        "lens0_x_thE",
        "lens0_y_thE",
        "lens1_x_thE",
        "lens1_y_thE",
        "lensed_Source_x_thE",
        "lensed_Source_y_thE",
        "fs1",
        "true_relative_flux",
    ],
    use_threads=False,
)
table = table.filter(pc.equal(table["name"], target))
if table.num_rows == 0:
    raise RuntimeError("event missing")
pq.write_table(table, "event244_truth.parquet")
Path("event244_provenance.json").write_text(
    json.dumps(
        {
            "file_id": FILE,
            "remote_size": SIZE,
            "remote_md5": "834cc02478e69e67b96dd4e53815bf97",
            "row_group": groups[0],
            "rows": table.num_rows,
            "range_bytes": f.total,
        },
        indent=2,
    )
    + "\n"
)
print("rows", table.num_rows, "range bytes", f.total, flush=True)
