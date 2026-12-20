from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which('node'), reason='Node is needed for benchmark script checks')
class TestBenchmarkScript:
    @pytest.mark.integration
    def test_explicit_inputs_private_outputs_and_offline_contexts(self):
        subprocess.run(
            ['node', str(Path(__file__).resolve().parents[1] / 'scripts/test_benchmarks.cjs')],
            check=True,
            capture_output=True,
            text=True,
        )
