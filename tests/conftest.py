import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


@pytest.fixture
def demo(tmp_path):
    dst = tmp_path / "demo"
    shutil.copytree(os.path.join(ROOT, "examples", "demo-app"), dst)
    return dst


@pytest.fixture
def clean(tmp_path):
    dst = tmp_path / "clean"
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "clean"), dst)
    return dst


@pytest.fixture
def make(tmp_path):
    def _make(files):
        root = tmp_path / "proj"
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return root
    return _make
