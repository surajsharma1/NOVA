"""Keep NOVA's resident memory close to what it really uses.

The speech, voice and translation models are loaded and freed again and again (every wake-up), by many threads. With glibc's defaults every thread gets its
own malloc arena and large blocks come from the heap, so freed model memory stays fragmented inside the process and RSS only ever grows.
tune_malloc() (call it before any thread or model exists) makes big blocks use mmap, which is returned to the system the moment it is freed, and
caps the number of arenas. trim() hands whatever is still free back on demand."""
import ctypes
import gc

M_TRIM_THRESHOLD, M_MMAP_THRESHOLD, M_ARENA_MAX = -1, -3, -8
MMAP_THRESHOLD = 256 * 1024          # blocks bigger than this are mmap'd: model weights and audio buffers give their memory back when freed
TRIM_THRESHOLD = 1024 * 1024         # free memory at the top of the heap beyond this is returned to the system
ARENAS = 2                           # instead of up to 8 x cores: one per thread keeps memory freed by one thread unreachable for the others


def _libc():
    try:
        return ctypes.CDLL("libc.so.6")
    except OSError:                  # not glibc (musl, macOS, Windows): nothing to tune
        return None


def tune_malloc() -> bool:
    """True when glibc was configured. Safe to call more than once; never raises."""
    libc = _libc()
    if libc is None or not hasattr(libc, "mallopt"):
        return False
    results = (libc.mallopt(M_ARENA_MAX, ARENAS), libc.mallopt(M_MMAP_THRESHOLD, MMAP_THRESHOLD), libc.mallopt(M_TRIM_THRESHOLD, TRIM_THRESHOLD))
    return all(results)


def trim() -> None:
    """Collect garbage and give freed memory back to the system."""
    gc.collect()
    libc = _libc()
    if libc is not None and hasattr(libc, "malloc_trim"):
        libc.malloc_trim(0)
