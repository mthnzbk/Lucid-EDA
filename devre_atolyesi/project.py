import plistlib
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from .reports import physical_id
from .schematic import document
from .schematic.electrical_profiles import has_internal_pullup, logic_voltage, supply_voltage
from .schematic.geometry_checks import overlaps, unjoined_branches
from .schematic.model import Endpoint, Schematic
from .schematic.network import Network, build_network, readable_path
from .schematic.packages import HC00_UNIT_KINDS

EXTENSION = ".devre"
APPLICATION_ID = 0x44455652  # DEVR
FORMAT_VERSION = 4
PRIMARY_SHEET = "Ana şema"

PROJECT_SCHEMA = """
CREATE TABLE sheets (name TEXT PRIMARY KEY, payload BLOB NOT NULL);
CREATE TABLE sections (name TEXT PRIMARY KEY, payload BLOB NOT NULL CHECK (typeof(payload) = 'blob'));
CREATE TABLE erc_decisions (issue_key TEXT PRIMARY KEY, reason TEXT NOT NULL);
CREATE TABLE workspace (payload BLOB NOT NULL);
"""


@dataclass
class Project:
    schematic: Schematic = field(default_factory=Schematic)
    sections: dict[str, bytes] = field(default_factory=lambda: {"pcb": b"", "preview3d": b""})
    sheets: dict[str, Schematic] = field(default_factory=dict)
    erc_decisions: dict[str, str] = field(default_factory=dict)
    page_order: list[str] = field(default_factory=list)
    bookmarks: set[str] = field(default_factory=set)
    module_pages: dict[str, str] = field(default_factory=dict)
    layouts: dict[str, tuple[str, str]] = field(default_factory=dict)
    variants: list[str] = field(default_factory=list)
    active_variant: str = ""
    revision: str = ""
    footprints: dict[str, tuple[str, dict[str, str]]] = field(default_factory=dict)

    def pages(self) -> dict[str, Schematic]:
        pages = {PRIMARY_SHEET: self.schematic, **self.sheets}
        return {name: pages[name] for name in dict.fromkeys([*self.page_order, *pages]) if name in pages}


def workspace_data(project: Project) -> bytes:
    return plistlib.dumps({
        "page_order": project.page_order, "bookmarks": sorted(project.bookmarks),
        "module_pages": project.module_pages, "layouts": project.layouts, "variants": project.variants,
        "active_variant": project.active_variant, "revision": project.revision,
        "footprints": project.footprints,
    }, fmt=plistlib.FMT_BINARY)


def read_workspace(project: Project, payload: bytes):
    data = plistlib.loads(payload, fmt=plistlib.FMT_BINARY)
    if not isinstance(data, dict):
        raise ValueError("Geçersiz proje ayarları.")
    pages = project.pages()
    for name in ("page_order", "bookmarks", "variants"):
        values = data.get(name, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or len(value) > 80 for value in values):
            raise ValueError("Geçersiz sayfa veya varyant listesi.")
        entries = list(dict.fromkeys(values))
        if name == "bookmarks":
            project.bookmarks = set(entries) & pages.keys()
        elif name == "page_order":
            project.page_order = [entry for entry in entries if entry in pages]
        else:
            project.variants = entries
    modules, layouts = data.get("module_pages", {}), data.get("layouts", {})
    if not isinstance(modules, dict) or any(
        not isinstance(key, str) or not document.COMPONENT_UID.fullmatch(key)
        or not isinstance(name, str) or name not in pages or name == PRIMARY_SHEET
        for key, name in modules.items()
    ) or len(set(modules.values())) != len(modules):
        raise ValueError("Geçersiz alt devre sayfası.")
    if not isinstance(layouts, dict) or any(
        name not in pages or not isinstance(spec, list) or len(spec) != 2
        or spec[0] not in ("A4", "A3", "A2", "Letter") or spec[1] not in ("portrait", "landscape")
        for name, spec in layouts.items()
    ):
        raise ValueError("Geçersiz pafta ayarı.")
    project.module_pages = modules
    project.layouts = {name: tuple(spec) for name, spec in layouts.items()}
    active, revision = data.get("active_variant", ""), data.get("revision", "")
    if not isinstance(active, str) or not isinstance(revision, str) or len(revision) > 80:
        raise ValueError("Geçersiz varyant veya revizyon.")
    project.active_variant = active if active in project.variants else ""
    project.revision = revision
    assignments = data.get("footprints", {})
    if not isinstance(assignments, dict) or any(
        not document.COMPONENT_UID.fullmatch(key) or not isinstance(spec, list) or len(spec) != 2
        or not isinstance(spec[0], str) or not spec[0] or len(spec[0]) > 120 or not isinstance(spec[1], dict)
        or any(not isinstance(pin, str) or not isinstance(pad, str) or not 1 <= len(pin) <= 40 or not 1 <= len(pad) <= 40
               for pin, pad in spec[1].items())
        or len(set(spec[1].values())) != len(spec[1])
        for key, spec in assignments.items()
    ):
        raise ValueError("Geçersiz PCB kılıf eşlemesi.")
    project.footprints = {key: (spec[0], spec[1]) for key, spec in assignments.items()}


def normalize_references(pages: dict[str, Schematic], occupied=()) -> int:
    reserved = {ref for sheet in pages.values() for ref in sheet.components} | set(occupied)
    seen = {ref.casefold() for ref in occupied}
    count = 0
    for sheet in pages.values():
        for ref, part in list(sheet.components.items()):
            new = ref
            if ref.casefold() in seen:
                new = sheet.next_ref(sheet.symbol(part.kind).prefix, reserved)
                sheet.rename_component(ref, new)
                reserved.add(new)
                count += 1
            seen.add(new.casefold())
    return count


def connected_nets(pages: dict[str, Schematic]) -> list[set[tuple[str, Endpoint]]]:
    return build_network(pages, {}).nets


ERC_RULES = {
    "open_wire": "Açıkta kablo uçları",
    "unwired_pin": "Bağlanmamış pinler",
    "merged_supplies": "Birleşen beslemeler",
    "multiple_outputs": "Aynı netteki çıkışlar",
    "missing_supply": "Kaynağı tanımsız beslemeler",
    "missing_port": "Eksik alt devre portları",
    "overlapping_pins": "Üst üste gelen pinler",
    "unjoined_branch": "Bağlantısız T kesişimleri",
    "output_on_supply": "Beslemeye bağlanan çıkışlar",
    "logic_voltage": "Mantık seviyeleri uyuşmayan bağlantılar",
    "missing_pullup": "Pull-up bağlantısı belirsiz açık drenaj ve kolektör hatları",
    "package_power": "Eksik ortak paket beslemesi",
}
CANVAS_RULES = {"overlapping_pins", "unjoined_branch", "output_on_supply", "logic_voltage", "missing_pullup"}


@dataclass(frozen=True)
class ElectricalIssue:
    rule: str
    label: str
    page: str
    endpoint: Endpoint
    key: str


def erc_issues(pages: dict[str, Schematic], network: Network | None = None):
    expanded = network is not None
    network = network if expanded else build_network(pages, {})
    pages = network.pages
    net_of = {location: i for i, net in enumerate(network.nets) for location in net}
    voltage_by_net = {}
    positive_rails = set()
    for index, group in enumerate(network.nets):
        rails = {}
        for page, endpoint in group:
            if endpoint.pin:
                sheet = pages[page]
                level = supply_voltage(sheet.components[endpoint.ref], sheet.pin(endpoint))
                if level is not None:
                    rails[(page, endpoint)] = level
                elif (sheet.components[endpoint.ref].kind == "vcc"
                      and sheet.components[endpoint.ref].value.strip().upper() in {"VCC", "VDD"}):
                    positive_rails.add(index)
        if rails:
            voltage_by_net[index] = rails
            if any(level > 0 for level in rails.values()):
                positive_rails.add(index)

    def identity(page: str, pin: Endpoint):
        sheet = pages[page]
        if pin.pin:
            return ("pin", sheet.components[pin.ref].uid, pin.pin)
        return ("junction", page, pin.ref, sheet.position_of(pin))

    def issue(rule, label, locations, evidence=()):
        page, endpoint = locations[0]
        signature = rule, sorted(identity(name, pin) for name, pin in locations), evidence
        return ElectricalIssue(rule, label, page, endpoint, sha256(repr(signature).encode("utf-8")).hexdigest())

    packages = {}
    for page, sheet in pages.items():
        for part in sheet.components.values():
            if part.kind in HC00_UNIT_KINDS and part.options.package:
                packages.setdefault(physical_id(page, part), []).append((page, part))
    for units in packages.values():
        if not any(part.options.unit == "E" for _, part in units):
            page, part = units[0]
            key = pages[page].symbol(part.kind).pins[0].key
            yield issue("package_power", f"Ortak VCC/GND birimi eksik · {part.options.package_ref}", [(page, Endpoint(part.ref, key))])

    wired = {
        (page, endpoint)
        for page, sheet in pages.items()
        for wire in sheet.wires
        for endpoint in wire.endpoints
    }
    for page, sheet in pages.items():
        junction_neighbors: dict[Endpoint, list[tuple]] = {}
        for wire in sheet.wires:
            for end, other in ((wire.start, wire.end), (wire.end, wire.start)):
                if not end.pin:
                    junction_neighbors.setdefault(end, []).append(identity(page, other))
        for label, endpoint in sheet.issues():
            rule = "unwired_pin" if endpoint.pin else "open_wire"
            yield issue(rule, f"{readable_path(page)} · {label}", [(page, endpoint)], sorted(junction_neighbors.get(endpoint, [])))
        def net_index(endpoint):
            return net_of[(page, endpoint)]

        for point, pins in overlaps(sheet, net_index):
            names = " / ".join(f"{pin.ref}.{pin.pin}" for pin in pins)
            yield issue("overlapping_pins", f"Üst üste gelen pinler · {names}", [(page, pin) for pin in pins], point)
        for endpoint, other_wire, point in unjoined_branches(sheet, net_index):
            yield issue("unjoined_branch", f"Bağlantısız T kesişimi · {readable_path(page)} · {point[0]}, {point[1]}",
                        [(page, endpoint)], (point, sorted(identity(page, pin) for pin in other_wire.endpoints)))
        if expanded:
            for part in sheet.components.values():
                if not part.options.source:
                    continue
                for pin in sheet.symbol(part.kind).pins:
                    endpoint = Endpoint(part.ref, pin.key)
                    if (page, endpoint) in wired and (page, endpoint) not in network.linked_ports:
                        yield issue("missing_port", f"Eksik alt devre portu · {part.ref} · {pin.label}", [(page, endpoint)])

    for index, net in enumerate(network.nets):
        if wired.isdisjoint(net):
            continue
        pins = [
            (page, endpoint, pages[page].pin(endpoint)) for page, endpoint in sorted(net)
            if endpoint.pin and not pages[page].components[endpoint.ref].options.source
        ]
        supplies = {
            (page, endpoint): pages[page].named_net(endpoint)
            for page, endpoint, pin in pins
            if pages[page].components[endpoint.ref].kind in {"ground", "vcc"}
        }
        labels = sorted(set(supplies.values()))
        if len(labels) > 1:
            yield issue("merged_supplies", f"Birleşen beslemeler · {' / '.join(labels)}", sorted(supplies), labels)

        outputs = {
            (page, endpoint.ref, pin.electrical or pin.key): (page, endpoint)
            for page, endpoint, pin in pins if pin.role == "output"
        }
        if len(outputs) > 1:
            names = " / ".join(f"{sheet_name} · {pin.ref}.{pin.pin}" for sheet_name, pin in outputs.values())
            yield issue("multiple_outputs", f"Aynı nette birden çok çıkış · {names}", list(outputs.values()))

        rails = sorted(set(supplies) | {(page, endpoint) for page, endpoint, pin in pins if pin.role == "power_out"})
        if rails:
            for page, endpoint in outputs.values():
                yield issue("output_on_supply", f"Beslemeye bağlanan çıkış · {endpoint.ref}.{endpoint.pin}", [(page, endpoint), *rails])

        inputs = [
            (page, endpoint) for page, endpoint, pin in pins
            if pin.role == "power_in" and (page, endpoint) in wired
        ]
        if inputs and not any(pin.role == "power_out" for _, _, pin in pins):
            page, endpoint = inputs[0]
            names = sorted({name for page, pin, _ in pins if (name := pages[page].named_net(pin))})
            yield issue("missing_supply", f"Besleme kaynağı tanımsız · {endpoint.ref}.{endpoint.pin}", inputs, names)

        logic = []
        open_drain = []
        receivers = []
        pulled_up = False
        for page, endpoint, pin in pins:
            part = pages[page].components[endpoint.ref]
            if (level := logic_voltage(part, pin)) is not None:
                logic.append(((page, endpoint), pin.role, level))
            if pin.role == "open_drain":
                open_drain.append((page, endpoint))
            elif pin.role in {"input", "bidirectional"}:
                receivers.append((page, endpoint))
            if has_internal_pullup(part, pin):
                pulled_up = True
            elif part.kind == "resistor" and endpoint.pin in {"1", "2"}:
                opposite = Endpoint(endpoint.ref, "2" if endpoint.pin == "1" else "1")
                rail = net_of.get((page, opposite))
                pulled_up |= rail != index and rail in positive_rails

        declared_rails = voltage_by_net.get(index, {})
        known_drivers = declared_rails | {location: level for location, role, level in logic if role == "output"}
        possible_drivers = {location: level for location, role, level in logic if role == "bidirectional"}
        for location, role, level in logic:
            if level != 3.3 or role == "output":
                continue
            high = {loc: volt for loc, volt in (known_drivers | possible_drivers).items() if volt > 3.6}
            if high:
                _, endpoint = location
                maximum = max(high.values())
                detail = "Yüksek gerilim" if any(loc in known_drivers for loc in high) else "Seviye uyumsuzluğu olasılığı"
                yield issue("logic_voltage", f"{detail} · {maximum:g} V / 3,3 V · {endpoint.ref}.{endpoint.pin}",
                            [location, *sorted(high)], (level, maximum, detail))
        if open_drain and receivers and not pulled_up:
            _, endpoint = open_drain[0]
            yield issue("missing_pullup", f"Pull-up bağlantısı bulunamadı · {endpoint.ref}.{endpoint.pin}", open_drain + receivers)


def electrical_issues(pages: dict[str, Schematic]):
    for issue in erc_issues(pages):
        yield issue.label, issue.page, issue.endpoint


def native_path(path: Path) -> Path:
    if path.suffix.lower() == EXTENSION:
        return path
    if path.suffix.lower() == ".json":
        return native_path(path.with_suffix(""))
    return path.with_name(path.name + EXTENSION)


def save(path: Path, project: Project) -> None:
    if path.suffix.lower() != EXTENSION:
        raise ValueError(f"Proje dosyası {EXTENSION} uzantılı olmalı.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
        with closing(sqlite3.connect(temporary)) as db, db:
            db.executescript(PROJECT_SCHEMA)
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute(f"PRAGMA user_version = {FORMAT_VERSION}")
            db.executemany("INSERT INTO sheets VALUES (?, ?)", (
                (name, plistlib.dumps(document.encode(sheet), fmt=plistlib.FMT_BINARY))
                for name, sheet in project.pages().items()
            ))
            db.executemany("INSERT INTO sections VALUES (?, ?)", project.sections.items())
            db.executemany("INSERT INTO erc_decisions VALUES (?, ?)", project.erc_decisions.items())
            db.execute("INSERT INTO workspace VALUES (?)", (workspace_data(project),))
        temporary.replace(path)
    except sqlite3.Error as error:
        raise OSError("Proje dosyası yazılamadı.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load(path: Path) -> Project:
    if path.suffix.lower() == ".json":
        return Project(document.load(path))

    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN")
            if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
                raise ValueError("Bu dosya bir Devre Atölyesi projesi değil.")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (1, 2, 3, FORMAT_VERSION):
                raise ValueError("Bu proje dosyasının sürümü desteklenmiyor.")
            if version == 1:
                project = Project(read_schematic(db))
            else:
                pages = {}
                for name, payload in db.execute("SELECT name, payload FROM sheets ORDER BY rowid"):
                    if not isinstance(name, str) or not name.strip() or len(name) > 80 or "\x1f" in name or not isinstance(payload, bytes):
                        raise ValueError("Geçersiz proje sayfası.")
                    pages[name] = document.decode(plistlib.loads(payload, fmt=plistlib.FMT_BINARY))
                if PRIMARY_SHEET not in pages:
                    raise ValueError("Ana şema projede bulunamadı.")
                project = Project(pages.pop(PRIMARY_SHEET), sheets=pages)
            for name, payload in db.execute("SELECT name, payload FROM sections"):
                if not isinstance(name, str) or not isinstance(payload, bytes):
                    raise ValueError("Geçersiz proje bölümü.")
                project.sections[name] = payload
            if version >= 3:
                for key, reason in db.execute("SELECT issue_key, reason FROM erc_decisions"):
                    if not isinstance(key, str) or len(key) != 64 or not isinstance(reason, str) or not 1 <= len(reason) <= 500:
                        raise ValueError("Geçersiz şema kontrolü kararı.")
                    project.erc_decisions[key] = reason
            if version >= 4:
                row = db.execute("SELECT payload FROM workspace").fetchone()
                if row is None or not isinstance(row[0], bytes):
                    raise ValueError("Proje ayarları bulunamadı.")
                read_workspace(project, row[0])
            return project
    except (sqlite3.Error, plistlib.InvalidFileException) as error:
        raise ValueError("Proje dosyası okunamadı.") from error


def read_schematic(db: sqlite3.Connection) -> Schematic:
    components = [
        {"ref": ref, "kind": kind, "value": value, "position": [x, y], "rotation": rotation}
        for ref, kind, value, x, y, rotation in db.execute(
            "SELECT ref, kind, value, x, y, rotation FROM components ORDER BY rowid"
        )
    ]
    junctions = {
        ref: [x, y] for ref, x, y in db.execute("SELECT ref, x, y FROM junctions ORDER BY rowid")
    }
    corners = {}
    for index, x, y in db.execute("SELECT wire_id, x, y FROM corners ORDER BY wire_id, ordinal"):
        corners.setdefault(index, []).append([x, y])
    wires = [
        {"start": [start_ref, start_pin], "end": [end_ref, end_pin], "corners": corners.pop(index, [])}
        for index, start_ref, start_pin, end_ref, end_pin in db.execute(
            "SELECT id, start_ref, start_pin, end_ref, end_pin FROM wires ORDER BY id"
        )
    ]
    if corners:
        raise ValueError("Projede bir kabloya ait olmayan köşe bulundu.")
    return document.decode({
        "version": 2,
        "components": components,
        "junctions": junctions,
        "wires": wires,
    })
