"""Keep the owner's settings out of test collection, tests and child processes."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from support.answering import Answers
    from support.evaluation import Coverage
    from support.evaluation_questions import CoverageQuestion
    from support.explanations import Explanation
    from support.migrate import Migration
    from support.quality import QualityGraph
    from support.question_retrieval import QuestionRetrieval
    from support.review_provenance import ReviewSource


def pytest_configure(config: pytest.Config) -> None:
    directory = TemporaryDirectory(prefix='knot-tests-')
    config.add_cleanup(directory.cleanup)
    root = Path(directory.name)
    env = pytest.MonkeyPatch()
    config.add_cleanup(env.undo)
    env.setenv('KNOT_CONFIG', str(root / 'config.json'))
    env.setenv('KNOT_DATA_ROOT', str(root / 'data'))
    env.setenv('XDG_CACHE_HOME', str(root / 'cache'))


@pytest.fixture(scope='module')
def mcp_runtime() -> None:
    from knot.interfaces.mcp_server import check_asyncio_support

    check_asyncio_support()


@pytest.fixture
def migration_data(tmp_path: Path) -> Migration:
    from support.migrate import Migration

    return Migration(tmp_path)


@pytest.fixture
def review_data(tmp_path: Path) -> ReviewSource:
    from support.review_provenance import ReviewSource

    return ReviewSource(tmp_path)


@pytest.fixture
def quality_data(tmp_path: Path) -> QualityGraph:
    from support.quality import QualityGraph

    root = tmp_path / 'quality'
    root.mkdir()
    return QualityGraph(root)


@pytest.fixture
def coverage_data(tmp_path: Path) -> Coverage:
    from support.evaluation import Coverage

    return Coverage(tmp_path)


@pytest.fixture
def explanation_data(tmp_path: Path) -> Explanation:
    from support.explanations import Explanation

    return Explanation(tmp_path)


@pytest.fixture
def answer_data(tmp_path: Path) -> Answers:
    from support.answering import Answers

    root = tmp_path / 'answering'
    root.mkdir()
    return Answers(root)


@pytest.fixture
def question_data(tmp_path: Path) -> CoverageQuestion:
    from support.evaluation_questions import CoverageQuestion

    return CoverageQuestion(tmp_path)


@pytest.fixture
def search_data(tmp_path: Path) -> QuestionRetrieval:
    from support.question_retrieval import QuestionRetrieval

    root = tmp_path / 'question_retrieval'
    root.mkdir()
    return QuestionRetrieval(root)
