import pytest
from pydantic_ai import models

# No test may call a real model. Test models are exempt.
models.ALLOW_MODEL_REQUESTS = False


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
