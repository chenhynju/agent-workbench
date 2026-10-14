"""Bind a dedicated Microsoft process through its documented native object model."""
import ctypes
import uuid

import pythoncom
import win32com.client
import win32gui
import win32process


def native_application(pid, kind):
    if kind == "ppt":
        # Fixed Microsoft's CLSID bypasses WPS's ProgID mapping. Empty /AUTOMATION
        # instances have no paneClassDC until a presentation is opened.
        app = win32com.client.GetActiveObject("{91493441-5A91-11CF-8700-00AA0060263B}")
        instances = set()
        def collect_ppt(hwnd, _):
            if win32gui.GetClassName(hwnd) == "PPTFrameClass":
                instances.add(win32process.GetWindowThreadProcessId(hwnd)[1])
        win32gui.EnumWindows(collect_ppt, None)
        if instances != {pid}:
            raise RuntimeError("Microsoft PowerPoint ROT instance is not the dedicated PID")
        return app
    windows, children = [], []
    def collect(hwnd, _):
        if win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
            windows.append(hwnd)
    win32gui.EnumWindows(collect, None)
    for hwnd in windows:
        win32gui.EnumChildWindows(hwnd, lambda child, _: children.append(child), None)
    expected = {"word": "_WwG", "ppt": "paneClassDC"}[kind]
    candidates = [hwnd for hwnd in children if win32gui.GetClassName(hwnd) == expected]
    if not candidates:
        raise RuntimeError("Dedicated Office native document window not ready")
    iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("00020400-0000-0000-C000-000000000046").bytes_le)
    pointer = ctypes.c_void_p()
    method = ctypes.OleDLL("oleacc").AccessibleObjectFromWindow
    method.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    method.restype = ctypes.c_long
    method(candidates[0], 0xFFFFFFF0, iid, ctypes.byref(pointer))
    if not pointer.value:
        raise RuntimeError("Dedicated native object unavailable")
    native = win32com.client.Dispatch(pythoncom.ObjectFromAddress(pointer.value, pythoncom.IID_IDispatch))
    return native.Application
