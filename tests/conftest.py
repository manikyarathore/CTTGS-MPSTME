import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "sample_data"          # complete sample set (tools/make_sample_data.py)
ORIGINAL = SAMPLE / "original"          # the college's real files, with their gaps
os.environ["TT_HOME"] = tempfile.mkdtemp(prefix="tt-test-")
os.environ["TT_AUTH"] = "on"
os.environ["TT_ADMIN_PASSWORD"] = "testpass1"
os.environ["TT_DEMO_USERS"] = "off"

from app.engine.settings import Inputs, Settings, Overrides  # noqa: E402


@pytest.fixture(scope="session")
def inputs():
    return Inputs(str(SAMPLE / "Classrooms_sample.xlsx"), str(SAMPLE / "Labs_sample.xlsx"),
                  [str(SAMPLE / "Load_allocation_sample.xlsx")], str(SAMPLE / "Faculty_availability_sample.xlsx"))


@pytest.fixture(scope="session")
def original():
    return Inputs(str(ORIGINAL / "CR_details.xlsx"), str(ORIGINAL / "Lab MPSTME _2026-27 ODD SEM.xlsx"),
                  [str(ORIGINAL / "Load allocation 2023-24.xlsx")])


@pytest.fixture(scope="session")
def solved(inputs):
    from app.engine import pipeline
    return pipeline.generate(inputs, Settings(solver_time_limit=90), Overrides())
