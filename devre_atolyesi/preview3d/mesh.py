from dataclasses import asdict, dataclass
from functools import cached_property
from hashlib import sha256
import base64
import binascii
import json
from math import cos, isfinite, radians, sin
from pathlib import Path
import plistlib
import struct
from struct import Struct, calcsize, unpack_from
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit


Point3 = tuple[float, float, float]
ModelFace = tuple[Point3, ...]
MAX_ASSET_BYTES = 5_000_000
MAX_PROJECT_BYTES = 18_000_000
MAX_FACES = 30_000
MAX_INSTANCES = 500
STL_FACET = Struct("<12fH")
GLB_HEADER = Struct("<4sII")
GLB_CHUNK = Struct("<II")


@dataclass(frozen=True)
class ModelAlignment:
    scale: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation_x: float = 0.0
    rotation_y: float = 0.0
    rotation_z: float = 0.0

    def __post_init__(self):
        if not all(type(value) in (int, float) and isfinite(value) and abs(value) <= 1000
                   for value in asdict(self).values()) or not 0.001 <= self.scale <= 1000:
            raise ValueError("3B model hizalama değerleri geçersiz.")


@dataclass(frozen=True)
class ModelAsset:
    name: str
    source: bytes
    faces: tuple[ModelFace, ...]

    @cached_property
    def identifier(self):
        suffix = Path(self.name).suffix.casefold().encode("ascii")
        return sha256(suffix + self.source).hexdigest()


@dataclass(frozen=True)
class ModelInstance:
    asset: ModelAsset
    alignment: ModelAlignment = ModelAlignment()

    @cached_property
    def local_faces(self):
        pose = self.alignment
        rx, ry, rz = (radians(value) for value in (pose.rotation_x, pose.rotation_y, pose.rotation_z))
        cx, cy, cz = cos(rx), cos(ry), cos(rz)
        sx, sy, sz = sin(rx), sin(ry), sin(rz)

        def transform(point):
            x, y, z = point
            y, z = cx * y - sx * z, sx * y + cx * z
            x, z = cy * x + sy * z, -sy * x + cy * z
            x, y = cz * x - sz * y, sz * x + cz * y
            return x * pose.scale, y * pose.scale, z * pose.scale

        vertices = {point: transform(point) for face in self.asset.faces for point in face}
        xs, ys, zs = zip(*vertices.values())
        x0 = (min(xs) + max(xs)) / 2 - pose.offset_x
        y0 = (min(ys) + max(ys)) / 2 - pose.offset_y
        z0 = min(zs) - pose.offset_z
        aligned = {original: (x - x0, y - y0, z - z0) for original, (x, y, z) in vertices.items()}
        return tuple(tuple(aligned[point] for point in face) for face in self.asset.faces)

    @cached_property
    def local_bounds(self):
        xs, ys, zs = zip(*(point for face in self.local_faces for point in face))
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _coordinates(values):
    try:
        point = tuple(float(value) for value in values)
    except (OverflowError, ValueError) as error:
        raise ValueError("3B modelde okunamayan bir koordinat var.") from error
    if len(point) != 3 or not all(isfinite(value) and abs(value) <= 1_000_000 for value in point):
        raise ValueError("3B model koordinatları geçersiz.")
    return point


def _read_obj(source):
    vertices, records = [], []
    pending = ""
    for original in source.decode("utf-8-sig", errors="replace").splitlines():
        line = pending + original.partition("#")[0].strip()
        if line.endswith("\\"):
            pending = line[:-1] + " "
            continue
        pending = ""
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "v":
            if len(vertices) >= MAX_FACES * 3:
                raise ValueError("OBJ modeli çok fazla köşe içeriyor.")
            vertices.append(_coordinates(fields[1:4]))
        elif fields[0] == "f":
            if not 4 <= len(fields) <= 65 or len(records) >= MAX_FACES:
                raise ValueError("OBJ modelindeki yüz sayısı veya yüz boyutu sınırı aşıldı.")
            try:
                indices = [int(field.partition("/")[0]) for field in fields[1:]]
            except ValueError as error:
                raise ValueError("OBJ yüzündeki köşe numarası geçersiz.") from error
            if 0 in indices or any(index < -len(vertices) for index in indices):
                raise ValueError("OBJ yüzü eksik bir köşeye başvuruyor.")
            records.append(tuple(index - 1 if index > 0 else len(vertices) + index for index in indices))
    if pending:
        raise ValueError("OBJ satırının devamı bulunamadı.")
    if any(index >= len(vertices) for face in records for index in face):
        raise ValueError("OBJ yüzü eksik bir köşeye başvuruyor.")
    if sum(map(len, records)) > MAX_FACES * 4:
        raise ValueError("OBJ modelinde çok fazla yüz köşesi var.")
    return tuple(tuple(vertices[index] for index in face) for face in records)


def _read_stl(source):
    if len(source) >= 84:
        count = unpack_from("<I", source, 80)[0]
        if len(source) == 84 + count * STL_FACET.size:
            if count > MAX_FACES:
                raise ValueError("STL modeli çok fazla üçgen içeriyor.")
            return tuple(tuple(_coordinates(facet[index:index + 3]) for index in (3, 6, 9))
                         for facet in STL_FACET.iter_unpack(memoryview(source)[84:]))

    faces, vertices = [], None
    try:
        lines = source.decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise ValueError("STL dosyası eksik veya biçimi tanınamadı.") from error
    meaningful = [line.strip() for line in lines if line.strip()]
    if not meaningful or meaningful[0].split()[0] != "solid" or meaningful[-1].split()[0] != "endsolid":
        raise ValueError("STL dosyası eksik veya biçimi tanınamadı.")
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        keyword = fields[0]
        if keyword == "facet":
            if vertices is not None:
                raise ValueError("STL yüzü tamamlanmamış.")
            vertices = []
        elif keyword == "vertex":
            if vertices is None or len(vertices) >= 3:
                raise ValueError("STL üçgeni geçersiz.")
            vertices.append(_coordinates(fields[1:]))
        elif keyword == "endfacet":
            if vertices is None or len(vertices) != 3 or len(faces) >= MAX_FACES:
                raise ValueError("STL üçgeni geçersiz veya yüz sınırı aşıldı.")
            faces.append(tuple(vertices))
            vertices = None
    if vertices is not None:
        raise ValueError("STL yüzü tamamlanmamış.")
    return tuple(faces)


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


def _read_step(source):
    try:
        from OCP.BRep import BRep_Tool
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS
    except ImportError as error:
        raise ValueError("STEP desteği isteğe bağlıdır. Python 3.13 veya 3.14 ortamına cadquery-ocp-novtk kurun.") from error
    temporary = None
    try:
        with NamedTemporaryFile(suffix=".step", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(source)
        reader = STEPControl_Reader()
        if reader.ReadFile(str(temporary)) != IFSelect_RetDone or reader.TransferRoots() < 1:
            raise ValueError("STEP dosyasındaki model okunamadı.")
        shape = reader.OneShape()
        mesh = BRepMesh_IncrementalMesh(shape, .2, False, .35, True)
        mesh.Perform()
        if not mesh.IsDone():
            raise ValueError("STEP modelinin ağ çizimi tamamlanamadı.")
        result = []
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            face = TopoDS.Face(explorer.Current())
            location = TopLoc_Location()
            triangulation = BRep_Tool.Triangulation_s(face, location)
            if triangulation is not None:
                transform = location.Transformation()
                for index in range(1, triangulation.NbTriangles() + 1):
                    triangle = triangulation.Triangle(index).Get()
                    points = []
                    for node in triangle:
                        point = triangulation.Node(node).Transformed(transform)
                        points.append(_coordinates((point.X(), point.Y(), point.Z())))
                    result.append(tuple(points))
                    if len(result) > MAX_FACES:
                        raise ValueError("STEP modeli çok fazla üçgen içeriyor.")
            explorer.Next()
        if not result:
            raise ValueError("STEP modelinde görüntülenecek yüz bulunamadı.")
        return tuple(result)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("STEP modelinin geometrisi okunamadı veya ağ çizilemedi.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_model(name, source, *, source_dir=None):
    if not isinstance(name, str) or not name or len(name) > 256 or not isinstance(source, bytes) or len(source) > MAX_ASSET_BYTES:
        raise ValueError("3B model dosyası geçersiz veya 5 MB sınırını aşıyor.")
    suffix = Path(name).suffix.casefold()
    if suffix not in {".obj", ".stl", ".gltf", ".glb", ".step", ".stp"}:
        raise ValueError("3B model dosyası STL, OBJ, glTF, GLB veya STEP olmalı.")
    if suffix == ".gltf":
        source = _embed_gltf_buffers(source, source_dir)
    faces = (_read_obj(source) if suffix == ".obj" else _read_stl(source) if suffix == ".stl"
             else _read_gltf(source, binary=suffix == ".glb") if suffix in {".gltf", ".glb"}
             else _read_step(source))
    if not faces:
        raise ValueError("3B modelde gösterilecek bir yüz bulunamadı.")
    return ModelAsset(Path(name).name, source, faces)


def encode_preview(models):
    if not models:
        return b""
    if len(models) > MAX_INSTANCES:
        raise ValueError("Projeye en fazla 500 3B model ataması eklenebilir.")
    assets = {}
    instances = {}
    for part, instance in models.items():
        asset = instance.asset
        key = asset.identifier
        assets[key] = {"name": asset.name, "source": asset.source}
        assets[key]["faces"] = asset.faces
        instances[part] = {"asset": key, "name": asset.name, "alignment": asdict(instance.alignment)}
    if sum(len(asset["source"]) for asset in assets.values()) > MAX_PROJECT_BYTES - 200_000:
        raise ValueError("Projeye eklenen 3B model dosyaları toplam boyut sınırını aşıyor.")
    payload = plistlib.dumps({"version": 1, "assets": assets, "instances": instances}, fmt=plistlib.FMT_BINARY)
    if len(payload) > MAX_PROJECT_BYTES:
        raise ValueError("3B model bölümü boyut sınırını aşıyor.")
    return payload


def decode_preview(payload):
    if not payload:
        return {}
    if len(payload) > MAX_PROJECT_BYTES:
        raise ValueError("3B model bölümü boyut sınırını aşıyor.")
    try:
        document = plistlib.loads(payload, fmt=plistlib.FMT_BINARY)
        if document["version"] != 1:
            raise ValueError("3B model veri sürümü desteklenmiyor.")
        raw_assets, raw_instances = document["assets"], document["instances"]
        if not isinstance(raw_assets, dict) or not isinstance(raw_instances, dict) \
                or max(len(raw_assets), len(raw_instances)) > MAX_INSTANCES:
            raise ValueError("3B model kayıt sayısı geçersiz.")
        assets, models = {}, {}
        for part, item in raw_instances.items():
            if not isinstance(part, str) or not 1 <= len(part) <= 512:
                raise ValueError("3B model parça kimliği geçersiz.")
            key = item["asset"]
            if key not in assets:
                raw = raw_assets[key]
                if "faces" in raw:
                    raw_faces = raw["faces"]
                    if not isinstance(raw_faces, (list, tuple)) or not 1 <= len(raw_faces) <= MAX_FACES:
                        raise ValueError("3B model yüz sayısı geçersiz.")
                    faces = []
                    for face in raw_faces:
                        if not isinstance(face, (list, tuple)) or not 3 <= len(face) <= 64:
                            raise ValueError("3B model yüz biçimi geçersiz.")
                        faces.append(tuple(_coordinates(point) for point in face))
                    asset = ModelAsset(raw["name"], raw["source"], tuple(faces))
                else:
                    asset = load_model(raw["name"], raw["source"])
                if asset.identifier != key:
                    raise ValueError("3B model içeriği doğrulanamadı.")
                assets[key] = asset
            asset = assets[key]
            name = item.get("name", asset.name)
            if not isinstance(name, str) or not name or len(name) > 256 or Path(name).suffix.casefold() != Path(asset.name).suffix.casefold():
                raise ValueError("3B model adı geçersiz.")
            if name != asset.name:
                asset = ModelAsset(Path(name).name, asset.source, asset.faces)
            models[part] = ModelInstance(asset, ModelAlignment(**item["alignment"]))
        return models
    except (AttributeError, KeyError, TypeError, OverflowError, plistlib.InvalidFileException) as error:
        raise ValueError("3B model bölümü okunamadı.") from error
