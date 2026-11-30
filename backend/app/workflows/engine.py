"""The WorkflowEngine interface. Processes only know named steps, so the engine can be replaced."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Step = Callable[[], Awaitable[str]]
# Runs a step and stores its result. After a crash, a finished step is not repeated, but an
# interrupted one is. Results are stored: only short codes, never content.
RunStep = Callable[[str, Step], Awaitable[str]]
# Gets an ID as its only argument and returns a short code.
Process = Callable[[RunStep, str], Awaitable[str]]

# failed: it will not continue by itself, also if it belongs to another application version.
WorkflowState = Literal["running", "finished", "failed"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ProcessDefinition:
    """`name` must stay the same as long as unfinished workflows exist."""

    name: str
    run: Process
    max_recoveries: int


class WorkflowEngine(Protocol):
    async def launch(self, processes: Sequence[ProcessDefinition]) -> None:
        """Register the processes, start the engine and continue unfinished workflows."""
        ...

    async def start(self, process: str, workflow_id: str, argument: str) -> None:
        """Start a workflow. An ID that already exists is never started again."""
        ...

    async def state(self, workflow_id: str) -> WorkflowState | None: ...

    async def delete(self, workflow_id: str) -> None:
        """Delete a workflow with all stored data, if it exists."""
        ...

    async def shutdown(self) -> None:
        """Stop without finishing workflows; they continue after the next launch."""
        ...
