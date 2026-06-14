import pytest

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "slow: integration tests that hit live external APIs (deselect with -m 'not slow')",
    )
