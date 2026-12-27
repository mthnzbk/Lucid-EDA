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



from .gltf import _embed_gltf_buffers, _read_gltf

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
