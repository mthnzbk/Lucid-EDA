from dataclasses import dataclass, field

from .library import Pin, Symbol
from .model import Component, Endpoint, Schematic

PATH_SEPARATOR = chr(31)


def module_kind(source: str) -> str:
    return f"mod_{source[:24]}"


def port_key(part: Component) -> str:
    return f"P{part.uid[:24]}"


def module_symbol(name: str, sheet: Schematic, previous: Symbol | None = None) -> Symbol:
    pins = {}
    for part in sheet.components.values():
        if part.kind == "sheet_port":
            pins[port_key(part)] = part.value.strip()[:60], part.options.direction
    if previous:
        for pin in previous.pins:
            pins.setdefault(pin.key, (("× " + pin.label.removeprefix("× "))[:60], pin.role))
    left = [(key, label, direction) for key, (label, direction) in pins.items() if direction != "output"]
    right = [(key, label, direction) for key, (label, direction) in pins.items() if direction == "output"]
    rows = max(len(left), len(right), 1)
    step = max(1, min(16, 384 // rows))
    bounds = max(20, ((rows - 1) * step) // 2 + 12)
    strokes = [(-56, -bounds, 56, -bounds), (56, -bounds, 56, bounds),
               (56, bounds, -56, bounds), (-56, bounds, -56, -bounds)]
    result = []
    for side, entries in ((-1, left), (1, right)):
        for index, (key, label, direction) in enumerate(entries):
            y = index * step - ((len(entries) - 1) * step) // 2
            x = side * 80
            result.append(Pin(key, label, x, y, role=direction))
            strokes.append((side * 56, y, x, y))
    return Symbol(name, "Alt devreler", "H", name, tuple(result), tuple(strokes))


@dataclass
class Network:
    pages: dict[str, Schematic] = field(default_factory=dict)
    origins: dict[str, str] = field(default_factory=dict)
    nets: list[set[tuple[str, Endpoint]]] = field(default_factory=list)
    linked_ports: set[tuple[str, Endpoint]] = field(default_factory=set)

    def at(self, location: str, endpoint: Endpoint) -> set[tuple[str, Endpoint]]:
        return next((net for net in self.nets if (location, endpoint) in net), set())


def readable_path(path: str) -> str:
    return path.replace(PATH_SEPARATOR, " / ")


def build_network(pages: dict[str, Schematic], modules: dict[str, str], root: str | None = None) -> Network:
    network = Network()
    bridges = []
    module_names = set(modules.values())

    def expand(path: str, name: str, visited: frozenset[str]):
        sheet = pages[name]
        network.pages[path] = sheet
        network.origins[path] = name
        for part in sheet.components.values():
            source = modules.get(part.options.source)
            if source not in pages or source in visited:
                continue
            child = f"{path}{PATH_SEPARATOR}{part.ref}"
            expand(child, source, visited | {source})
            existing = {pin.key for pin in sheet.symbol(part.kind).pins}
            for port in pages[source].components.values():
                if port.kind != "sheet_port" or port_key(port) not in existing:
                    continue
                outer = path, Endpoint(part.ref, port_key(port))
                inner = child, Endpoint(port.ref, "1")
                bridges.append((outer, inner))
                network.linked_ports.update((outer, inner))

    roots = [root] if root in pages else [name for name in pages if name not in module_names]
    for name in roots:
        expand(name, name, frozenset((name,)))

    parent = {}
    globals_by_name = {}

    def find(endpoint):
        parent.setdefault(endpoint, endpoint)
        while parent[endpoint] != endpoint:
            parent[endpoint] = parent[parent[endpoint]]
            endpoint = parent[endpoint]
        return endpoint

    def join(first, second):
        parent[find(first)] = find(second)

    for path, sheet in network.pages.items():
        for group in sheet._connected_groups():
            anchor = path, min(group)
            for endpoint in sorted(group):
                pair = path, endpoint
                join(anchor, pair)
                label = sheet.network_name(endpoint, module=network.origins[path] in module_names)
                if label:
                    join(pair, globals_by_name.setdefault(label, pair))
    for outer, inner in bridges:
        join(outer, inner)
    nets = {}
    for terminal in parent:
        nets.setdefault(find(terminal), set()).add(terminal)
    network.nets = list(nets.values())
    return network
