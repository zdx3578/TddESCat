"""Optional system codecs for the detached public archive. No process-wide library configuration."""
import ctypes as ct
from contextlib import contextmanager

# libdeflate consumes a whole input buffer. Use the usual streaming gzip writer above this size.
GZIP_LIMIT = 64 << 20


def _load(name):
    try:
        return ct.CDLL(name)
    except OSError as exc:
        raise ValueError(f"public archive: optional system library {name} unavailable") from exc


def _bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn


@contextmanager
def deflater():
    """Reuse one compressor, including across empty files. Output is ordinary gzip."""
    lib = _load("libdeflate.so.0")
    ptr, size = ct.c_void_p, ct.c_size_t
    allocate = _bind(lib, "libdeflate_alloc_compressor", ptr, ct.c_int)
    free = _bind(lib, "libdeflate_free_compressor", None, ptr)
    bound = _bind(lib, "libdeflate_gzip_compress_bound", size, ptr, size)
    compress = _bind(lib, "libdeflate_gzip_compress", size, ptr, ptr, size, ptr, size)
    context = allocate(1)
    if not context:
        raise MemoryError("public archive: could not allocate a gzip compressor")

    def encode(data):
        if not context:
            raise ValueError("public archive: closed gzip compressor")
        if len(data) > GZIP_LIMIT:
            raise ValueError("public archive: use streaming gzip for oversized members")
        dest = ct.create_string_buffer(bound(context, len(data)))
        length = compress(context, data, len(data), dest, len(dest))
        if not 0 < length <= len(dest):
            raise ValueError("public archive: gzip compression failed")
        return memoryview(dest).cast("B")[:length]

    try:
        yield encode
    finally:
        free(context)
        context = None


class Zstd:
    """One independent, sized frame per block. Never accept skippable frames or trailing bytes."""

    def __init__(self):
        lib = _load("libzstd.so.1")
        ptr, size = ct.c_void_p, ct.c_size_t
        self.bound = _bind(lib, "ZSTD_compressBound", size, size)
        self._compress = _bind(lib, "ZSTD_compress", size, ptr, size, ptr, size, ct.c_int)
        self._frame = _bind(lib, "ZSTD_findFrameCompressedSize", size, ptr, size)
        self._size = _bind(lib, "ZSTD_getFrameContentSize", ct.c_ulonglong, ptr, size)
        self._decompress = _bind(lib, "ZSTD_decompress", size, ptr, size, ptr, size)

    def encode(self, data):
        dest = ct.create_string_buffer(self.bound(len(data)))
        length = self._compress(dest, len(dest), data, len(data), 3)
        if not 0 < length <= len(dest):
            raise ValueError("public archive: Zstd compression failed")
        return memoryview(dest).cast("B")[:length]

    def decode(self, frame, expected):
        # The archive first bounds both sizes by its fixed block size. Native
        # errors are encoded above the valid range of every length below.
        if (not frame.startswith(b"\x28\xb5\x2f\xfd") or self._frame(frame, len(frame)) != len(frame)
                or self._size(frame, len(frame)) != expected):
            raise ValueError("public archive: malformed or concatenated Zstd frame")
        dest = ct.create_string_buffer(max(1, expected))
        if self._decompress(dest, expected, frame, len(frame)) != expected:
            raise ValueError("public archive: Zstd decompression failed")
        return memoryview(dest).cast("B")[:expected]
