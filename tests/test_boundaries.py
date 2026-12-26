"""Core shop and order logic must be usable without the API server or provider SDKs."""

import subprocess
import sys
from pathlib import Path


def test_business_rules_import_without_site_packages():
    subprocess.run(
        [
            sys.executable,
            "-E",
            "-S",
            "-c",
            "from app.shop import domain, transactions\n"
            "from app.orders import lifecycle, metrics, questions, reports",
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
