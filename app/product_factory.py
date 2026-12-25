"""Compatibility facade for the modular Product Engine."""

from app.product_adapters import NATIVE
from app.product_engine import build_files, capabilities, prepare_product

__all__ = ["NATIVE", "MEDIA", "build_files", "capabilities", "prepare_product"]

MEDIA = {
    "html": "text/html",
    "stl": "model/stl",
    "glb": "model/gltf-binary",
    "blend": "application/x-blender",
    "step": "model/step",
    "scad": "text/plain",
    "py": "text/plain",
    "png": "image/png",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "svg": "image/svg+xml",
    "json": "application/json",
}
