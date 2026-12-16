"""Let root-level unittest discovery include both standalone script directories."""
import unittest
from pathlib import Path


def load_tests(loader, tests, pattern):
    root = Path(__file__).resolve().parent
    for directory in ('envs/business', 'benchmarks/retaliation'):
        # Each suite imports its siblings as scripts, not as a Python package.
        local = unittest.TestLoader()
        local.testNamePatterns = loader.testNamePatterns
        tests.addTests(local.discover(str(root / directory), pattern or 'test*.py'))
    return tests
