"""Local part library and reference schematic collector."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"skills"/name/"scripts") for name in ("jlc-image-schematic","jlc-module-library")]
