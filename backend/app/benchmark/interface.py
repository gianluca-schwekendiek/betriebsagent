"""Public interface of the benchmark module.

Other modules import from this module only via this file. Milestone 4 added the embedding
benchmark; milestone 8 adds stored runs of the four test sets (decision 0041).
"""

from app.benchmark.embeddings import ModelReport, Question, load_questions, run
from app.benchmark.runs import (
    BenchmarkRunner,
    BenchmarkStore,
    CaseResult,
    Pace,
    RunDetail,
    RunInfo,
)
from app.benchmark.sets import TEST_SETS, TestSet, TestSetError

__all__ = [
    "TEST_SETS",
    "BenchmarkRunner",
    "BenchmarkStore",
    "CaseResult",
    "ModelReport",
    "Pace",
    "Question",
    "RunDetail",
    "RunInfo",
    "TestSet",
    "TestSetError",
    "load_questions",
    "run",
]
