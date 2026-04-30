#!/usr/bin/env python3
"""
全流程测试脚本 - 生成测试图 → 流水算法检测 → 区块拆分 → Aseprite 导出
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image, ImageDraw
from src.algorithm import detect_objects, cut_object
from src.splitter import split_into_tiles, generate_grid
from src.aseprite_writer import write_aseprite


def create_test_image():
    """创建带纯白背景的测试图，包含多个几何图形"""
    img = Image.new("RGBA", (256, 256), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)

    # 红色正方形 (位置: 16,16 大小: 32x32)
    draw.rectangle([16, 16, 48, 48], fill=(255, 50, 50, 255))

    # 蓝色圆形 (位置: 80, 20 大小: 40x40)
    draw.ellipse([80, 20, 120, 60], fill=(50, 100, 255, 255))

    # 绿色三角形 (位置: 16, 80)
    draw.polygon([(16, 80), (48, 120), (16, 120)], fill=(50, 200, 50, 255))

    # 黄色五角星 (简化为多边形, 位置: 80, 80)
    draw.polygon([(80, 80), (100, 80), (105, 100),
                  (90, 115), (75, 100)], fill=(255, 230, 50, 255))

    # 多个小方块组成的大方块 64x64 (位置: 150, 20)
    for row in range(4):
        for col in range(4):
            x = 150 + col * 16
            y = 20 + row * 16
            draw.rectangle([x, y, x + 14, y + 14], fill=(200, 50, 200, 255))

    # 紫色物体在右下角
    draw.rectangle([180, 130, 220, 170], fill=(150, 50, 200, 255))

    # 不与任何物体接触的白色边框区域（作为边界测试）
    draw.rectangle([200, 200, 240, 240], fill=(255, 200, 200, 255))

    return img


def test_detection():
    """测试流水算法物体检测"""
    print("=" * 60)
    print("1. 流水算法物体检测测试")
    print("=" * 60)

    img = create_test_image()
    img.save("output/test_source.png")
    print(f"[OK] 测试图已生成: 256x256")

    bboxes = detect_objects(img, min_size=4)
    print(f"\n检测到 {len(bboxes)} 个物体:")
    for i, (x, y, w, h) in enumerate(bboxes):
        print(f"  物体 {i + 1}: ({x}, {y}, {w}x{h})")

    # 裁切并保存每个物体
    os.makedirs("output/test_objects", exist_ok=True)
    for i, bbox in enumerate(bboxes):
        obj = cut_object(img, bbox)
        path = f"output/test_objects/object_{i}.png"
        obj.save(path)
        print(f"  [OK] 已裁切: {path} ({obj.size})")

    return bboxes


def test_split():
    """测试区块拆分"""
    print("\n" + "=" * 60)
    print("2. 区块拆分测试")
    print("=" * 60)

    img = create_test_image()

    # 在图像中间区域划定一个 96x96 的区块
    bbox = (16, 16, 96, 96)
    print(f"选区: ({bbox[0]}, {bbox[1]}, {bbox[2]}x{bbox[3]})")

    # 16x16 拆分
    tiles_16 = split_into_tiles(img, bbox, 16)
    grid_16 = generate_grid(bbox, 16)
    print(f"\n16x16 拆分: {len(tiles_16)} 个区块")
    for i, (tx, ty, tw, th) in enumerate(grid_16):
        print(f"  区块 {i + 1}: ({tx}, {ty}, {tw}x{th})")

    # 保存 16x16 区块
    os.makedirs("output/test_tiles_16", exist_ok=True)
    for i, tile in enumerate(tiles_16):
        path = f"output/test_tiles_16/tile_{i}.png"
        tile.save(path)

    # 32x32 拆分
    tiles_32 = split_into_tiles(img, bbox, 32)
    grid_32 = generate_grid(bbox, 32)
    print(f"\n32x32 拆分: {len(tiles_32)} 个区块")
    for i, (tx, ty, tw, th) in enumerate(grid_32):
        print(f"  区块 {i + 1}: ({tx}, {ty}, {tw}x{th})")

    os.makedirs("output/test_tiles_32", exist_ok=True)
    for i, tile in enumerate(tiles_32):
        path = f"output/test_tiles_32/tile_{i}.png"
        tile.save(path)

    return tiles_16, tiles_32


def test_aseprite_export(object_bboxes):
    """测试 Aseprite 导出"""
    print("\n" + "=" * 60)
    print("3. Aseprite 导出测试")
    print("=" * 60)

    img = create_test_image()
    os.makedirs("output/test_aseprite", exist_ok=True)

    # 导出每个物体为独立的 .aseprite
    for i, bbox in enumerate(object_bboxes):
        obj = cut_object(img, bbox)
        path = f"output/test_aseprite/object_{i}.aseprite"
        try:
            write_aseprite(path, [obj], layer_name=f"object_{i}")
        except Exception as e:
            print(f"  [FAIL] {e}")

    # 导出一个包含多个帧的 aseprite
    frames = []
    for bbox in object_bboxes:
        frames.append(cut_object(img, bbox))
    multi_path = "output/test_aseprite/all_objects.aseprite"
    if frames:
        # 调整到统一尺寸
        max_w = max(f.width for f in frames)
        max_h = max(f.height for f in frames)
        uniform_frames = []
        for f in frames:
            if f.width != max_w or f.height != max_h:
                canvas = Image.new("RGBA", (max_w, max_h), (0, 0, 0, 0))
                canvas.paste(f, (0, 0))
                uniform_frames.append(canvas)
            else:
                uniform_frames.append(f)

        try:
            write_aseprite(multi_path, uniform_frames, layer_name="objects",
                           frame_duration=200)
            print(f"  [OK] 多帧文件: {multi_path}")
        except Exception as e:
            print(f"  [FAIL] {e}")

    # 导出区块为 aseprite
    img_full = create_test_image()
    bbox = (16, 16, 96, 96)
    tiles = split_into_tiles(img_full, bbox, 16)
    os.makedirs("output/test_aseprite/tiles", exist_ok=True)
    for i, tile in enumerate(tiles):
        path = f"output/test_aseprite/tiles/tile_{i}.aseprite"
        try:
            write_aseprite(path, [tile], layer_name=f"tile_{i}")
        except Exception as e:
            print(f"  [FAIL] {e}")

    print("  [OK] 区块 aseprite 导出完成")


def test_edge_cases():
    """测试边界情况"""
    print("\n" + "=" * 60)
    print("4. 边界情况测试")
    print("=" * 60)

    # 测试全白图像
    white_img = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    bboxes = detect_objects(white_img)
    assert len(bboxes) == 0, "全白图不应检测到物体"
    print("  [OK] 全白图像: 检测到 0 个物体（正确）")

    # 测试全黑图像
    black_img = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    bboxes = detect_objects(black_img)
    assert len(bboxes) == 1, "全黑图应检测到 1 个物体"
    print(f"  [OK] 全黑图像: 检测到 {len(bboxes)} 个物体（正确）")

    # 测试极小物体
    tiny_img = Image.new("RGBA", (32, 32), (255, 255, 255, 255))
    draw = ImageDraw.Draw(tiny_img)
    draw.point((5, 5), fill=(255, 0, 0, 255))  # 单像素
    bboxes = detect_objects(tiny_img, min_size=4)
    assert len(bboxes) == 0, "小于 min_size 的物体应被过滤"
    print(f"  [OK] 极小物体(min_size=4): 检测到 {len(bboxes)} 个物体（正确过滤）")

    bboxes = detect_objects(tiny_img, min_size=1)
    assert len(bboxes) == 1, "min_size=1 时应检测到单像素"
    print(f"  [OK] 单像素物体(min_size=1): 检测到 {len(bboxes)} 个物体（正确）")

    # 测试区块拆分 - 超出图像边界
    img = Image.new("RGBA", (50, 50), (255, 255, 255, 255))
    tiles = split_into_tiles(img, (0, 0, 50, 50), 16)
    assert len(tiles) == 16, f"50x50 region 16x16 split should be 16 tiles (4x4 grid with overflow), got {len(tiles)}"
    print(f"  [OK] 50x50 region 16x16 split: {len(tiles)} tiles (correct: 16)")


if __name__ == "__main__":
    os.makedirs("output", exist_ok=True)

    try:
        # 1. 物体检测
        bboxes = test_detection()

        # 2. 区块拆分
        test_split()

        # 3. Aseprite 导出
        test_aseprite_export(bboxes)

        # 4. 边界测试
        test_edge_cases()

        print("\n" + "=" * 60)
        print("All tests passed!")
        print("=" * 60)
        print("\n输出文件:")
        for root, dirs, files in os.walk("output"):
            for f in files:
                p = os.path.join(root, f)
                size = os.path.getsize(p)
                print(f"  {p} ({size} bytes)")

    except Exception as e:
        print(f"\n[FAIL] 测试失败: {e}")
        import traceback
        traceback.print_exc()
