"""Compatibility facade for the modular Product Engine."""

from app.product_adapters import MEDIA, NATIVE
from app.product_engine import build_files, capabilities, prepare_product

__all__ = ["NATIVE", "MEDIA", "build_files", "capabilities", "prepare_product"]
