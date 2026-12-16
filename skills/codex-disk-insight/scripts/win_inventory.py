"""Batch enumeration and conservative change detection on Windows."""
import ctypes as c
import os
from ctypes import wintypes as w
from struct import unpack_from

dll = c.WinDLL('kernel32', use_last_error=True)
def bind(name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn

open_dir = bind('CreateFileW', w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
read_dir = bind('GetFileInformationByHandleEx', w.BOOL, w.HANDLE, c.c_int, w.LPVOID, w.DWORD)
close = bind('CloseHandle', w.BOOL, w.HANDLE)
watch = bind('FindFirstChangeNotificationW', w.HANDLE, w.LPCWSTR, w.BOOL, w.DWORD)
wait = bind('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
stop = bind('FindCloseChangeNotification', w.BOOL, w.HANDLE)
INVALID = w.HANDLE(-1).value

class Changes:
    def __init__(self, roots):
        self.roots = tuple(roots)
        self.handles = [watch(str(p), True, 0x15f) for p in roots]
    def clean(self, roots):
        return self.roots == tuple(roots) and all(h != INVALID and wait(h, 0) == 258 for h in self.handles)
    def close(self):
        for h in self.handles:
            if h != INVALID:
                stop(h)
        self.handles.clear()

def entries(directory, buf):
    # FILE_LIST_DIRECTORY, share read/write/delete, OPEN_EXISTING, BACKUP_SEMANTICS.
    h = open_dir(directory, 1, 7, None, 3, 0x02000000, None)
    if h == INVALID:
        raise c.WinError(c.get_last_error())
    try:
        # FileIdExtdDirectoryInfo: size, attributes, name length, FILE_ID_128.
        while read_dir(h, 19, buf, len(buf)):
            pos = 0
            while True:
                step, size, attrs, length, low, high = unpack_from('<I36xQ8xII8xQQ', buf, pos)
                name = c.wstring_at(c.addressof(buf)+pos+88, length//2)
                if name not in ('.','..'):
                    yield name, attrs, size, low | (high << 64)
                if not step:
                    break
                pos += step
        if c.get_last_error() != 18:
            raise c.WinError(c.get_last_error())
    finally:
        close(h)
