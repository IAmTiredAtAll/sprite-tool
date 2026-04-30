"""
流水算法 - 连通分量检测与物体裁切

核心流程：
1. 两遍扫描 (Two-pass) 连通分量标记
2. 背景色（默认白色 (255,255,255)，可自定义）视为背景/边界
3. 提取每个连通分量的边界框并裁切
4. 中位数归一化：统一各物体正方形尺寸
"""

from typing import List, Tuple, Optional
from PIL import Image
import numpy as np

# 8-邻域偏移
NEIGHBORS_8 = [(-1, -1), (-1, 0), (-1, 1),
               (0, -1),           (0, 1),
               (1, -1),  (1, 0),  (1, 1)]

# 4-邻域偏移
NEIGHBORS_4 = [(-1, 0), (0, -1), (0, 1), (1, 0)]

# 亮度低于此值的像素视为"黑色边缘像素"，不参与均值计算，优先保留为纯黑
BLACK_LUMINANCE_THRESHOLD = 8.0

# Alpha 阈值：低于此值视为透明背景像素，不参与检测/均值
ALPHA_THRESHOLD = 16


def _is_bg(pixel: Tuple[int, ...], bg_color: Tuple[int, int, int] = (255, 255, 255),
           tolerance: int = 10) -> bool:
    """判断像素是否为背景色"""
    if len(pixel) < 3:
        return True
    return (abs(int(pixel[0]) - bg_color[0]) <= tolerance and
            abs(int(pixel[1]) - bg_color[1]) <= tolerance and
            abs(int(pixel[2]) - bg_color[2]) <= tolerance)


def _pixel_luminance(r: float, g: float, b: float) -> float:
    """计算像素亮度 (0-255)"""
    return 0.299 * r + 0.587 * g + 0.114 * b


def detect_objects(image: Image.Image, bg_color: Tuple[int, int, int] = (255, 255, 255),
                   min_size: int = 4, use_8_way: bool = True) -> List[Tuple[int, int, int, int]]:
    """
    使用两遍扫描连通分量标记算法检测图像中的物体。

    Args:
        image: PIL Image 对象
        bg_color: 背景色 RGB 值，默认为纯白
        min_size: 最小物体面积（像素数），小于此值的噪点将被过滤
        use_8_way: 是否使用 8-邻域（否则用 4-邻域）

    Returns:
        List[(x, y, w, h)] 每个物体的边界框列表（相对于原图坐标）
    """
    img = image.convert("RGBA")
    arr = np.array(img, dtype=np.uint8)

    height, width = arr.shape[:2]

    labels = np.zeros((height, width), dtype=np.int32)
    next_label = 1
    equivalences = {}

    def get_neighbors(r, c):
        neighbors = []
        offsets = NEIGHBORS_8 if use_8_way else NEIGHBORS_4
        for dr, dc in offsets:
            if dr < 0 or (dr == 0 and dc < 0):
                nr, nc = r + dr, c + dc
                if 0 <= nr < height and 0 <= nc < width:
                    if labels[nr, nc] > 0:
                        neighbors.append(labels[nr, nc])
        return neighbors

    def find_root(label):
        while equivalences.get(label, label) != label:
            equivalences[label] = equivalences[equivalences[label]]
            label = equivalences[label]
        return label

    # ---- 第一遍扫描 ----
    for r in range(height):
        for c in range(width):
            pixel = arr[r, c]
            # 透明像素视为背景
            if pixel[3] <= ALPHA_THRESHOLD:
                continue
            if _is_bg(tuple(pixel[:3]), bg_color):
                continue

            neighbor_labels = get_neighbors(r, c)

            if not neighbor_labels:
                labels[r, c] = next_label
                equivalences[next_label] = next_label
                next_label += 1
            else:
                min_label = min(neighbor_labels)
                labels[r, c] = min_label
                for lbl in neighbor_labels:
                    root_a = find_root(lbl)
                    root_b = find_root(min_label)
                    if root_a != root_b:
                        equivalences[root_a] = root_b

    # ---- 第二遍扫描：合并等价标签 ----
    for r in range(height):
        for c in range(width):
            if labels[r, c] > 0:
                labels[r, c] = find_root(labels[r, c])

    # ---- 收集每个连通分量 ----
    object_pixels = {}
    for r in range(height):
        for c in range(width):
            label = labels[r, c]
            if label > 0:
                if label not in object_pixels:
                    object_pixels[label] = []
                object_pixels[label].append((r, c))

    # ---- 计算边界框并过滤小物体 ----
    bboxes = []
    for label, pixels in object_pixels.items():
        if len(pixels) < min_size:
            continue

        rows = [p[0] for p in pixels]
        cols = [p[1] for p in pixels]
        min_r, max_r = min(rows), max(rows)
        min_c, max_c = min(cols), max(cols)

        margin = 1
        min_r = max(0, min_r - margin)
        min_c = max(0, min_c - margin)
        max_r = min(height - 1, max_r + margin)
        max_c = min(width - 1, max_c + margin)

        bboxes.append((min_c, min_r, max_c - min_c + 1, max_r - min_r + 1))

    bboxes.sort(key=lambda b: (b[1], b[0]))
    return bboxes


def merge_overlapping_bboxes(bboxes: List[Tuple[int, int, int, int]],
                              overlap_ratio: float = 0.3
                              ) -> List[Tuple[int, int, int, int]]:
    """
    合并重叠的 bbox（重叠面积 / 较小bbox面积 > overlap_ratio，视为同一物体）。
    使用 union-find 算法。
    """
    if len(bboxes) <= 1:
        return list(bboxes)

    n = len(bboxes)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    def intersection_area(b1, b2):
        x1, y1, w1, h1 = b1
        x2, y2, w2, h2 = b2
        ix = max(0, min(x1 + w1, x2 + w2) - max(x1, x2))
        iy = max(0, min(y1 + h1, y2 + h2) - max(y1, y2))
        return ix * iy

    for i in range(n):
        for j in range(i + 1, n):
            inter = intersection_area(bboxes[i], bboxes[j])
            if inter > 0:
                area_i = bboxes[i][2] * bboxes[i][3]
                area_j = bboxes[j][2] * bboxes[j][3]
                min_area = min(area_i, area_j)
                if min_area > 0 and inter / min_area >= overlap_ratio:
                    union(i, j)

    groups: dict = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    merged = []
    for root, indices in groups.items():
        if len(indices) == 1:
            merged.append(bboxes[indices[0]])
        else:
            xs = [bboxes[i][0] for i in indices]
            ys = [bboxes[i][1] for i in indices]
            x2s = [bboxes[i][0] + bboxes[i][2] for i in indices]
            y2s = [bboxes[i][1] + bboxes[i][3] for i in indices]
            min_x, min_y = min(xs), min(ys)
            max_x, max_y = max(x2s), max(y2s)
            merged.append((min_x, min_y, max_x - min_x, max_y - min_y))

    merged.sort(key=lambda b: (b[1], b[0]))
    return merged


def cut_object(image: Image.Image, bbox: Tuple[int, int, int, int],
               bg_color: Tuple[int, int, int] = (255, 255, 255),
               tolerance: int = 10) -> Image.Image:
    """
    根据边界框从图像中裁切物体，背景色设为透明。

    Args:
        image: 源图 (PIL Image)
        bbox: (x, y, w, h) 边界框
        bg_color: 背景色 RGB，接近此颜色的像素变为透明
        tolerance: 颜色容差
    """
    x, y, w, h = bbox
    img = image.convert("RGBA")
    cropped = img.crop((x, y, x + w, y + h))

    arr = np.array(cropped, dtype=np.uint8)
    r_diff = np.abs(arr[:, :, 0].astype(np.int16) - bg_color[0])
    g_diff = np.abs(arr[:, :, 1].astype(np.int16) - bg_color[1])
    b_diff = np.abs(arr[:, :, 2].astype(np.int16) - bg_color[2])
    bg_mask = (r_diff <= tolerance) & (g_diff <= tolerance) & (b_diff <= tolerance)
    arr[bg_mask, 3] = 0

    return Image.fromarray(arr, mode="RGBA")


def bbox_to_square(bbox: Tuple[int, int, int, int],
                   max_bound: Tuple[int, int] = (99999, 99999)) -> Tuple[int, int, int, int]:
    """
    将 bbox 扩展为最小外接正方形，以 bbox 中心为基准，取 max(w, h) 作为边长。

    Returns:
        (x, y, side, side) 正方形边界框
    """
    x, y, w, h = bbox
    side = max(w, h)
    cx = x + w // 2
    cy = y + h // 2

    new_x = max(0, cx - side // 2)
    new_y = max(0, cy - side // 2)

    max_w, max_h = max_bound
    if new_x + side > max_w:
        new_x = max(0, max_w - side)
    if new_y + side > max_h:
        new_y = max(0, max_h - side)

    return (new_x, new_y, side, side)


def normalize_object_sizes(square_bboxes: List[Tuple[int, int, int, int]],
                            deviation_limit: float = 0.3
                            ) -> Tuple[int, List[dict]]:
    """
    根据中位数对所有正方形 bbox 的尺寸进行归一化分类。

    Args:
        square_bboxes: 已经是正方形的 bbox 列表 (x, y, side, side)
        deviation_limit: 偏差阈值，默认 0.3 (±30%)

    Returns:
        (median_size, classifications)
        classifications: List[dict] 每项包含：
            - sq_bbox: 原始正方形 bbox
            - original_side: 原始边长
            - target_size: 目标尺寸（正常物体=中位数，可疑物体=原始边长）
            - is_suspicious: 是否为可疑物体
            - needs_force_scale: 是否需要强制缩放（缩小适配时）
            - scale_ratio: 相对于中位数的比例
    """
    if not square_bboxes:
        return 0, []

    sides = [b[2] for b in square_bboxes]
    median_size = int(np.median(sides))
    if median_size == 0:
        median_size = 1

    results = []
    for sq_bbox in square_bboxes:
        side = sq_bbox[2]
        ratio = side / median_size
        lo = 1.0 - deviation_limit
        hi = 1.0 + deviation_limit
        is_suspicious = ratio < lo or ratio > hi

        if is_suspicious:
            target_size = side
        else:
            target_size = median_size

        # 强制缩放：物体比目标尺寸大，需要缩小
        needs_force_scale = (not is_suspicious) and (side > target_size)

        results.append({
            'sq_bbox': sq_bbox,
            'original_side': side,
            'target_size': target_size,
            'is_suspicious': is_suspicious,
            'needs_force_scale': needs_force_scale,
            'scale_ratio': round(ratio, 3),
        })

    return median_size, results


def cut_and_normalize_object(
    image: Image.Image,
    sq_bbox: Tuple[int, int, int, int],
    target_size: int,
    bg_color: Tuple[int, int, int] = (255, 255, 255),
    bg_tolerance: int = 10,
) -> Tuple[Image.Image, bool]:
    """
    从原图裁切正方形区域，去除背景，缩放/填充至 target_size × target_size。
    物体以其 bounding box 中心对齐到输出画布中心。

    Returns:
        (normalized_img, needs_force_scale)
        needs_force_scale: 物体内容超过 target_size，执行了缩小操作
    """
    sq_x, sq_y, sq_side, _ = sq_bbox

    # 裁切并去背景
    obj_img = cut_object(image, sq_bbox, bg_color, bg_tolerance)
    arr = np.array(obj_img, dtype=np.uint8)

    # 定位物体内容的实际 bounding box（非透明像素范围）
    content_mask = arr[:, :, 3] > ALPHA_THRESHOLD
    needs_force_scale = False

    if content_mask.any():
        rows_idx, cols_idx = np.where(content_mask)
        content_top = int(rows_idx.min())
        content_left = int(cols_idx.min())
        content_bottom = int(rows_idx.max())
        content_right = int(cols_idx.max())
        content_h = content_bottom - content_top + 1
        content_w = content_right - content_left + 1
        needs_force_scale = (content_h > target_size) or (content_w > target_size)
    else:
        content_h = content_w = 0

    result = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))

    if sq_side <= target_size:
        # 小于等于目标尺寸：居中粘贴（四周透明填充）
        paste_x = (target_size - sq_side) // 2
        paste_y = (target_size - sq_side) // 2
        result.paste(obj_img, (paste_x, paste_y), obj_img)
    else:
        # 大于目标尺寸：缩小适配，保持比例
        scale = target_size / sq_side
        new_side = max(1, int(sq_side * scale))
        try:
            resized = obj_img.resize((new_side, new_side), Image.Resampling.NEAREST)
        except AttributeError:
            resized = obj_img.resize((new_side, new_side), Image.NEAREST)  # type: ignore
        paste_x = (target_size - new_side) // 2
        paste_y = (target_size - new_side) // 2
        result.paste(resized, (paste_x, paste_y), resized)

    return result, needs_force_scale


def tiles_from_image(
    norm_img: Image.Image,
    tile_size: int = 16,
) -> Tuple[List[Image.Image], List[Tuple[int, int, int, int]], Tuple[int, int, int], List[bool]]:
    """
    对已裁切/归一化的图像按 tile_size 分块，计算每块平均颜色。
    与 tiles_with_waste_flag 类似，但直接操作整图（bbox 从 (0,0) 开始）。

    Returns:
        (tiles, grid, (cols, rows, tile_size), waste_flags)
    """
    w, h = norm_img.size
    img_arr = np.array(norm_img.convert("RGBA"), dtype=np.uint8)

    cols = max(1, (w + tile_size - 1) // tile_size)
    rows = max(1, (h + tile_size - 1) // tile_size)

    tiles = []
    grid = []
    waste_flags = []

    for row in range(rows):
        for col in range(cols):
            tx = col * tile_size
            ty = row * tile_size
            tw = min(tile_size, w - tx)
            th = min(tile_size, h - ty)
            if tw <= 0 or th <= 0:
                continue

            tile_arr = img_arr[ty:ty + th, tx:tx + tw]
            is_waste = _is_uniform_tile_np(tile_arr)
            avg_color = _average_tile_color_np(tile_arr, tile_size)

            tile_img = Image.new("RGBA", (tile_size, tile_size), avg_color)
            tiles.append(tile_img)
            grid.append((tx, ty, tw, th))
            waste_flags.append(is_waste)

    return tiles, grid, (cols, rows, tile_size), waste_flags


def average_tile_color(image: Image.Image,
                        tile_x: int, tile_y: int,
                        tile_size: int) -> Tuple[int, int, int, int]:
    """
    计算图块内所有像素的平均 RGBA 颜色。
    - 忽略 alpha <= ALPHA_THRESHOLD 的像素（透明/半透明背景）
    - 亮度 < BLACK_LUMINANCE_THRESHOLD 的像素（黑色边缘）不参与均值计算
    - 若全部有效像素均为黑色边缘，输出纯黑 (0,0,0,255)
    """
    img = image.convert("RGBA")
    arr = np.array(img, dtype=np.uint32)

    h, w = arr.shape[:2]
    tx = max(0, min(tile_x, w - tile_size))
    ty = max(0, min(tile_y, h - tile_size))
    tw = min(tile_size, w - tx)
    th = min(tile_size, h - ty)

    tile = arr[ty:ty + th, tx:tx + tw]
    if tile.size == 0:
        return (0, 0, 0, 0)

    return _average_tile_color_np(tile.astype(np.uint8), tile_size)


def detect_objects_bbox_on_image(image: Image.Image,
                                  bg_color: Tuple[int, int, int] = (255, 255, 255),
                                  min_size: int = 4) -> List[Tuple[int, int, int, int]]:
    """detect_objects 的便捷包装。"""
    return detect_objects(image, bg_color, min_size)


# ============================================================
# 黑色包边边界检测算法（scipy 加速）
# ============================================================

try:
    from scipy.ndimage import label as nd_label, binary_dilation
    _SCIPY_AVAILABLE = True
except ImportError:
    _SCIPY_AVAILABLE = False


def _luminance(pixel_rgb: Tuple[int, int, int]) -> float:
    """计算像素亮度 (0-255)"""
    return 0.299 * pixel_rgb[0] + 0.587 * pixel_rgb[1] + 0.114 * pixel_rgb[2]


def _is_dark(pixel: Tuple[int, ...], threshold: float = 20.0) -> bool:
    """判断像素是否属于黑色边界"""
    if len(pixel) < 3:
        return True
    return _luminance(pixel[:3]) < threshold


def _build_luminance_map(image: Image.Image) -> np.ndarray:
    """构建全图亮度矩阵"""
    arr = np.array(image.convert("RGB"), dtype=np.float32)
    return 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]


def _flood_fill_exterior(luminance: np.ndarray, dark_threshold: float = 20.0
                         ) -> np.ndarray:
    """
    标记外部区域：连接到图片边界的非暗色连通分量。
    需要 scipy.ndimage。
    """
    if not _SCIPY_AVAILABLE:
        raise RuntimeError("scipy 未安装，黑色包边模式不可用。请运行: pip install scipy")

    h, w = luminance.shape
    not_dark = luminance >= dark_threshold

    structure = np.ones((3, 3), dtype=bool)
    labeled, num_features = nd_label(not_dark, structure=structure)

    border_labels = set()
    for c in range(w):
        if labeled[0, c] > 0:
            border_labels.add(int(labeled[0, c]))
        if labeled[h - 1, c] > 0:
            border_labels.add(int(labeled[h - 1, c]))
    for r in range(1, h - 1):
        if labeled[r, 0] > 0:
            border_labels.add(int(labeled[r, 0]))
        if labeled[r, w - 1] > 0:
            border_labels.add(int(labeled[r, w - 1]))

    exterior = np.zeros((h, w), dtype=bool)
    for lbl in border_labels:
        exterior |= (labeled == lbl)

    return exterior


def detect_objects_black_border(
    image: Image.Image,
    dark_threshold: float = 20.0,
    min_size: int = 16,
    dilate_radius: int = 3,
    margin: int = 2,
) -> List[Tuple[int, int, int, int]]:
    """
    基于黑色包边边界的物体检测（scipy 加速版）。
    需要 scipy 已安装。
    """
    if not _SCIPY_AVAILABLE:
        raise RuntimeError("scipy 未安装，黑色包边模式不可用。请运行: pip install scipy")

    img = image.convert("RGBA")
    height, width = img.size[1], img.size[0]

    luminance = _build_luminance_map(img)
    exterior = _flood_fill_exterior(luminance, dark_threshold)
    interior = ~exterior

    if dilate_radius > 0:
        structure = np.ones((dilate_radius * 2 + 1,) * 2, dtype=bool)
        interior = binary_dilation(interior, structure=structure)

    structure = np.ones((3, 3), dtype=bool)
    labeled, num_features = nd_label(interior, structure=structure)

    bboxes = []
    for label_id in range(1, num_features + 1):
        mask = labeled == label_id
        pixel_count = int(np.sum(mask))
        if pixel_count < min_size:
            continue

        rows, cols = np.where(mask)
        min_r, max_r = int(rows.min()), int(rows.max())
        min_c, max_c = int(cols.min()), int(cols.max())

        if min_r <= 0 or min_c <= 0 or max_r >= height - 1 or max_c >= width - 1:
            continue

        min_r = max(0, min_r - margin)
        min_c = max(0, min_c - margin)
        max_r = min(height - 1, max_r + margin)
        max_c = min(width - 1, max_c + margin)

        bboxes.append((min_c, min_r, max_c - min_c + 1, max_r - min_r + 1))

    bboxes.sort(key=lambda b: (b[1], b[0]))
    return bboxes


def cut_object_black_border(
    image: Image.Image,
    bbox: Tuple[int, int, int, int],
    dark_threshold: float = 20.0,
) -> Image.Image:
    """
    基于黑色包边裁切物体：外部（洪水填充经过的区域）→ 透明，内部 → 保留。
    """
    x, y, w, h = bbox
    img = image.convert("RGBA")
    cropped = img.crop((x, y, x + w, y + h))

    full_luminance = _build_luminance_map(img)
    full_exterior = _flood_fill_exterior(full_luminance, dark_threshold)
    crop_exterior = full_exterior[y:y + h, x:x + w]

    arr = np.array(cropped, dtype=np.uint8)
    arr[crop_exterior, 3] = 0

    return Image.fromarray(arr, mode="RGBA")


def is_uniform_tile(tile_img: Image.Image) -> bool:
    """检测区块内所有非透明像素是否完全一致（废弃纯色块检测）。"""
    arr = np.array(tile_img.convert("RGBA"), dtype=np.uint8)
    mask = arr[:, :, 3] > ALPHA_THRESHOLD
    if not mask.any():
        return True
    valid = arr[mask]
    first = valid[0]
    return bool(np.all(valid == first))


def tiles_with_waste_flag(
    image: Image.Image,
    bbox: Tuple[int, int, int, int],
    tile_size: int = 16,
) -> Tuple[List[Image.Image], List[Tuple[int, int, int, int]],
           Tuple[int, int, int], List[bool]]:
    """
    拆分物体为纯色方块网格并标记废弃块（直接从原图坐标裁取）。
    用于旧流程兼容，新流程请使用 tiles_from_image。
    """
    x, y, w, h = bbox
    img_arr = np.array(image.convert("RGBA"), dtype=np.uint8)
    img_h, img_w = img_arr.shape[:2]

    cols = (w + tile_size - 1) // tile_size
    rows = (h + tile_size - 1) // tile_size

    tiles = []
    grid = []
    waste_flags = []

    for row in range(rows):
        for col in range(cols):
            tx = x + col * tile_size
            ty = y + row * tile_size
            tw = min(tile_size, x + w - tx)
            th = min(tile_size, y + h - ty)

            tile_arr = img_arr[ty:ty + th, tx:tx + tw]
            is_waste = _is_uniform_tile_np(tile_arr)
            avg_color = _average_tile_color_np(tile_arr, tile_size)

            tile_img = Image.new("RGBA", (tile_size, tile_size), avg_color)
            tiles.append(tile_img)
            grid.append((tx, ty, tw, th))
            waste_flags.append(is_waste)

    return tiles, grid, (cols, rows, tile_size), waste_flags


def _is_uniform_tile_np(tile_arr: np.ndarray) -> bool:
    """numpy tile 区块的纯色检测。"""
    mask = tile_arr[:, :, 3] > ALPHA_THRESHOLD
    if not mask.any():
        return True
    valid = tile_arr[mask]
    first = valid[0]
    return bool(np.all(valid == first))


def _average_tile_color_np(tile_arr: np.ndarray, tile_size: int,
                            default_color: Tuple[int, ...] = (0, 0, 0, 0)
                            ) -> Tuple[int, int, int, int]:
    """
    计算 tile 区块的代表颜色。

    规则：
    - alpha <= ALPHA_THRESHOLD 的像素（透明）跳过
    - 亮度 < BLACK_LUMINANCE_THRESHOLD 的像素（黑色边缘）不参与均值：
        * 若区块内所有有效像素均为黑色边缘 → 输出纯黑 (0,0,0,255)
        * 否则 → 仅对非黑色有效像素求均值
    - 全透明区块 → default_color
    """
    if tile_arr.size == 0:
        return default_color

    # 有效像素：alpha > ALPHA_THRESHOLD
    mask = tile_arr[:, :, 3] > ALPHA_THRESHOLD
    if not mask.any():
        return default_color

    valid = tile_arr[mask].astype(np.float32)

    # 计算亮度，找出黑色边缘像素
    lum = 0.299 * valid[:, 0] + 0.587 * valid[:, 1] + 0.114 * valid[:, 2]
    black_mask = lum < BLACK_LUMINANCE_THRESHOLD

    if black_mask.all():
        # 全部为黑色边缘像素 → 纯黑输出
        return (0, 0, 0, 255)

    # 仅对非黑色像素求均值
    non_black = valid[~black_mask]
    avg = non_black.mean(axis=0)
    return (int(avg[0]), int(avg[1]), int(avg[2]), 255)
