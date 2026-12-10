import pytest

from agent.tools import Toolbox
from core.index import Index
from sim.run_scenario import SCENARIO_DIR, ingest


@pytest.fixture
def scenario(tmp_path):
    """Ingest a scenario and return (index, toolbox)."""
    opened = []

    def _load(name):
        db = tmp_path / f"{name}.db"
        ingest(SCENARIO_DIR / name, db)
        index = Index(db)
        opened.append(index)
        return index, Toolbox(index)

    yield _load
    for index in opened:
        index.db.close()
