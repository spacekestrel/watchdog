# SPDX-License-Identifier: MPL-2.0
"""Make the uninstalled desktop modules available during unittest discovery."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
