"""Shared test setup. Every test uses a temporary folder, never the real data folder."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from analysis import analyze                      # noqa: E402
from audio_io import decode, ffmpeg_exe, find_voice   # noqa: E402
from tools import make_test_voices                # noqa: E402


@pytest.fixture(scope="session")
def voices(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("voices")
    make_test_voices.main(out)
    return out


@pytest.fixture(scope="session")
def ffmpeg():
    def run(*args):
        subprocess.run([ffmpeg_exe(), "-y", "-v", "error", *map(str, args)], check=True)
    return run


@pytest.fixture(scope="session")
def alice_voice(voices):
    return find_voice(decode(voices / "user_like_alice.wav")).clean


@pytest.fixture(scope="session")
def alice(alice_voice):
    return analyze(alice_voice)


@pytest.fixture(scope="session")
def dan(voices):
    return analyze(find_voice(decode(voices / "user_like_dan.wav")).clean)


@pytest.fixture
def store(tmp_path):
    from storage import Storage
    s = Storage(tmp_path / "t.db", tmp_path / "secret.key")
    yield s
    s.close()
