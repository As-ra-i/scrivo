"""Live memory readings for the menu bar.

Two numbers matter for a unified-memory ML app:

* the process's physical footprint, which is what Activity Monitor's "Memory"
  column and the `footprint` tool report (``task_info(TASK_VM_INFO)``, field
  ``phys_footprint``), and
* the bytes MLX currently holds on the GPU for the model and its buffer cache.
  This is the part the idle unload gives back.
"""

import ctypes
import ctypes.util

_TASK_VM_INFO = 22


class _TaskVMInfo(ctypes.Structure):
    # struct task_vm_info from <mach/task_info.h>. region_count and page_size
    # are two 32-bit ints packed into one 8-byte slot; every other field up to
    # phys_footprint is 64-bit. Later fields are padded so the kernel can fill
    # the full struct on newer releases without overrunning our buffer.
    _FIELD_NAMES = (
        "virtual_size", "region_count_and_page_size", "resident_size",
        "resident_size_peak", "device", "device_peak", "internal",
        "internal_peak", "external", "external_peak", "reusable",
        "reusable_peak", "purgeable_volatile_pmap", "purgeable_volatile_resident",
        "purgeable_volatile_virtual", "compressed", "compressed_peak",
        "compressed_lifetime", "phys_footprint",
    )
    _fields_ = [(name, ctypes.c_uint64) for name in _FIELD_NAMES] + [
        (f"_pad{i}", ctypes.c_uint64) for i in range(40)
    ]


_libc = None


def _libsystem():
    global _libc
    if _libc is None:
        _libc = ctypes.CDLL(ctypes.util.find_library("c"))
        _libc.mach_task_self.restype = ctypes.c_uint32
        _libc.task_info.restype = ctypes.c_int
    return _libc


def process_footprint_bytes() -> int:
    """Physical footprint of this process in bytes, or 0 if unavailable."""
    try:
        libc = _libsystem()
        info = _TaskVMInfo()
        count = ctypes.c_uint32(ctypes.sizeof(info) // ctypes.sizeof(ctypes.c_uint32))
        rc = libc.task_info(
            libc.mach_task_self(), _TASK_VM_INFO, ctypes.byref(info), ctypes.byref(count)
        )
        if rc != 0:
            return 0
        return int(info.phys_footprint)
    except Exception:
        return 0


def model_memory_bytes() -> int:
    """Bytes MLX holds for arrays plus its reusable buffer cache, or 0."""
    try:
        import mlx.core as mx
        return int(mx.get_active_memory()) + int(mx.get_cache_memory())
    except Exception:
        return 0


def format_bytes(n: int) -> str:
    """Human-readable size: '0 B', '512 MB', '2.5 GB'."""
    n = max(0, int(n))
    gb = 1024 ** 3
    mb = 1024 ** 2
    if n >= gb:
        return f"{n / gb:.1f} GB"
    if n >= mb:
        return f"{round(n / mb)} MB"
    if n >= 1024:
        return f"{round(n / 1024)} KB"
    return f"{n} B"
