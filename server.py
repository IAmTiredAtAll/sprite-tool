"""
Web 版后端服务器 - 提供 REST API + 静态文件服务
用法: python server.py
然后浏览器打开 http://localhost:8080
"""

import json
import base64
import os
import sys
import io
import traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from typing import Optional

import numpy as np

class NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, (np.bool_,)):
            return bool(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from PIL import Image
from src.algorithm import (
    detect_objects,
    cut_object,
    detect_objects_black_border,
    cut_object_black_border,
    tiles_with_waste_flag,
    merge_overlapping_bboxes,
    bbox_to_square,
    normalize_object_sizes,
    cut_and_normalize_object,
    tiles_from_image,
)
from src.splitter import split_into_tiles, generate_grid
from src.aseprite_writer import write_aseprite

OUTPUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 当前会话状态
_current_image: Optional[Image.Image] = None
_current_image_path: Optional[str] = None
_current_image_name: str = "untitled"
_object_bboxes = []
# cache 格式：List[dict]
# {
#   'bbox': (x,y,w,h),         原始检测 bbox
#   'sq_bbox': (x,y,s,s),      正方形 bbox
#   'target_size': int,         归一化目标尺寸
#   'tiles': List[Image],
#   'grid': List[(x,y,w,h)],
#   'cols': int, 'rows': int,
#   'tile_size': int,
#   'waste_flags': List[bool],
#   'is_suspicious': bool,
#   'needs_force_scale': bool,
#   'scale_ratio': float,
# }
_cut_objects_cache = []
_tile_size: int = 16
_median_size: int = 0


def _parse_bg_color(raw) -> tuple:
    """将前端传入的背景色解析为 (R, G, B) 整数元组。
    支持格式：[R,G,B] 列表，或 '#rrggbb' 十六进制字符串。
    """
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        return (int(raw[0]), int(raw[1]), int(raw[2]))
    if isinstance(raw, str) and raw.startswith('#') and len(raw) == 7:
        r = int(raw[1:3], 16)
        g = int(raw[3:5], 16)
        b = int(raw[5:7], 16)
        return (r, g, b)
    return (255, 255, 255)


class SpriteHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        print(f"[SERVER] {args[0]} {args[1]} {args[2]}")

    def _send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False, cls=NumpyEncoder).encode("utf-8"))

    def _send_file(self, filepath, content_type="application/octet-stream"):
        try:
            with open(filepath, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
        except FileNotFoundError:
            self._send_json({"error": "File not found"}, 404)

    def _get_content_type(self, path):
        ext = os.path.splitext(path)[1].lower()
        return {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }.get(ext, "application/octet-stream")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._send_file(os.path.join(BASE_DIR, "static/index.html"), "text/html; charset=utf-8")
        elif path.startswith("/static/"):
            filepath = os.path.join(BASE_DIR, path[1:])
            self._send_file(filepath, self._get_content_type(filepath))
        elif path.startswith("/output/"):
            filepath = path[1:]
            real_path = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), filepath))
            if not real_path.startswith(os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "output"))):
                self._send_json({"error": "Forbidden"}, 403)
                return
            self._send_file(real_path, self._get_content_type(filepath))
        elif path == "/api/status":
            self._handle_status()
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else b"{}"

        try:
            data = json.loads(body.decode("utf-8")) if body else {}
        except json.JSONDecodeError:
            data = {}

        try:
            if path == "/api/upload":
                self._handle_upload(data)
            elif path == "/api/detect":
                self._handle_detect(data)
            elif path == "/api/detect_border":
                data["mode"] = "black"
                self._handle_detect(data)
            elif path == "/api/split":
                self._handle_split(data)
            elif path == "/api/export":
                self._handle_export()
            elif path == "/api/status":
                self._handle_status()
            elif path == "/api/clear":
                self._handle_clear()
            else:
                self._send_json({"error": "Unknown endpoint"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": str(e)}, 500)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # ---- API 处理 ----

    def _handle_upload(self, data):
        global _current_image, _current_image_path, _current_image_name
        global _object_bboxes, _cut_objects_cache

        b64_data = data.get("image", "")
        name = data.get("name", "untitled")

        if not b64_data:
            self._send_json({"error": "No image data"}, 400)
            return

        try:
            header, encoded = b64_data.split(",", 1)
            raw = base64.b64decode(encoded)
            img = Image.open(io.BytesIO(raw))
        except Exception as e:
            self._send_json({"error": f"Failed to decode image: {e}"}, 400)
            return

        _current_image = img.convert("RGBA")
        _current_image_name = os.path.splitext(name)[0]
        _object_bboxes = []
        _cut_objects_cache = []

        save_path = os.path.join(OUTPUT_DIR, f"{_current_image_name}_source.png")
        _current_image.save(save_path)

        self._send_json({
            "success": True,
            "width": _current_image.width,
            "height": _current_image.height,
            "name": _current_image_name,
            "imageUrl": f"/output/{_current_image_name}_source.png"
        })

    def _handle_detect(self, req_data={}):
        global _object_bboxes, _cut_objects_cache, _tile_size, _median_size

        if _current_image is None:
            self._send_json({"error": "No image loaded"}, 400)
            return

        ts = int(req_data.get("tileSize", _tile_size))
        if ts not in (16, 32):
            ts = 16
        _tile_size = ts

        mode = req_data.get("mode", "white")
        dark_threshold = int(req_data.get("darkThreshold", 20))
        dilate_radius = int(req_data.get("dilateRadius", 3))
        min_size = int(req_data.get("minSize", 16))
        bg_color = _parse_bg_color(req_data.get("bgColor", "#ffffff"))

        # ── 1. 物体检测 ──
        try:
            if mode == "black":
                raw_bboxes = detect_objects_black_border(
                    _current_image,
                    dark_threshold=dark_threshold,
                    min_size=min_size,
                    dilate_radius=dilate_radius,
                )
            else:
                raw_bboxes = detect_objects(_current_image, bg_color=bg_color, min_size=4)
        except RuntimeError as e:
            self._send_json({"error": str(e)}, 500)
            return

        # ── 2. 合并重叠 bbox（同一物体被拆成多个连通分量时合并）──
        merged_bboxes = merge_overlapping_bboxes(raw_bboxes, overlap_ratio=0.3)

        # ── 3. 每个 bbox → 最小外接正方形 ──
        img_w, img_h = _current_image.size
        square_bboxes = [bbox_to_square(b, (img_w, img_h)) for b in merged_bboxes]

        # ── 4. 中位数归一化：分类正常/可疑 ──
        median_size, classifications = normalize_object_sizes(square_bboxes, deviation_limit=0.3)
        _median_size = median_size

        _object_bboxes = merged_bboxes
        _cut_objects_cache = []

        objects_data = []
        obj_dir = os.path.join(OUTPUT_DIR, f"{_current_image_name}_objects")
        os.makedirs(obj_dir, exist_ok=True)

        force_scale_warnings = []

        for i, cls in enumerate(classifications):
            sq_bbox = cls['sq_bbox']
            target_size = cls['target_size']
            is_suspicious = cls['is_suspicious']
            needs_force_scale = cls['needs_force_scale']
            scale_ratio = cls['scale_ratio']

            # ── 5. 裁切并归一化 ──
            try:
                norm_img, actual_force_scale = cut_and_normalize_object(
                    _current_image, sq_bbox, target_size,
                    bg_color=bg_color
                )
                if actual_force_scale:
                    needs_force_scale = True
            except Exception:
                traceback.print_exc()
                norm_img = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))

            # ── 6. 按归一化图分块 ──
            tiles, grid, (cols, rows, side), waste_flags = tiles_from_image(norm_img, ts)

            # 保存到 cache
            cache_entry = {
                'bbox': merged_bboxes[i],
                'sq_bbox': sq_bbox,
                'target_size': target_size,
                'tiles': tiles,
                'grid': grid,
                'cols': cols,
                'rows': rows,
                'tile_size': ts,
                'waste_flags': waste_flags,
                'is_suspicious': is_suspicious,
                'needs_force_scale': needs_force_scale,
                'scale_ratio': scale_ratio,
            }
            _cut_objects_cache.append(cache_entry)

            # ── 7. 生成预览图 ──
            preview_w = cols * ts
            preview_h = rows * ts
            preview = Image.new("RGBA", (preview_w, preview_h), (0, 0, 0, 0))
            for idx, tile_img in enumerate(tiles):
                px = (idx % cols) * ts
                py = (idx // cols) * ts
                preview.paste(tile_img, (px, py))

            preview_path = os.path.join(obj_dir, f"object_{i:03d}_preview.png")
            preview.save(preview_path)

            waste_count = sum(waste_flags)

            if needs_force_scale:
                force_scale_warnings.append(i + 1)

            bx, by, bw, bh = merged_bboxes[i]
            objects_data.append({
                "index": i,
                "x": int(bx), "y": int(by),
                "w": int(bw), "h": int(bh),
                "sqSide": int(sq_bbox[2]),
                "targetSize": int(target_size),
                "cols": cols, "rows": rows,
                "tileSize": ts,
                "tileCount": len(tiles),
                "wasteCount": waste_count,
                "wasteFlags": [bool(f) for f in waste_flags],
                "isSuspicious": is_suspicious,
                "needsForceScale": needs_force_scale,
                "scaleRatio": scale_ratio,
                "previewUrl": f"/output/{_current_image_name}_objects/object_{i:03d}_preview.png"
            })

        self._send_json({
            "success": True,
            "count": len(merged_bboxes),
            "mode": mode,
            "bgColor": list(bg_color),
            "medianSize": int(median_size),
            "forceScaleWarnings": force_scale_warnings,
            "objects": objects_data
        })

    def _handle_split(self, data):
        if _current_image is None:
            self._send_json({"error": "No image loaded"}, 400)
            return

        x = data.get("x", 0)
        y = data.get("y", 0)
        w = data.get("w", 0)
        h = data.get("h", 0)
        tile_size = data.get("tileSize", 16)

        if w < tile_size or h < tile_size:
            self._send_json({"error": "Selection too small"}, 400)
            return

        bbox = (x, y, w, h)
        tiles = split_into_tiles(_current_image, bbox, tile_size)
        grid = generate_grid(bbox, tile_size)

        tile_dir = os.path.join(OUTPUT_DIR, f"{_current_image_name}_tiles")
        os.makedirs(tile_dir, exist_ok=True)

        tile_infos = []
        for i, (tile_img, (tx, ty, tw, th)) in enumerate(zip(tiles, grid)):
            png_path = os.path.join(tile_dir, f"tile_{i:03d}_{tx}_{ty}.png")
            tile_img.save(png_path)

            ase_path = os.path.join(tile_dir, f"tile_{i:03d}_{tx}_{ty}.aseprite")
            try:
                write_aseprite(ase_path, [tile_img], layer_name=f"tile_{i:03d}")
            except Exception:
                pass

            tile_infos.append({
                "index": i,
                "x": tx, "y": ty, "w": tw, "h": th,
                "png": f"/output/{_current_image_name}_tiles/tile_{i:03d}_{tx}_{ty}.png",
                "aseprite": f"/output/{_current_image_name}_tiles/tile_{i:03d}_{tx}_{ty}.aseprite"
            })

        self._send_json({
            "success": True,
            "count": len(tiles),
            "tileSize": tile_size,
            "cols": w // tile_size,
            "rows": h // tile_size,
            "tiles": tile_infos
        })

    def _handle_export(self):
        global _object_bboxes, _cut_objects_cache

        if _current_image is None:
            self._send_json({"error": "No image loaded"}, 400)
            return

        export_dir = os.path.join(OUTPUT_DIR, f"{_current_image_name}_export")
        os.makedirs(export_dir, exist_ok=True)

        # 正常物体目录 / 可疑物体目录
        normal_dir = os.path.join(export_dir, "objects")
        suspicious_dir = os.path.join(export_dir, "suspicious")
        os.makedirs(normal_dir, exist_ok=True)
        os.makedirs(suspicious_dir, exist_ok=True)

        exported = []

        for i, entry in enumerate(_cut_objects_cache):
            # 兼容旧元组格式（升级前的缓存）
            if isinstance(entry, tuple):
                if len(entry) == 7:
                    bbox, tiles, grid, cols, rows, ts, waste_flags = entry
                else:
                    bbox, tiles, grid, cols, rows, ts = entry
                    waste_flags = [False] * len(tiles)
                is_suspicious = False
                needs_force_scale = False
                target_size = ts * max(cols, rows)
            else:
                bbox = entry['bbox']
                tiles = entry['tiles']
                grid = entry['grid']
                cols = entry['cols']
                rows = entry['rows']
                ts = entry['tile_size']
                waste_flags = entry['waste_flags']
                is_suspicious = entry['is_suspicious']
                needs_force_scale = entry['needs_force_scale']
                target_size = entry['target_size']

            bx, by, bw, bh = bbox

            # 拼合方块为完整精灵图
            sprite_w = cols * ts
            sprite_h = rows * ts
            sprite_img = Image.new("RGBA", (sprite_w, sprite_h), (0, 0, 0, 0))
            for idx, tile_img in enumerate(tiles):
                px = (idx % cols) * ts
                py = (idx // cols) * ts
                sprite_img.paste(tile_img, (px, py))

            # 根据是否可疑选择输出目录
            out_dir = suspicious_dir if is_suspicious else normal_dir

            suffix = "（可疑）" if is_suspicious else ""
            ase_filename = f"object_{i:03d}_{bx}_{by}{suffix}.aseprite"
            ase_path = os.path.join(out_dir, ase_filename)

            try:
                write_aseprite(ase_path, [sprite_img],
                               layer_name=f"object_{i:03d}")
            except Exception:
                pass

            rel_path = os.path.relpath(ase_path, OUTPUT_DIR).replace("\\", "/")

            exported.append({
                "type": "object",
                "index": i,
                "x": bx, "y": by, "w": bw, "h": bh,
                "cols": cols, "rows": rows,
                "tileSize": ts,
                "tileCount": len(tiles),
                "wasteCount": sum(waste_flags),
                "isSuspicious": is_suspicious,
                "needsForceScale": needs_force_scale,
                "aseprite": f"/output/{rel_path}",
                "folder": "suspicious" if is_suspicious else "objects"
            })

        self._send_json({
            "success": True,
            "count": len(exported),
            "normalCount": sum(1 for e in exported if not e["isSuspicious"]),
            "suspiciousCount": sum(1 for e in exported if e["isSuspicious"]),
            "directory": export_dir,
            "files": exported
        })

    def _handle_status(self):
        global _current_image
        self._send_json({
            "loaded": _current_image is not None,
            "width": _current_image.width if _current_image else 0,
            "height": _current_image.height if _current_image else 0,
            "name": _current_image_name if _current_image else "",
            "objectCount": len(_object_bboxes),
            "tileSize": _tile_size,
            "medianSize": _median_size,
        })

    def _handle_clear(self):
        global _object_bboxes, _cut_objects_cache, _median_size
        _object_bboxes = []
        _cut_objects_cache = []
        _median_size = 0
        self._send_json({"success": True})


def main():
    import argparse

    parser = argparse.ArgumentParser(description="精灵图切割工具 - Web 版")
    parser.add_argument("--port", "-p", type=int, default=8080,
                        help="服务端口（默认 8080）")
    parser.add_argument("--host", type=str, default="0.0.0.0",
                        help="监听地址（默认 0.0.0.0）")
    args = parser.parse_args()

    port = args.port
    server = ThreadingHTTPServer((args.host, port), SpriteHandler)
    sep = "=" * 50
    print(sep)
    print("  精灵图切割工具 - Web 版")
    print(sep)
    print(f"  启动服务: http://localhost:{port}")
    if args.host != "0.0.0.0":
        print(f"  监听地址: {args.host}")
    print(f"  用法: python server.py --port 8899")
    print("  按 Ctrl+C 停止服务器")
    print(sep)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止")
        server.server_close()


if __name__ == "__main__":
    main()
