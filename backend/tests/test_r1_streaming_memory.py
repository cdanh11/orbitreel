"""R1: Streaming frame-to-FFmpeg encoder tests (peak RAM < 1 GB for 34s 1080x1920)."""

from __future__ import annotations

import ctypes
import gc
import inspect
import os
import tracemalloc
from ctypes import wintypes
from pathlib import Path

from app.render import experiment_templates
from app.render.experiment_engine import render_experiment_video


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _get_process_memory_mb() -> tuple[float, float]:
    """Return (working_set_mb, peak_working_set_mb) on Windows."""
    if os.name != "nt":
        import resource

        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        mb = rss_kb / 1024.0
        return mb, mb
    counters = _PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    handle = kernel32.GetCurrentProcess()
    ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    if not ok:
        raise OSError("GetProcessMemoryInfo failed")
    mb = 1024.0 * 1024.0
    return counters.WorkingSetSize / mb, counters.PeakWorkingSetSize / mb


def test_r1_streaming_encoder_present_and_no_frame_list_buffering() -> None:
    assert hasattr(experiment_templates, "_encode_frame_stream_to_mp4"), (
        "Streaming encoder _encode_frame_stream_to_mp4 is missing"
    )
    for fn in (
        experiment_templates.render_p3_galton,
        experiment_templates.render_a1_binary_search,
        experiment_templates.render_v1_brachistochrone,
    ):
        src = inspect.getsource(fn)
        assert "frames.append(" not in src, f"{fn.__name__} still buffers frames in a list"


def test_r1_render_34s_1080x1920_peak_ram_under_1gb(tmp_path: Path) -> None:
    gc.collect()
    ws_before, peak_before = _get_process_memory_mb()
    tracemalloc.start()
    try:
        res = render_experiment_video(
            {
                "template": "p3_galton",
                "language": "en",
                "width": 1080,
                "height": 1920,
                "fps": 30,
                "duration_s": 34.0,
                "balls": 5000,
                "voice_enabled": False,
            },
            seed=101,
            output_dir=tmp_path,
        )
        _, tm_peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    ws_after, peak_after = _get_process_memory_mb()
    tm_peak_mb = tm_peak_bytes / (1024.0 * 1024.0)
    print(
        f"\nR1_MEM: WS_BEFORE_MB={ws_before:.2f} WS_AFTER_MB={ws_after:.2f} "
        f"PEAK_RSS_MB={peak_after:.2f} PEAK_BEFORE_MB={peak_before:.2f} "
        f"TRACEMALLOC_PEAK_MB={tm_peak_mb:.2f}"
    )
    assert res.video_path.is_file()
    assert res.duration_s >= 33.5
    assert peak_after < 1024.0, f"Peak RSS {peak_after:.2f} MB exceeded 1024 MB"
    assert tm_peak_mb < 512.0, f"tracemalloc peak {tm_peak_mb:.2f} MB exceeded 512 MB"
