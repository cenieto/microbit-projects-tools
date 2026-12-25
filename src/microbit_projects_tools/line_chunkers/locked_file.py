"""
Opens a file for reading so that, while it is open, other programs cannot change it.

On Windows the system enforces it: the file is opened without sharing the writing, so a
program that tries to write, delete or rename it gets an error, and one that only reads
it (e.g. to look at it in the Notepad) can. If another program already has it open for
writing, it cannot be opened here.

On Linux locks are advisory: only the programs that ask for the lock (fcntl.flock)
respect it, and any other program can still write.
"""

import sys
from pathlib import Path
from typing import BinaryIO, cast

if sys.platform == "win32":
    import ctypes
    import msvcrt
    import os
    from ctypes import wintypes

    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x00000001
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    def open_file_that_others_cannot_modify(file_path: Path) -> BinaryIO:
        """
        Opens a file for reading, denying other programs the writing until it is closed.

        Args:
            file_path: The file to open.

        Raises:
            OSError: If the file does not exist, or another program is writing it.
        """
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.restype = wintypes.HANDLE
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        file_handle = create_file(
            str(file_path),
            GENERIC_READ,
            FILE_SHARE_READ,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        could_not_open = file_handle == INVALID_HANDLE_VALUE
        if could_not_open:
            raise ctypes.WinError(ctypes.get_last_error())
        file_descriptor = msvcrt.open_osfhandle(file_handle, os.O_RDONLY)
        return cast(BinaryIO, os.fdopen(file_descriptor, "rb"))

else:
    import fcntl

    def open_file_that_others_cannot_modify(file_path: Path) -> BinaryIO:
        """
        Opens a file for reading with a shared lock, until it is closed.

        Args:
            file_path: The file to open.

        Raises:
            OSError: If the file does not exist, or another program holds an exclusive
                lock on it.
        """
        open_file = file_path.open("rb")
        try:
            fcntl.flock(open_file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            open_file.close()
            raise
        return cast(BinaryIO, open_file)
