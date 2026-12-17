"""Recycle a single filesystem item through the Windows Shell."""
import ctypes as c
from ctypes import wintypes as w
from uuid import UUID


_ptr = c.c_void_p
_out = c.POINTER(_ptr)
_shell_item = UUID('43826d1e-e718-42ee-bc55-a1e261c37bfe').bytes_le
_transfer = UUID('d5e346a1-f753-4932-b403-4574800e2498').bytes_le
_transfer_source = UUID('00adb003-bde9-45c6-8e29-d09f9353e108').bytes_le
_recycle_bin = UUID('b7534046-3ecb-4c18-be4e-64cd4cb7d6ac').bytes_le

_ole = c.OleDLL('ole32')
_ole.CoInitializeEx.argtypes = (_ptr, w.DWORD)
_uninitialize = c.WinDLL('ole32').CoUninitialize
_uninitialize.restype = None
_shell = c.OleDLL('shell32')
_shell.SHCreateItemFromParsingName.argtypes = (w.LPCWSTR, _ptr, _ptr, _out)
_shell.SHGetKnownFolderItem.argtypes = (_ptr, w.DWORD, w.HANDLE, _ptr, _out)

# COM vtable slots from shobjidl_core.h, including IUnknown.
_release = c.WINFUNCTYPE(w.ULONG)(2, 'Release')
_bind = c.WINFUNCTYPE(c.HRESULT, _ptr, _ptr, _ptr, _out)(3, 'BindToHandler')
_recycle = c.WINFUNCTYPE(c.HRESULT, _ptr, _ptr, w.DWORD, _out)(8, 'RecycleItem')


def recycle(path):
    """ITransferSource::RecycleItem has no permanent-delete fallback."""
    parent, source, item, target, result = (_ptr() for _ in range(5))
    _ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED on this request thread
    try:
        _shell.SHCreateItemFromParsingName(str(path.parent), None, _shell_item, c.byref(parent))
        _bind(parent, None, _transfer, _transfer_source, c.byref(source))
        _shell.SHCreateItemFromParsingName(str(path), None, _shell_item, c.byref(item))
        _shell.SHGetKnownFolderItem(_recycle_bin, 0, None, _shell_item, c.byref(target))
        _recycle(source, item, target, 0, c.byref(result))
        if not result:
            raise OSError('Windows 未确认移入回收站。')
    finally:
        for interface in (result, target, item, source, parent):
            if interface:
                _release(interface)
        _uninitialize()
