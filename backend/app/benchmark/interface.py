"""Public interface of the benchmark module.

Other modules import from this module only via this file. Milestone 4 adds the embedding
benchmark; stored runs, the other test sets and the dashboard follow in milestone 8.
"""

from app.benchmark.embeddings import ModelReport, Question, load_questions, run

__all__ = ["ModelReport", "Question", "load_questions", "run"]
