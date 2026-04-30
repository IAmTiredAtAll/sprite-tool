"""
Aseprite (.aseprite) 文件格式写入器

基于 Aseprite v1.3 二进制文件格式规范：
https://github.com/aseprite/aseprite/blob/main/docs/ase-file-specs.md
"""

import struct
from typing import List, Optional
from PIL import Image
import io

# ---- 常量定义 ----
ASE_HEADER_SIZE = 128  # v1.3 header size (was 32 in very old versions)

# Color modes
COLOR_MODE_RGBA = 32

# Chunk types
CHUNK_LAYER = 0x2004
CHUNK_CEL = 0x2005
CHUNK_PALETTE = 0x2019

# Layer types
LAYER_NORMAL = 0
LAYER_GROUP = 1

# Cel types
CEL_COMPRESSED = 2  # 用 zlib 压缩


def _create_layer_chunk(layer_index: int, layer_name: str,
                        opacity: int = 255) -> bytes:
    """创建 Layer Chunk"""
    name_bytes = layer_name.encode("utf-8")
    # flags: 1 = visible
    flags = 1
    layer_type = LAYER_NORMAL
    child_level = 0  # 不在组内
    blend_mode = 0  # Normal

    # 计算 chunk 大小：固定部分 + 名称(含 null 结尾)
    fixed_size = 4 + 2 + 2 + 2 + 2 + 4 + 4 + 4 + 2
    chunk_size = fixed_size + len(name_bytes) + 1

    buf = io.BytesIO()
    buf.write(struct.pack("<I", CHUNK_LAYER))
    buf.write(struct.pack("<I", chunk_size))
    buf.write(struct.pack("<H", flags))
    buf.write(struct.pack("<H", layer_type))
    buf.write(struct.pack("<H", child_level))
    buf.write(struct.pack("<H", 0))  # default layer width
    buf.write(struct.pack("<H", 0))  # default layer height
    buf.write(struct.pack("<I", blend_mode))
    buf.write(struct.pack("<B", opacity))
    buf.write(b"\x00" * 3)  # padding
    buf.write(name_bytes)
    buf.write(b"\x00")  # null terminator
    return buf.getvalue()


def _create_cel_chunk(layer_index: int, x: int, y: int,
                      pixel_data: bytes, width: int, height: int) -> bytes:
    """创建 Cel Chunk（压缩格式）"""
    import zlib

    compressed = zlib.compress(pixel_data)

    fixed_size = 4 + 2 + 2 + 4 + 2 + 4 + 4
    chunk_size = fixed_size + len(compressed)

    buf = io.BytesIO()
    buf.write(struct.pack("<I", CHUNK_CEL))
    buf.write(struct.pack("<I", chunk_size))
    buf.write(struct.pack("<H", layer_index))
    buf.write(struct.pack("<H", x))
    buf.write(struct.pack("<I", y))
    buf.write(struct.pack("<H", CEL_COMPRESSED))
    buf.write(struct.pack("<H", width))
    buf.write(struct.pack("<H", height))
    buf.write(compressed)
    return buf.getvalue()


def _create_palette_chunk() -> bytes:
    """创建默认调色板 Chunk（RGBA 模式需要，可选）"""
    # 创建一个包含 256 色的调色板
    palette_size = 256

    buf = io.BytesIO()
    buf.write(struct.pack("<I", CHUNK_PALETTE))

    # 先占位 chunk size
    chunk_size_pos = buf.tell()
    buf.write(struct.pack("<I", 0))

    buf.write(struct.pack("<I", 0))  # 调色板大小（新格式 = 0）
    buf.write(struct.pack("<H", 0))  # 第一个颜色索引
    buf.write(struct.pack("<H", palette_size))  # 颜色数量

    for i in range(palette_size):
        # flag: 1 = has name
        buf.write(struct.pack("<H", 1))
        buf.write(struct.pack("<B", 0))   # R
        buf.write(struct.pack("<B", 0))   # G
        buf.write(struct.pack("<B", 0))   # B
        buf.write(struct.pack("<B", 255)) # A
        buf.write(b"\x00")  # 空名称

    total_size = buf.tell()
    # 回到 chunk size 位置写入
    buf.seek(chunk_size_pos)
    buf.write(struct.pack("<I", total_size - 8))  # exclude chunk type & size
    buf.seek(total_size)

    return buf.getvalue()


def _create_frame_header(frame_duration: int = 100) -> bytes:
    """创建 Frame Header"""
    buf = io.BytesIO()
    buf.write(struct.pack("<I", 0xF1FA))        # magic (not used for frame header, but starts with this field)
    # 实际上 frame 的格式是：dword magic (0x0000F1FA), dword old, dword duration
    buf.write(struct.pack("<I", 0x0000F1FA))    # magic number (frame)
    buf.write(struct.pack("<I", 0))             # old field
    buf.write(struct.pack("<I", frame_duration)) # 帧持续时间 (ms)
    return buf.getvalue()


def _rgba_to_aseprite_pixels(image: Image.Image) -> bytes:
    """将 PIL RGBA 图像转换为 Aseprite 像素数据格式。
    Aseprite RGBA 的字节序是 BGRA (Blue-Green-Red-Alpha)。
    """
    img = image.convert("RGBA")
    arr = bytearray(img.tobytes())  # RGBA bytes

    # 重新排列 RGBA → BGRA
    pixels = bytearray(len(arr))
    for i in range(0, len(arr), 4):
        pixels[i]     = arr[i + 2]  # B <- R
        pixels[i + 1] = arr[i + 1]  # G <- G
        pixels[i + 2] = arr[i]      # R <- B
        pixels[i + 3] = arr[i + 3]  # A <- A

    return bytes(pixels)


def write_aseprite(filepath: str,
                   frames: List[Image.Image],
                   layer_name: str = "Layer 1",
                   frame_duration: int = 100,
                   pixel_w: Optional[int] = None,
                   pixel_h: Optional[int] = None):
    """
    将 PIL Image 列表写入 .aseprite 文件。

    Args:
        filepath: 输出文件路径
        frames: PIL Image 列表（每帧一张图）
        layer_name: 图层名称
        frame_duration: 每帧持续时间 (ms)
        pixel_w: 强制输出宽度（默认取第一帧宽）
        pixel_h: 强制输出高度（默认取第一帧高）
    """
    if not frames:
        raise ValueError("至少需要一帧")

    first = frames[0].convert("RGBA")
    width = pixel_w or first.width
    height = pixel_h or first.height

    num_frames = len(frames)

    # ---- 写入文件头 (128 bytes) ----
    header = io.BytesIO()
    header.write(b"ASEF")                          # 魔数
    header.write(struct.pack("<H", num_frames & 0xFFFF))  # 帧数 (低16位)
    header.write(struct.pack("<H", num_frames >> 16))  # 帧数 (高16位)
    header.write(struct.pack("<H", width))          # 宽度
    header.write(struct.pack("<H", height))         # 高度
    header.write(struct.pack("<H", COLOR_MODE_RGBA)) # 颜色模式
    header.write(struct.pack("<I", 0))              # 调色板索引 (忽略)
    header.write(b"\x00" * 16)                      # 预留
    header.write(struct.pack("<I", 0))              # 透明色索引 (忽略)
    header.write(b"\x00" * 4)                       # UTC 时间 (忽略)
    header.write(b"\x00" * 4)                       # 预留
    header.write(struct.pack("<I", 0))              # 渐变透明度 (忽略)
    header.write(struct.pack("<I", 0))              # 渐变帧数 (忽略)
    header.write(struct.pack("<I", 0))              # 渐变方向 (忽略)
    header.write(b"\x00" * 8)                       # 预留
    header.write(struct.pack("<H", 0))  # 调色板数量 (低16位)
    header.write(struct.pack("<H", 0))  # 调色板数量 (高16位)
    header.write(struct.pack("<H", 0))  # 调色板索引数量 (低16位)
    header.write(struct.pack("<H", 0))  # 调色板索引数量 (高16位)
    header.write(b"\x00" * 96)  # 填充到 128 bytes
    header.seek(0)
    header_bytes = header.read(ASE_HEADER_SIZE)

    # ---- 构建所有帧的 chunk 数据 ----
    all_frame_data = []

    for frame_idx, frame_img in enumerate(frames):
        frame_img_rgba = frame_img.convert("RGBA")

        # 调整到统一尺寸
        if frame_img_rgba.width != width or frame_img_rgba.height != height:
            resized = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            resized.paste(frame_img_rgba, (0, 0))
            frame_img_rgba = resized

        # Layer chunk（只在第一帧写入）
        layer_chunk_data = b""
        if frame_idx == 0:
            layer_chunk_data = _create_layer_chunk(0, layer_name)

        # 像素数据
        pixel_data = _rgba_to_aseprite_pixels(frame_img_rgba)
        cel_chunk_data = _create_cel_chunk(0, 0, 0, pixel_data, width, height)

        # 本帧的所有 chunk
        frame_chunks = layer_chunk_data + cel_chunk_data

        # Frame bytes: dword size + dword magic + dword duration + chunks
        frame_size = 4 + 4 + 4 + len(frame_chunks)  # 3 dw + chunks
        frame_bytes = io.BytesIO()
        frame_bytes.write(struct.pack("<I", frame_size))
        frame_bytes.write(struct.pack("<I", 0x0000F1FA))  # magic
        frame_bytes.write(struct.pack("<I", frame_duration))
        frame_bytes.write(frame_chunks)
        all_frame_data.append(frame_bytes.getvalue())

    # ---- 写入最终文件 ----
    with open(filepath, "wb") as f:
        f.write(header_bytes)
        for frame_data in all_frame_data:
            f.write(frame_data)

    print(f"[OK] 已导出: {filepath} ({width}x{height}, {num_frames} 帧)")
