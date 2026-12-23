import os

import pytest

BASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://erp:local-demo-only@127.0.0.1:54330/erp"
)


@pytest.fixture
def database_url():
    return BASE_URL


@pytest.fixture
def anyio_backend():
    return "asyncio"
