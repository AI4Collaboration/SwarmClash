"""Let root-level unittest discovery include both standalone script directories."""
import unittest
from pathlib import Path
from unittest.mock import patch


class TestPublishedRollouts(unittest.TestCase):
    def test_archive_replays_without_a_provider(self):
        from rollouts import verify

        with (patch.object(verify.api, '_post', side_effect=AssertionError('unexpected API request')),
              patch.object(verify.free, '_request', side_effect=AssertionError('unexpected OpenRouter request'))):
            verify.verify_archive()


def load_tests(loader, tests, pattern):
    root = Path(__file__).resolve().parent
    for directory in ('envs/business', 'benchmarks/retaliation'):
        # Each suite imports its siblings as scripts, not as a Python package.
        local = unittest.TestLoader()
        local.testNamePatterns = loader.testNamePatterns
        tests.addTests(local.discover(str(root / directory), pattern or 'test*.py'))
    return tests
