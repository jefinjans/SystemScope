"""Read the x64 Windows SYSTEM_PROCESS_INFORMATION list in one query."""
import ctypes
import struct


class WindowsSnapshot:
    def __init__(self):
        self.query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
        self.query.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
                               ctypes.POINTER(ctypes.c_ulong)]
        self.query.restype = ctypes.c_ulong
        self.capacity = 1024 * 1024

    def read(self):
        length = ctypes.c_ulong()
        while self.capacity <= 64 * 1024 * 1024:
            data = ctypes.create_string_buffer(self.capacity)
            status = self.query(5, data, self.capacity, ctypes.byref(length))
            if status == 0:
                if not 0 < length.value <= self.capacity:
                    raise ValueError("Invalid Windows process list length")
                return decode(data, length.value)
            if status != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH
                raise OSError(f"Windows process snapshot status {status:#x}")
            self.capacity = max(self.capacity * 2, length.value + 65536)
        raise OSError("Windows process snapshot exceeds buffer limit")


def decode(data, length):
    # x64 prefix through WorkingSetSize. The variable thread array follows.
    base = ctypes.addressof(data)
    rows = []
    offset = 0
    while offset + 152 <= length:
        step, = struct.unpack_from("<I", data, offset)
        created, user, kernel = struct.unpack_from("<3q", data, offset + 32)
        size, _, address = struct.unpack_from("<HH4xQ", data, offset + 56)
        pid, = struct.unpack_from("<Q", data, offset + 80)
        rss, = struct.unpack_from("<Q", data, offset + 144)
        name = "System Idle Process" if pid == 0 else None
        if size:
            start = address - base
            if size % 2 or start < 0 or start + size > length:
                raise ValueError("Invalid Windows process name bounds")
            name = data[start:start + size].decode("utf-16-le", errors="replace")
        rows.append((pid, name, created, (user + kernel) / 10000000, rss))
        if step == 0:
            return rows
        if step < 152:
            break
        offset += step
    raise ValueError("Invalid Windows process record bounds")
