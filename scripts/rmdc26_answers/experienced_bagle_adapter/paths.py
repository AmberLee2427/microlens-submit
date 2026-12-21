"""Where the local RMDC26 data lives: the folder holding truth_export/ and gulls_mp/."""

import os
from pathlib import Path

CODE = Path(__file__).resolve().parents[4]
ROOT = Path(os.environ.get("RMDC26_DATA", CODE / "gulls-general_rmdc26_experienced"))
