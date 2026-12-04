"""Credential-free entry point for the public ATLAS demonstration."""
from pathlib import Path
import sys

# Community Cloud installs requirements, then runs this file from the checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from atlas.dashboard import run

run(demo_only=True)
