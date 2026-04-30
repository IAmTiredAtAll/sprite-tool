"""
图像画布模块 - 图像显示、物体边框绘制、区块选择与网格预览
"""

import tkinter as tk
from typing import List, Tuple, Optional, Callable

from PIL import Image, ImageTk


class SpriteCanvas(tk.Frame):
    """精灵图画布，支持图像显示、选区、网格绘制"""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.configure(bg="#333333")

        # 内部数据
        self.original_image: Optional[Image.Image] = None  # 原始 PIL Image
        self.display_image: Optional[ImageTk.PhotoImage] = None
        self.scale_factor: float = 1.0
        self.offset_x: float = 0
        self.offset_y: float = 0

        # 物体检测结果
        self.object_bboxes: List[Tuple[int, int, int, int]] = []

        # 选区状态
        self.selection_bbox: Optional[Tuple[int, int, int, int]] = None
        self._selecting: bool = False
        self._sel_start: Optional[Tuple[int, int]] = None
        self._sel_end: Optional[Tuple[int, int]] = None

        # 区块大小
        self.tile_size: int = 16

        # 回调
        self.on_selection_changed: Optional[Callable] = None

        # 缓存的 PhotoImage
        self._photo_cache: Optional[ImageTk.PhotoImage] = None

        # 创建画布
        self.canvas = tk.Canvas(self, bg="#444444",
                                 highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # 绑定鼠标事件
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)

        # 绑定窗口尺寸变化
        self.canvas.bind("<Configure>", self._on_resize)

    def set_image(self, image: Image.Image):
        """加载并显示图像"""
        self.original_image = image.convert("RGBA")
        self.object_bboxes = []
        self.selection_bbox = None
        self._fit_to_canvas()
        self._render()

    def _fit_to_canvas(self):
        """自适应缩放使图像完整显示在画布内"""
        if not self.original_image:
            return

        cw = self.canvas.winfo_width() or 800
        ch = self.canvas.winfo_height() or 600

        iw, ih = self.original_image.size
        if iw == 0 or ih == 0:
            return

        scale_w = cw / iw
        scale_h = ch / ih
        self.scale_factor = min(scale_w, scale_h, 2.0)  # 最大放大 2x

        # 居中偏移
        scaled_w = iw * self.scale_factor
        scaled_h = ih * self.scale_factor
        self.offset_x = (cw - scaled_w) / 2
        self.offset_y = (ch - scaled_h) / 2

    def _render(self):
        """渲染画布内容"""
        self.canvas.delete("all")

        if not self.original_image:
            return

        # 缩放显示图像
        display_w = int(self.original_image.width * self.scale_factor)
        display_h = int(self.original_image.height * self.scale_factor)

        if display_w < 1 or display_h < 1:
            return

        resized = self.original_image.resize((display_w, display_h), Image.NEAREST)
        self._photo_cache = ImageTk.PhotoImage(resized)

        self.canvas.create_image(
            self.offset_x, self.offset_y,
            anchor=tk.NW,
            image=self._photo_cache,
            tags="image"
        )

        # 绘制物体检测边框（红色）
        for bx, by, bw, bh in self.object_bboxes:
            self._draw_rect(bx, by, bw, bh, outline="#FF4444", width=2,
                            tags="object_bbox")

        # 绘制当前选区（蓝色虚线）
        if self.selection_bbox:
            sx, sy, sw, sh = self.selection_bbox
            self._draw_rect(sx, sy, sw, sh, outline="#44AAFF", width=2,
                            dash=(6, 3), tags="selection")

            # 绘制网格线
            self._draw_grid(sx, sy, sw, sh)

        # 绘制拖动中的选区
        if self._selecting and self._sel_start and self._sel_end:
            sx = min(self._sel_start[0], self._sel_end[0])
            sy = min(self._sel_start[1], self._sel_end[1])
            ex = max(self._sel_start[0], self._sel_end[0])
            ey = max(self._sel_start[1], self._sel_end[1])
            self._draw_rect_on_canvas(sx * self.scale_factor + self.offset_x,
                                      sy * self.scale_factor + self.offset_y,
                                      (ex - sx) * self.scale_factor,
                                      (ey - sy) * self.scale_factor,
                                      outline="#FFAA00", width=2,
                                      tags="drag_selection")

    def _draw_rect(self, img_x: int, img_y: int, img_w: int, img_h: int,
                   **kwargs):
        """在图像坐标上绘制矩形"""
        cx = img_x * self.scale_factor + self.offset_x
        cy = img_y * self.scale_factor + self.offset_y
        cw = img_w * self.scale_factor
        ch = img_h * self.scale_factor
        self._draw_rect_on_canvas(cx, cy, cw, ch, **kwargs)

    def _draw_rect_on_canvas(self, cx, cy, cw, ch, **kwargs):
        """在画布坐标上绘制矩形"""
        if "outline" not in kwargs:
            kwargs["outline"] = "red"
        self.canvas.create_rectangle(cx, cy, cx + cw, cy + ch, **kwargs)

    def _draw_grid(self, img_x: int, img_y: int, img_w: int, img_h: int):
        """在选区内绘制网格"""
        if self.tile_size <= 0:
            return

        cx = img_x * self.scale_factor + self.offset_x
        cy = img_y * self.scale_factor + self.offset_y
        cw = img_w * self.scale_factor
        ch = img_h * self.scale_factor

        # 垂直网格线
        for gx in range(img_x, img_x + img_w, self.tile_size):
            gcx = (gx - img_x) * self.scale_factor + cx
            self.canvas.create_line(gcx, cy, gcx, cy + ch,
                                     fill="#88CCFF", width=1, tags="grid")

        # 水平网格线
        for gy in range(img_y, img_y + img_h, self.tile_size):
            gcy = (gy - img_y) * self.scale_factor + cy
            self.canvas.create_line(cx, gcy, cx + cw, gcy,
                                     fill="#88CCFF", width=1, tags="grid")

        # 右下角标注 tile 数量
        cols = img_w // self.tile_size
        rows = img_h // self.tile_size
        label = f"{cols}x{rows} tiles ({self.tile_size}px)"
        self.canvas.create_text(cx + 5, cy + 5, anchor=tk.NW,
                                 text=label, fill="#88CCFF",
                                 font=("Arial", 10, "bold"), tags="grid_label")

    def _canvas_to_image(self, canvas_x: float, canvas_y: float) -> Tuple[float, float]:
        """将画布坐标转换为图像坐标"""
        img_x = (canvas_x - self.offset_x) / self.scale_factor
        img_y = (canvas_y - self.offset_y) / self.scale_factor
        return img_x, img_y

    def _snap_to_grid(self, value: int) -> int:
        """对齐到 tile_size 的整数倍"""
        if self.tile_size <= 0:
            return value
        return round(value / self.tile_size) * self.tile_size

    def _on_mouse_down(self, event):
        if not self.original_image:
            return

        img_x, img_y = self._canvas_to_image(event.x, event.y)

        # 检查是否在图像范围内
        if 0 <= img_x < self.original_image.width and 0 <= img_y < self.original_image.height:
            snapped_x = self._snap_to_grid(int(img_x))
            snapped_y = self._snap_to_grid(int(img_y))
            self._selecting = True
            self._sel_start = (snapped_x, snapped_y)
            self._sel_end = (snapped_x, snapped_y)

    def _on_mouse_drag(self, event):
        if not self._selecting or not self._sel_start:
            return

        img_x, img_y = self._canvas_to_image(event.x, event.y)
        if not self.original_image:
            return

        # 限制在图像范围内
        clamped_x = max(0, min(int(img_x), self.original_image.width))
        clamped_y = max(0, min(int(img_y), self.original_image.height))

        snapped_x = self._snap_to_grid(clamped_x)
        snapped_y = self._snap_to_grid(clamped_y)

        self._sel_end = (snapped_x, snapped_y)
        self._render()

    def _on_mouse_up(self, event):
        if not self._selecting:
            return

        self._selecting = False

        if self._sel_start and self._sel_end:
            x1 = min(self._sel_start[0], self._sel_end[0])
            y1 = min(self._sel_start[1], self._sel_end[1])
            x2 = max(self._sel_start[0], self._sel_end[0])
            y2 = max(self._sel_start[1], self._sel_end[1])

            w = x2 - x1
            h = y2 - y1

            if w >= self.tile_size and h >= self.tile_size:
                self.selection_bbox = (x1, y1, w, h)
                if self.on_selection_changed:
                    self.on_selection_changed(self.selection_bbox)
            else:
                self.selection_bbox = None
                if self.on_selection_changed:
                    self.on_selection_changed(None)

        self._sel_start = None
        self._sel_end = None
        self._render()

    def _on_resize(self, event):
        if self.original_image:
            self._fit_to_canvas()
            self._render()

    def set_tile_size(self, size: int):
        """设置网格单元尺寸"""
        self.tile_size = size
        if self.selection_bbox:
            # 重新对齐选区
            x, y, w, h = self.selection_bbox
            aligned_x = self._snap_to_grid(x)
            aligned_y = self._snap_to_grid(y)
            aligned_w = self._snap_to_grid(x + w) - aligned_x
            aligned_h = self._snap_to_grid(y + h) - aligned_y
            if aligned_w >= size and aligned_h >= size:
                self.selection_bbox = (aligned_x, aligned_y, aligned_w, aligned_h)
            self._render()

    def set_object_bboxes(self, bboxes: List[Tuple[int, int, int, int]]):
        """设置并绘制物体检测边框"""
        self.object_bboxes = bboxes
        self._render()

    def clear_selection(self):
        """清除选区"""
        self.selection_bbox = None
        self._render()

    def get_selection_bbox(self) -> Optional[Tuple[int, int, int, int]]:
        """获取当前选区边界框（图像坐标）"""
        return self.selection_bbox

    def get_displayed_image(self) -> Optional[Image.Image]:
        """获取原始图像引用"""
        return self.original_image

    def set_zoom(self, factor: float):
        """设置缩放倍数"""
        self.scale_factor = max(0.1, min(factor, 10.0))
        self._render()
