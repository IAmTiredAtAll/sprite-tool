"""
主应用程序 - tkinter GUI，串联完整工作流
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
from typing import Optional, Tuple

from PIL import Image

from src.algorithm import detect_objects, cut_object
from src.splitter import split_into_tiles, generate_grid
from src.aseprite_writer import write_aseprite
from src.canvas import SpriteCanvas


class SpriteToolApp:
    """精灵图切割工具主窗口"""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("精灵图切割工具 - Sprite Cutter")
        self.root.geometry("1200x800")
        self.root.minsize(800, 600)

        # 设置样式
        style = ttk.Style()
        style.theme_use("clam")

        # 状态
        self.current_image: Optional[Image.Image] = None
        self.image_path: Optional[str] = None
        self.output_dir: str = os.path.join(os.getcwd(), "output")
        self.object_bboxes = []
        self.cut_objects_cache = []  # List[(bbox, Image)]

        # 确保输出目录存在
        os.makedirs(self.output_dir, exist_ok=True)

        # 构建 UI
        self._build_ui()

        # 绑定键盘快捷键
        self.root.bind("<Control-o>", lambda e: self._open_image())
        self.root.bind("<Control-s>", lambda e: self._export_all())

    def _build_ui(self):
        """构建用户界面"""
        # ---- 顶部工具栏 ----
        toolbar = ttk.Frame(self.root, padding=5)
        toolbar.pack(side=tk.TOP, fill=tk.X)

        # 文件操作
        ttk.Button(toolbar, text="[打开图片]", command=self._open_image).pack(side=tk.LEFT, padx=2)
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5)

        # 流水算法操作
        self.btn_cut = ttk.Button(toolbar, text="[流水切割]", command=self._run_detection, state=tk.DISABLED)
        self.btn_cut.pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5)

        # 区块大小选择
        ttk.Label(toolbar, text="区块大小:").pack(side=tk.LEFT, padx=(5, 2))
        self.tile_size_var = tk.IntVar(value=16)
        tile_combo = ttk.Combobox(toolbar, textvariable=self.tile_size_var,
                                   values=[16, 32], width=5, state="readonly")
        tile_combo.pack(side=tk.LEFT, padx=2)
        tile_combo.bind("<<ComboboxSelected>>", self._on_tile_size_change)

        # 区块操作
        self.btn_split = ttk.Button(toolbar, text="[拆分区块]", command=self._split_selection,
                                    state=tk.NORMAL if self.current_image else tk.DISABLED)
        self.btn_split.pack(side=tk.LEFT, padx=2)
        self.btn_clear = ttk.Button(toolbar, text="[清除选区]", command=self._clear_selection)
        self.btn_clear.pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5)

        # 导出操作
        self.btn_export = ttk.Button(toolbar, text="[导出全部]", command=self._export_all,
                                     state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=2)

        # 右侧信息
        self.info_label = ttk.Label(toolbar, text="未加载图片")
        self.info_label.pack(side=tk.RIGHT, padx=10)

        # ---- 主区域：画布 ----
        self.canvas = SpriteCanvas(self.root)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.on_selection_changed = self._on_selection_changed

        # ---- 底部状态栏 ----
        status_bar = ttk.Frame(self.root, padding=2)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.status_label = ttk.Label(status_bar, text="就绪")
        self.status_label.pack(side=tk.LEFT, padx=5)

        self.tile_count_label = ttk.Label(status_bar, text="")
        self.tile_count_label.pack(side=tk.RIGHT, padx=10)

    def _open_image(self):
        """打开图片文件"""
        path = filedialog.askopenfilename(
            title="选择图片",
            filetypes=[
                ("图片文件", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"),
                ("所有文件", "*.*")
            ]
        )
        if not path:
            return

        try:
            image = Image.open(path)
            self.current_image = image
            self.image_path = path
            self.object_bboxes = []
            self.cut_objects_cache = []

            self.canvas.set_image(image)
            self.canvas.clear_selection()

            # 更新 UI 状态
            self.btn_cut.configure(state=tk.NORMAL)
            self.btn_split.configure(state=tk.NORMAL)
            self.btn_export.configure(state=tk.NORMAL)
            self.info_label.configure(text=f"{os.path.basename(path)} ({image.width}x{image.height})")
            self.status_label.configure(text=f"已加载: {os.path.basename(path)}")
            self.tile_count_label.configure(text="")

        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开图片:\n{e}")

    def _run_detection(self):
        """运行流水算法检测物体"""
        if not self.current_image:
            return

        self.status_label.configure(text="正在检测物体...")
        self.root.update()

        try:
            bboxes = detect_objects(self.current_image)
            self.object_bboxes = bboxes
            self.cut_objects_cache = []

            # 裁切物体并缓存
            for bbox in bboxes:
                obj_img = cut_object(self.current_image, bbox)
                self.cut_objects_cache.append((bbox, obj_img))

            # 在画布上绘制边框
            self.canvas.set_object_bboxes(bboxes)

            self.status_label.configure(text=f"检测完成: 找到 {len(bboxes)} 个物体")
            if bboxes:
                self.info_label.configure(
                    text=f"{os.path.basename(self.image_path or '')} | 物体: {len(bboxes)}个"
                )

        except Exception as e:
            messagebox.showerror("检测失败", f"流水切割出错:\n{e}")
            self.status_label.configure(text="检测失败")

    def _on_tile_size_change(self, event=None):
        """区块大小改变处理"""
        size = self.tile_size_var.get()
        self.canvas.set_tile_size(size)
        self._update_tile_count()

    def _on_selection_changed(self, bbox):
        """选区改变回调"""
        self._update_tile_count()

    def _update_tile_count(self):
        """更新区块计数显示"""
        bbox = self.canvas.get_selection_bbox()
        if bbox and self.canvas.tile_size > 0:
            _, _, w, h = bbox
            cols = w // self.canvas.tile_size
            rows = h // self.canvas.tile_size
            self.tile_count_label.configure(
                text=f"选区: {w}x{h}px → {cols}x{rows} = {cols * rows} 个区块"
            )
        else:
            self.tile_count_label.configure(text="")

    def _split_selection(self):
        """拆分选中的区块"""
        if not self.current_image:
            return

        bbox = self.canvas.get_selection_bbox()
        if not bbox:
            messagebox.showinfo("提示", "请先在图上拖动选择要拆分的区域")
            return

        tile_size = self.canvas.tile_size
        if tile_size not in (16, 32):
            tile_size = 16

        try:
            tiles = split_into_tiles(self.current_image, bbox, tile_size)
            grid = generate_grid(bbox, tile_size)

            # 显示预览信息
            self.status_label.configure(
                text=f"拆分完成: {len(tiles)} 个 {tile_size}x{tile_size} 区块"
            )

            # 自动导出到 output 目录
            if tiles:
                base_name = os.path.splitext(os.path.basename(self.image_path or "image"))[0]
                tile_dir = os.path.join(self.output_dir, f"{base_name}_tiles")
                os.makedirs(tile_dir, exist_ok=True)

                for i, (tile_img, (tx, ty, tw, th)) in enumerate(zip(tiles, grid)):
                    tile_path = os.path.join(
                        tile_dir, f"{base_name}_tile_{i:03d}_{tx}_{ty}.png"
                    )
                    tile_img.save(tile_path)

                    # 也导出为 .aseprite 文件
                    ase_path = os.path.join(
                        tile_dir, f"{base_name}_tile_{i:03d}_{tx}_{ty}.aseprite"
                    )
                    try:
                        write_aseprite(ase_path, [tile_img],
                                       layer_name=f"tile_{i:03d}")
                    except Exception as e:
                        print(f"导出 aseprite 失败: {tile_path} - {e}")

                self.status_label.configure(
                    text=f"已导出 {len(tiles)} 个区块到 {tile_dir}"
                )

        except Exception as e:
            messagebox.showerror("拆分失败", f"区块拆分出错:\n{e}")

    def _clear_selection(self):
        """清除当前选区"""
        self.canvas.clear_selection()
        self.tile_count_label.configure(text="")

    def _export_all(self):
        """导出全部：物体 + 区块"""
        if not self.current_image:
            return

        base_name = os.path.splitext(os.path.basename(self.image_path or "image"))[0]
        export_dir = os.path.join(self.output_dir, f"{base_name}_export")
        os.makedirs(export_dir, exist_ok=True)

        exported_count = 0

        # 1. 导出切割的物体
        if self.cut_objects_cache:
            obj_dir = os.path.join(export_dir, "objects")
            os.makedirs(obj_dir, exist_ok=True)

            for i, (bbox, obj_img) in enumerate(self.cut_objects_cache):
                x, y, w, h = bbox
                # PNG
                png_path = os.path.join(obj_dir, f"object_{i:03d}_{x}_{y}.png")
                obj_img.save(png_path)

                # aseprite
                ase_path = os.path.join(obj_dir, f"object_{i:03d}_{x}_{y}.aseprite")
                try:
                    write_aseprite(ase_path, [obj_img],
                                   layer_name=f"object_{i:03d}")
                except Exception as e:
                    print(f"导出 aseprite 失败: {ase_path} - {e}")

                exported_count += 1

        # 2. 导出当前选区的区块
        bbox = self.canvas.get_selection_bbox()
        if bbox:
            tile_size = self.canvas.tile_size
            tiles = split_into_tiles(self.current_image, bbox, tile_size)
            grid = generate_grid(bbox, tile_size)

            tile_dir = os.path.join(export_dir, "tiles")
            os.makedirs(tile_dir, exist_ok=True)

            for i, (tile_img, (tx, ty, tw, th)) in enumerate(zip(tiles, grid)):
                png_path = os.path.join(tile_dir, f"tile_{i:03d}_{tx}_{ty}.png")
                tile_img.save(png_path)

                ase_path = os.path.join(tile_dir, f"tile_{i:03d}_{tx}_{ty}.aseprite")
                try:
                    write_aseprite(ase_path, [tile_img],
                                   layer_name=f"tile_{i:03d}")
                except Exception as e:
                    print(f"导出 aseprite 失败: {ase_path} - {e}")

                exported_count += 1

        if exported_count > 0:
            self.status_label.configure(
                text=f"导出完成: {exported_count} 个文件到 {export_dir}"
            )
            messagebox.showinfo("导出成功",
                                f"已导出 {exported_count} 个文件\n到: {export_dir}")
        else:
            self.status_label.configure(text="无内容可导出")
            messagebox.showinfo("提示", "没有可导出的内容，请先切割物体或选择区块")

    def run(self):
        """启动主循环"""
        self.root.mainloop()


def main():
    app = SpriteToolApp()
    app.run()


if __name__ == "__main__":
    main()
