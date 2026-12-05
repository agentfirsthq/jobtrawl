import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from jobtrawl.store import Store


@pytest.fixture
def store(tmp_path):
    with Store(str(tmp_path / "jobs.db")) as s:
        yield s
