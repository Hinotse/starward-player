"""Native Windows file drop support for our Tk window (WM_DROPFILES)."""
import ctypes as C


class FileDropBridge:
    def __init__(self, root, callback):
        self.user = C.WinDLL("user32", use_last_error=True)
        self.shell = C.WinDLL("shell32", use_last_error=True)
        self.user.GetAncestor.argtypes = [C.c_void_p, C.c_uint]
        self.user.GetAncestor.restype = C.c_void_p
        self.user.SetWindowLongPtrW.argtypes = [C.c_void_p, C.c_int, C.c_void_p]
        self.user.SetWindowLongPtrW.restype = C.c_void_p
        self.user.CallWindowProcW.argtypes = [C.c_void_p, C.c_void_p, C.c_uint, C.c_size_t, C.c_ssize_t]
        self.user.CallWindowProcW.restype = C.c_ssize_t
        self.shell.DragAcceptFiles.argtypes = [C.c_void_p, C.c_int]
        self.shell.DragQueryFileW.argtypes = [C.c_void_p, C.c_uint, C.c_wchar_p, C.c_uint]
        self.shell.DragQueryFileW.restype = C.c_uint
        self.shell.DragFinish.argtypes = [C.c_void_p]
        self.hwnd = self.user.GetAncestor(root.winfo_id(), 2)
        procedure_type = C.WINFUNCTYPE(C.c_ssize_t, C.c_void_p, C.c_uint, C.c_size_t, C.c_ssize_t)

        def handle(hwnd, message, wparam, lparam):
            if message == 0x233:
                try:
                    paths = []
                    for index in range(self.shell.DragQueryFileW(wparam, 0xffffffff, None, 0)):
                        size = self.shell.DragQueryFileW(wparam, index, None, 0)+1
                        path = C.create_unicode_buffer(size)
                        self.shell.DragQueryFileW(wparam, index, path, size)
                        paths.append(path.value)
                    callback(paths)
                finally:
                    self.shell.DragFinish(wparam)
                return 0
            return self.user.CallWindowProcW(self.previous, hwnd, message, wparam, lparam)

        self.procedure = procedure_type(handle)
        self.previous = self.user.SetWindowLongPtrW(self.hwnd, -4, C.cast(self.procedure, C.c_void_p))
        if not self.previous:
            raise C.WinError(C.get_last_error())
        self.shell.DragAcceptFiles(self.hwnd, True)

    def close(self):
        if self.previous:
            self.shell.DragAcceptFiles(self.hwnd, False)
            self.user.SetWindowLongPtrW(self.hwnd, -4, self.previous)
            self.previous = None
