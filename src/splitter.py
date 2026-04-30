"""
区块拆分模块 - 将图像区域按网格拆分为多个子图
"""

from typing import List, Tuple
from PIL import Image

from src.algorithm import average_tile_color


def generate_grid(bbox: Tuple[int, int, int, int],
                  tile_size: int) -> List[Tuple[int, int, int, int]]:
    """
    在边界框内生成 tile_size x tile_size 的网格。

    Args:
        bbox: (x, y, w, h) 区块边界框
        tile_size: 网格单元尺寸 (16 或 32)

    Returns:
        List[(x, y, w, h)] 每个网格单元的边界框
    """
    x, y, w, h = bbox
    tiles = []

    # 从左上角开始，按 tile_size 步进
    for ty in range(y, y + h, tile_size):
        for tx in range(x, x + w, tile_size):
            # 计算实际 tile 宽高（边缘处可能不足 tile_size）
            tw = min(tile_size, x + w - tx)
            th = min(tile_size, y + h - ty)
            if tw > 0 and th > 0:
                tiles.append((tx, ty, tw, th))

    return tiles


def split_into_tiles(image: Image.Image,
                     bbox: Tuple[int, int, int, int],
                     tile_size: int) -> List[Image.Image]:
    """
    将图像中的指定区域拆分为多个 tile_size 子图。

    Args:
        image: 源图
        bbox: (x, y, w, h) 区块边界框
        tile_size: 网格单元尺寸

    Returns:
        List[Image] 每个网格子图（RGBA 格式）
    """
    grid = generate_grid(bbox, tile_size)
    img = image.convert("RGBA")
    tiles = []

    for tx, ty, tw, th in grid:
        tile = img.crop((tx, ty, tx + tw, ty + th))
        # 如果 tile 尺寸不足 tile_size，用透明色填充到标准尺寸
        if tw < tile_size or th < tile_size:
            full_tile = Image.new("RGBA", (tile_size, tile_size), (0, 0, 0, 0))
            full_tile.paste(tile, (0, 0))
            tile = full_tile
        tiles.append(tile)

    return tiles


def split_object_into_colored_tiles(
    image: Image.Image,
    bbox: Tuple[int, int, int, int],
    tile_size: int = 16
) -> Tuple[List[Image.Image], List[Tuple[int, int, int, int]], Tuple[int, int, int, int]]:
    """
    将检测到的物体按宽高比例拆分为纯色方块网格。

    流程：
    1. 取物体 bbox (x, y, w, h)
    2. 按 tile_size 计算网格：cols = ceil(w/tile_size), rows = ceil(h/tile_size)
    3. 每个格子计算区域内像素的平均颜色
    4. 生成纯色方块图像

    Args:
        image: 源图
        bbox: 物体的边界框 (x, y, w, h)，来自流水算法检测结果
        tile_size: 方块尺寸 (16 或 32)

    Returns:
        (tiles, grid, (cols, rows, side))
        - tiles: List[Image] 每个纯色块 (tile_size x tile_size)
        - grid: List[(x, y, w, h)] 每个方块在原图上的位置
        - (cols, rows, side): 网格列数、行数、方块尺寸
    """
    x, y, w, h = bbox
    img = image.convert("RGBA")

    # 按 tile_size 计算网格行列数
    cols = (w + tile_size - 1) // tile_size  # ceil 除法
    rows = (h + tile_size - 1) // tile_size

    tiles = []
    grid = []

    for row in range(rows):
        for col in range(cols):
            tx = x + col * tile_size
            ty = y + row * tile_size
            tw = min(tile_size, x + w - tx)
            th = min(tile_size, y + h - ty)

            # 计算该方块区域的像素平均颜色
            avg_color = average_tile_color(img, tx, ty, tile_size)

            # 创建纯色方块 (始终是 tile_size x tile_size，不足的部分保持纯色)
            tile_img = Image.new("RGBA", (tile_size, tile_size), avg_color)
            tiles.append(tile_img)
            grid.append((tx, ty, tw, th))

    return tiles, grid, (cols, rows, tile_size)
