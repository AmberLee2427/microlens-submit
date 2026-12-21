"""Fetch only explicitly named row groups needed for discrepancy controls."""

import argparse
import os
from pathlib import Path

import pyarrow.parquet as pq
from catalog_render import RangeFile
from gdrive.auth import connect
from hierarchy_catalog import CACHE, COLS

ap = argparse.ArgumentParser()
ap.add_argument("names", nargs="+")
a = ap.parse_args()
CACHE.mkdir(exist_ok=True)
service, _ = connect()
f = RangeFile(service)
pf = pq.ParquetFile(f)
idx = pf.schema_arrow.names.index("name")
mapping = {}
for i in range(pf.num_row_groups):
    s = pf.metadata.row_group(i).column(idx).statistics
    if not s or not s.has_min_max or s.min != s.max or s.min in mapping:
        raise ValueError("invalid group identities")
    mapping[s.min] = i
for name in a.names:
    p = CACHE / (name + ".parquet")
    if p.exists():
        continue
    f.prefetch(pf.metadata.row_group(mapping[name]))
    d = pf.read_row_group(mapping[name], columns=COLS, use_threads=False).to_pandas()
    f.cache = None
    if not len(d) or not (d.name == name).all():
        raise ValueError("row identity mismatch")
    tmp = p.with_suffix(".tmp")
    d.to_parquet(tmp, index=False)
    os.replace(tmp, p)
    print(name, len(d), flush=True)
