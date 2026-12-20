import base64
import binascii
import json
from math import cos, isfinite, radians, sin
from pathlib import Path
import struct
from struct import Struct, calcsize, unpack_from
from urllib.parse import unquote, urlsplit

MAX_ASSET_BYTES = 5_000_000
MAX_FACES = 30_000
GLB_HEADER = Struct('<4sII')
GLB_CHUNK = Struct('<II')


def _coordinates(values):
    try:
        point = tuple(float(value) for value in values)
    except (OverflowError, ValueError) as error:
        raise ValueError('3B modelde okunamayan bir koordinat var.') from error
    if len(point) != 3 or not all(isfinite(value) and abs(value) <= 1_000_000 for value in point):
        raise ValueError('3B model koordinatları geçersiz.')
    return point

def _gltf_document(source, binary=False):
    binary_chunk = b""
    if binary:
        if len(source) < GLB_HEADER.size:
            raise ValueError("GLB başlığı eksik.")
        magic, version, declared = GLB_HEADER.unpack_from(source)
        if magic != b"glTF" or version != 2 or declared != len(source):
            raise ValueError("GLB başlığı geçersiz veya sürümü desteklenmiyor.")
        offset = GLB_HEADER.size
        json_chunk = None
        while offset < len(source):
            if offset + GLB_CHUNK.size > len(source):
                raise ValueError("GLB parça başlığı eksik.")
            length, kind = GLB_CHUNK.unpack_from(source, offset)
            offset += GLB_CHUNK.size
            end = offset + length
            if end > len(source):
                raise ValueError("GLB parça verisi eksik.")
            if kind == 0x4E4F534A and json_chunk is None:
                json_chunk = source[offset:end]
            elif kind == 0x004E4942 and not binary_chunk:
                binary_chunk = source[offset:end]
            offset = end
        if json_chunk is None:
            raise ValueError("GLB içinde JSON bölümü yok.")
        raw_json = json_chunk.rstrip(b" \t\r\n\0")
    else:
        raw_json = source
    try:
        document = json.loads(raw_json.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("glTF JSON dosyası okunamadı.") from error
    if (not isinstance(document, dict) or not isinstance(document.get("asset"), dict)
            or document["asset"].get("version") != "2.0"):
        raise ValueError("Yalnızca glTF 2.0 destekleniyor.")
    buffers = []
    for index, item in enumerate(document.get("buffers", ())):
        uri = item.get("uri")
        if uri is None:
            data = binary_chunk if index == 0 else b""
        elif uri.startswith("data:") and ";base64," in uri:
            try:
                data = base64.b64decode(uri.partition(",")[2], validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError("glTF gömülü tamponu geçersiz.") from error
        else:
            raise ValueError("glTF dış dosya referansları desteklenmiyor; modeli GLB veya gömülü glTF olarak açın.")
        expected = item.get("byteLength")
        if type(expected) is not int or expected < 0 or len(data) < expected:
            raise ValueError("glTF tampon boyutu geçersiz.")
        buffers.append(data)
    return document, buffers


def _embed_gltf_buffers(source, directory):
    try:
        document = json.loads(source.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("glTF JSON dosyası okunamadı.") from error
    if not isinstance(document, dict) or not isinstance(document.get("asset"), dict) \
            or document["asset"].get("version") != "2.0":
        raise ValueError("Yalnızca glTF 2.0 destekleniyor.")
    base = Path(directory).resolve() if directory is not None else None
    consumed = len(source)
    for buffer in document.get("buffers", ()):
        if not isinstance(buffer, dict):
            raise ValueError("glTF tampon bilgisi geçersiz.")
        uri = buffer.get("uri")
        if uri is None:
            continue
        if not isinstance(uri, str):
            raise ValueError("glTF tampon yolu geçersiz.")
        if uri.startswith("data:"):
            continue
        parsed = urlsplit(uri)
        relative = Path(unquote(parsed.path))
        if (base is None or parsed.scheme or parsed.netloc or parsed.query or parsed.fragment
                or relative.is_absolute() or "\\" in parsed.path):
            raise ValueError("glTF dış tamponu güvenli bir göreli dosya yolu olmalı.")
        resolved = (base / relative).resolve()
        if not resolved.is_relative_to(base):
            raise ValueError("glTF tamponu model klasörünün dışına çıkamaz.")
        try:
            payload = resolved.read_bytes()
        except (OSError, ValueError) as error:
            raise ValueError(f"glTF tamponu okunamadı · {relative.name}") from error
        consumed += len(payload)
        if consumed > MAX_ASSET_BYTES:
            raise ValueError("glTF ve dış tamponlarının toplam boyutu 5 MB sınırını aşıyor.")
        byte_length = buffer.get("byteLength")
        if type(byte_length) is not int or byte_length < 0:
            raise ValueError("glTF tampon boyutu geçersiz.")
        if len(payload) < byte_length:
            raise ValueError(f"glTF tamponu beklenenden kısa · {relative.name}")
        buffer["uri"] = "data:application/octet-stream;base64," + base64.b64encode(payload).decode("ascii")
    encoded = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_ASSET_BYTES:
        raise ValueError("Tamponları gömülmüş glTF 5 MB sınırını aşıyor.")
    return encoded


def _read_gltf_data(source, *, binary=False):
    document, buffers = _gltf_document(source, binary)
    views = document.get("bufferViews", ())
    accessors = document.get("accessors", ())
    meshes = document.get("meshes", ())
    faces = []

    def accessor_data(index, expected_type, component_type):
        if type(index) is not int or not 0 <= index < len(accessors):
            raise ValueError("glTF köşe verisi geçersiz.")
        accessor = accessors[index]
        if accessor.get("type") != expected_type or accessor.get("componentType") != component_type:
            raise ValueError("glTF köşe biçimi desteklenmiyor.")
        view_index = accessor.get("bufferView")
        if type(view_index) is not int or not 0 <= view_index < len(views):
            raise ValueError("glTF köşe tamponu eksik.")
        view = views[view_index]
        buffer_index = view.get("buffer", 0)
        if type(buffer_index) is not int or not 0 <= buffer_index < len(buffers):
            raise ValueError("glTF tampon numarası geçersiz.")
        count = accessor.get("count")
        if type(count) is not int or count < 1:
            raise ValueError("glTF köşe sayısı geçersiz.")
        scalar = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}[component_type]
        width = 3 if expected_type == "VEC3" else 1
        stride = view.get("byteStride", width * calcsize(scalar))
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        if (type(stride) is not int or stride < width * calcsize(scalar) or type(start) is not int or start < 0
                or start + (count - 1) * stride + width * calcsize(scalar) > len(buffers[buffer_index])):
            raise ValueError("glTF köşe tamponu sınır dışında.")
        fmt = Struct("<" + scalar * width)
        return [fmt.unpack_from(buffers[buffer_index], start + row * stride) for row in range(count)]

    identity = (1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1.)

    def multiply(first, second):
        return tuple(sum(first[row * 4 + k] * second[k * 4 + column] for k in range(4))
                     for row in range(4) for column in range(4))

    def node_matrix(node):
        if "matrix" in node:
            values = node["matrix"]
            if not isinstance(values, list) or len(values) != 16:
                raise ValueError("glTF dönüşüm matrisi geçersiz.")
            values = tuple(float(value) for value in values)
            if not all(isfinite(value) and abs(value) <= 1_000_000 for value in values):
                raise ValueError("glTF dönüşüm matrisi geçersiz.")
            return tuple(values[column * 4 + row] for row in range(4) for column in range(4))
        translation = node.get("translation", (0., 0., 0.))
        scale = node.get("scale", (1., 1., 1.))
        rotation = node.get("rotation", (0., 0., 0., 1.))
        if len(translation) != 3 or len(scale) != 3 or len(rotation) != 4:
            raise ValueError("glTF konum, ölçek veya dönüş bilgisi geçersiz.")
        tx, ty, tz = _coordinates(translation)
        sx, sy, sz = _coordinates(scale)
        qx, qy, qz, qw = tuple(float(value) for value in rotation)
        if not all(isfinite(value) and abs(value) <= 1_000_000 for value in (qx, qy, qz, qw)):
            raise ValueError("glTF dönüş bilgisi geçersiz.")
        norm = (qx*qx + qy*qy + qz*qz + qw*qw) ** .5
        if norm <= 1e-12:
            raise ValueError("glTF quaternion dönüşü sıfır olamaz.")
        qx, qy, qz, qw = qx/norm, qy/norm, qz/norm, qw/norm
        return (
            (1-2*(qy*qy+qz*qz))*sx, 2*(qx*qy-qz*qw)*sy, 2*(qx*qz+qy*qw)*sz, tx,
            2*(qx*qy+qz*qw)*sx, (1-2*(qx*qx+qz*qz))*sy, 2*(qy*qz-qx*qw)*sz, ty,
            2*(qx*qz-qy*qw)*sx, 2*(qy*qz+qx*qw)*sy, (1-2*(qx*qx+qy*qy))*sz, tz,
            0., 0., 0., 1.,
        )

    instances = []
    nodes = document.get("nodes", ())
    scenes = document.get("scenes", ())
    if nodes and scenes:
        scene_index = document.get("scene", 0)
        if type(scene_index) is not int or not 0 <= scene_index < len(scenes):
            raise ValueError("glTF etkin sahnesi geçersiz.")

        def visit(index, parent, ancestors):
            if type(index) is not int or not 0 <= index < len(nodes) or index in ancestors:
                raise ValueError("glTF düğüm ağacı geçersiz veya döngülü.")
            node = nodes[index]
            world = multiply(parent, node_matrix(node))
            if "mesh" in node:
                mesh_index = node["mesh"]
                if type(mesh_index) is not int or not 0 <= mesh_index < len(meshes):
                    raise ValueError("glTF ağ düğümü geçersiz.")
                instances.append((mesh_index, world))
            for child in node.get("children", ()):
                visit(child, world, ancestors | {index})

        for root in scenes[scene_index].get("nodes", ()):
            visit(root, identity, frozenset())
    else:
        instances = [(index, identity) for index in range(len(meshes))]

    for mesh_index, matrix in instances:
        mesh = meshes[mesh_index]
        for primitive in mesh.get("primitives", ()):
            if primitive.get("mode", 4) not in (4, 5, 6):
                continue
            attributes = primitive.get("attributes", {})
            if "POSITION" not in attributes:
                raise ValueError("glTF yüzünde POSITION verisi yok.")
            vertices = []
            for point in accessor_data(attributes["POSITION"], "VEC3", 5126):
                x, y, z = _coordinates(point)
                # glTF is Y-up; the preview's model space is Z-up like STL and OBJ.
                transformed = (matrix[0]*x + matrix[1]*y + matrix[2]*z + matrix[3],
                               matrix[4]*x + matrix[5]*y + matrix[6]*z + matrix[7],
                               matrix[8]*x + matrix[9]*y + matrix[10]*z + matrix[11])
                x, y, z = _coordinates(transformed)
                vertices.append((x, -z, y))
            raw_indices = None
            if "indices" in primitive:
                accessor_index = primitive["indices"]
                if type(accessor_index) is not int or not 0 <= accessor_index < len(accessors):
                    raise ValueError("glTF üçgen indisleri geçersiz.")
                component = accessors[accessor_index].get("componentType")
                if component not in (5121, 5123, 5125):
                    raise ValueError("glTF indis biçimi desteklenmiyor.")
                raw_indices = accessor_data(accessor_index, "SCALAR", component)
                indices = [item[0] for item in raw_indices]
            else:
                indices = list(range(len(vertices)))
            mode = primitive.get("mode", 4)
            if mode == 4:
                if len(indices) % 3:
                    raise ValueError("glTF üçgen indis sayısı geçersiz.")
                triangles = (indices[i:i + 3] for i in range(0, len(indices), 3))
            elif mode == 5:
                triangles = ((indices[i + 1], indices[i], indices[i + 2]) if i % 2 else
                             (indices[i], indices[i + 1], indices[i + 2]) for i in range(len(indices) - 2))
            else:
                triangles = ((indices[0], indices[i], indices[i + 1]) for i in range(1, len(indices) - 1))
            for triangle in triangles:
                if any(type(index) is not int or not 0 <= index < len(vertices) for index in triangle):
                    raise ValueError("glTF üçgeni mevcut olmayan bir köşeye başvuruyor.")
                faces.append(tuple(vertices[index] for index in triangle))
                if len(faces) > MAX_FACES:
                    raise ValueError("glTF modeli çok fazla üçgen içeriyor.")
    return tuple(faces)


def _read_gltf(source, *, binary=False):
    try:
        return _read_gltf_data(source, binary=binary)
    except ValueError:
        raise
    except (KeyError, TypeError, IndexError, OverflowError, struct.error) as error:
        raise ValueError("glTF model yapısı geçersiz veya desteklenmiyor.") from error


