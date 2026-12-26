import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathlib import Path

MAX_BYTES = 1_048_576
TARGET_WIDTH = 1024
TARGET_HEIGHT = 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ASSET_CANDIDATES = (
    Path(__file__).resolve().parent / "assets" / "entry_image.png",
    Path(__file__).resolve().parent / "assets" / "entry_image.jpg",
)
DEFAULT_OUTPUT = Path("/output/entry.png")


def inspect_png(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or not data.startswith(PNG_SIGNATURE):
        raise ValueError("Invalid PNG header")
    chunk_len, chunk_type = struct.unpack(">I4s", data[8:16])
    if chunk_type != b"IHDR" or chunk_len != 13:
        raise ValueError("Missing or malformed PNG IHDR chunk")
    width, height = struct.unpack(">II", data[16:24])
    if b"IEND" not in data[-16:]:
        raise ValueError("Truncated PNG: missing IEND chunk")
    return width, height


def inspect_jpeg(data: bytes) -> tuple[int, int]:
    if len(data) < 4 or data[:2] != b"\xff\xd8" or data[-2:] != b"\xff\xd9":
        raise ValueError("Invalid or truncated JPEG image")
    idx = 2
    n = len(data)
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3,
        0xC5, 0xC6, 0xC7, 0xC9,
        0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while idx + 3 < n:
        if data[idx] != 0xFF:
            raise ValueError(f"Corrupt JPEG marker stream at byte {idx}")
        while idx < n and data[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = data[idx]
        idx += 1
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
        if seg_len < 2 or idx + seg_len > n:
            raise ValueError("Invalid JPEG segment length")
        if marker in sof_markers:
            if seg_len < 7:
                raise ValueError("Truncated JPEG SOF segment")
            height, width = struct.unpack(">HH", data[idx + 3 : idx + 7])
            return width, height
        idx += seg_len
    raise ValueError("JPEG SOF dimension marker not found")


def validate_image_bytes(data: bytes) -> tuple[str, int, int]:
    if not data:
        raise ValueError("Image payload is empty")
    if len(data) > MAX_BYTES:
        raise ValueError(f"Image exceeds 1 MiB cap: {len(data)} bytes")
    if data.startswith(PNG_SIGNATURE):
        width, height = inspect_png(data)
        fmt = "PNG"
    elif data.startswith(b"\xff\xd8"):
        width, height = inspect_jpeg(data)
        fmt = "JPEG"
    else:
        raise ValueError("Unsupported image format; expected PNG or JPEG")
    if (width, height) != (TARGET_WIDTH, TARGET_HEIGHT):
        raise ValueError(
            f"Unexpected dimensions {width}x{height}; expected {TARGET_WIDTH}x{TARGET_HEIGHT}"
        )
    return fmt, width, height


def resolve_asset_path() -> Path:
    for path in ASSET_CANDIDATES:
        if path.is_file():
            return path
    tried = ", ".join(str(p) for p in ASSET_CANDIDATES)
    raise FileNotFoundError(f"No bundled image asset found (checked: {tried})")


def emit_entry(output_path: Path = DEFAULT_OUTPUT) -> tuple[str, int, int, int]:
    asset_path = resolve_asset_path()
    data = asset_path.read_bytes()
    fmt, width, height = validate_image_bytes(data)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_bytes(data)
    os.replace(tmp_path, output_path)
    return fmt, width, height, len(data)


if __name__ == "__main__":
    out = Path(os.environ.get("MAKEFUN_OUTPUT_PATH", str(DEFAULT_OUTPUT)))
    fmt, width, height, written = emit_entry(out)
    print(f"Wrote verified {fmt} {width}x{height} ({written} bytes) to {out}")
