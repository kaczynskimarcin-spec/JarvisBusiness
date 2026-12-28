"""Bounded, self-contained GLB parsing; no external resource resolver or execution."""

import io
import json
import struct

from app.product_sandbox import MESH_LIMIT


def glb_as_stl(content):
    import trimesh

    if not 28 <= len(content) <= 8_000_000:
        raise ValueError("Invalid GLB size")
    magic, version, length = struct.unpack_from("<4sII", content)
    if magic != b"glTF" or version != 2 or length != len(content):
        raise ValueError("Invalid GLB header")
    offset, chunks = 12, []
    while offset < length:
        size, kind = struct.unpack_from("<I4s", content, offset)
        offset += 8
        if size % 4 or offset + size > length:
            raise ValueError("Invalid GLB chunk")
        chunks.append((kind, content[offset : offset + size]))
        offset += size
    if [kind for kind, _ in chunks] != [b"JSON", b"BIN\x00"]:
        raise ValueError("GLB must contain embedded geometry")
    document = json.loads(chunks[0][1])

    def embedded(value):
        if isinstance(value, dict):
            return "uri" not in value and all(embedded(item) for item in value.values())
        return not isinstance(value, list) or all(embedded(item) for item in value)

    if (
        document.get("asset", {}).get("version") != "2.0"
        or not embedded(document)
        or len(document.get("meshes", [])) != 1
        or len(document.get("buffers", [])) != 1
        or len(document.get("nodes", [])) > 8
        or len(document.get("bufferViews", [])) > 64
        or len(document.get("accessors", [])) > 64
        or document.get("animations")
        or document.get("skins")
        or any(a.get("count", 0) > 3 * MESH_LIMIT for a in document.get("accessors", []))
    ):
        raise ValueError("Unsupported or external GLB resources")
    binary_size = len(chunks[1][1])
    declared_size = document["buffers"][0].get("byteLength", 0)
    if not 0 < declared_size <= binary_size or binary_size - declared_size > 3:
        raise ValueError("Invalid embedded GLB buffer")
    for view in document.get("bufferViews", []):
        offset, size = view.get("byteOffset", 0), view.get("byteLength", 0)
        if view.get("buffer", 0) != 0 or offset < 0 or size <= 0 or offset + size > declared_size:
            raise ValueError("Invalid GLB buffer view")
    primitives = document["meshes"][0].get("primitives", [])
    if not 0 < len(primitives) <= 16 or any(p.get("mode", 4) != 4 for p in primitives):
        raise ValueError("GLB must contain bounded triangle primitives")
    scene = trimesh.load(io.BytesIO(content), file_type="glb", force="scene", resolver={})
    mesh = scene.to_mesh()
    if not 0 < len(mesh.faces) <= MESH_LIMIT:
        raise ValueError("Invalid GLB geometry complexity")
    # glTF is Y-up in meters; our product QA contract is Z-up in millimeters.
    mesh.apply_transform(
        [
            [1000, 0, 0, 0],
            [0, 0, -1000, 0],
            [0, 1000, 0, 0],
            [0, 0, 0, 1],
        ]
    )
    return mesh.export(file_type="stl")
