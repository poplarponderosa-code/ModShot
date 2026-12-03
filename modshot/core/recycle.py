"""Send files to the Windows Recycle Bin. ModShot never deletes files any other way."""
from __future__ import annotations

import os
from pathlib import Path


class RecycleError(Exception):
    pass


def available() -> bool:
    return os.name == "nt"


def send_to_recycle_bin(paths: list[str | Path]) -> None:
    """Move files to the Recycle Bin in one operation (they can be restored).

    Uses the Windows shell's SHFileOperationW with "allow undo". Raises
    RecycleError if Windows reports a problem or if not on Windows.
    """
    paths = [str(Path(p).resolve()) for p in paths if Path(p).exists()]
    if not paths:
        return
    if not available():
        raise RecycleError("The Recycle Bin is only available on Windows.")
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                    ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE = 3
    FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x4, 0x10, 0x40, 0x400
    joined = "\0".join(paths) + "\0\0"          # double-null-terminated list
    buf = (ctypes.c_wchar * len(joined))()      # a plain str would stop at the first null
    buf[:] = joined
    op = SHFILEOPSTRUCTW()
    op.wFunc = FO_DELETE
    op.pFrom = ctypes.cast(buf, wintypes.LPCWSTR)
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    # The shell's file operations need COM on the calling thread. ModShot runs this on a
    # worker thread, where COM isn't set up, and Windows can close the app without it.
    ole32 = ctypes.windll.ole32
    COINIT_APARTMENTTHREADED = 0x2
    hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    try:
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    finally:
        if hr in (0, 1):          # S_OK or S_FALSE: this call initialised COM, so undo it
            ole32.CoUninitialize()
    if code != 0 or op.fAnyOperationsAborted:
        raise RecycleError(f"Windows couldn't move the files to the Recycle Bin (code {code}).")
    still_there = [p for p in paths if Path(p).exists()]
    if still_there:
        raise RecycleError(f"{len(still_there)} file(s) couldn't be moved to the Recycle Bin.")
