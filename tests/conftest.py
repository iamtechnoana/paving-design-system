# tests/conftest.py
# Proje kök dizinini sys.path'e ekler — `core.*` importları çalışsın.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
