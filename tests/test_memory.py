import ctypes
import platform

import pytest

from core import memory


@pytest.mark.skipif(platform.system() != "Linux", reason="glibc only")
def test_tune_malloc_configures_glibc():
    assert memory.tune_malloc() is True


def test_tune_malloc_is_safe_without_glibc(monkeypatch):
    monkeypatch.setattr(memory, "_libc", lambda: None)
    assert memory.tune_malloc() is False


def test_trim_never_raises_without_glibc(monkeypatch):
    monkeypatch.setattr(memory, "_libc", lambda: None)
    memory.trim()


@pytest.mark.skipif(platform.system() != "Linux", reason="glibc only")
def test_freed_large_blocks_return_to_the_system():
    memory.tune_malloc()
    def rss_kb():
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * 4
    before = rss_kb()
    blocks = [ctypes.create_string_buffer(8 * 1024 * 1024) for _ in range(10)]
    for b in blocks:
        ctypes.memset(b, 1, len(b))
    assert rss_kb() > before + 50_000
    del blocks
    memory.trim()
    assert rss_kb() < before + 20_000
