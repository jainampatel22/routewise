import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Tests never call a real model: force demo mode and hide any key from the environment.
os.environ["ROUTEWISE_MODE"] = "demo"
for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
             "OPENROUTER_STRONG_MODEL", "VERCEL", "ROUTEWISE_PUBLIC_DEMO"):
    os.environ.pop(name, None)

import tempfile

os.environ["ROUTEWISE_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")

import pytest  # noqa: E402

from routewise.providers import mock  # noqa: E402


@pytest.fixture(autouse=True)
def clear_faults():
    mock.FAULTS.clear()
    yield
    mock.FAULTS.clear()
