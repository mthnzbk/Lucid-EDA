import csv
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from .schematic.model import SCHEMATIC_MARKERS, Endpoint
from .schematic.network import PATH_SEPARATOR, Network, build_network, readable_path


def physical_id(path, part):
    identifier = part.options.package or part.uid
    return f"{path}{PATH_SEPARATOR}{identifier}" if PATH_SEPARATOR in path else identifier


def physical_ref(path, part):
    ref = part.options.package_ref or part.ref
    if PATH_SEPARATOR in path:
        return f"{readable_path(path.split(PATH_SEPARATOR, 1)[1])}/{ref}"
    return ref


def named_net(network: Network, net: set[tuple[str, Endpoint]]) -> str:
    global_names = sorted({
        name for path, pin in net
        if (name := network.pages[path].network_name(pin, module=path != network.origins[path]))
    })
    if global_names:
        return " / ".join(global_names)
    local = sorted({
        f"{readable_path(path)}:{name}" for path, pin in net if (name := network.pages[path].named_net(pin))
    })
    return " / ".join(local)


def netlist_rows(network: Network):
    locations = {}
    for path, sheet in network.pages.items():
        for part in sheet.components.values():
            locations.setdefault(physical_id(path, part), path)
    for index, net in enumerate(sorted(network.nets, key=min), 1):
        nodes = set()
        for path, pin in net:
            if not pin.pin:
                continue
            part = network.pages[path].components[pin.ref]
            if part.kind not in SCHEMATIC_MARKERS and not part.options.source and pin not in network.pages[path].no_connect:
                location = locations[physical_id(path, part)]
                nodes.add((readable_path(location), physical_ref(path, part), pin.pin))
        name = named_net(network, net)
        if len(nodes) > 1 or name:
            for location, ref, key in sorted(nodes):
                yield name or f"N{index}", location, ref, key


def export_netlist(path, network: Network):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8-sig", newline="", delete=False) as file:
            temporary = Path(file.name)
            writer = csv.writer(file)
            writer.writerow(("Net", "Sayfa / Örnek", "Bileşen", "Pin"))
            writer.writerows(netlist_rows(network))
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def test_point_rows(network: Network):
    nets = {terminal: group for group in network.nets for terminal in group}
    for path, sheet in network.pages.items():
        for ref, part in sheet.components.items():
            if part.kind == "test_point":
                pin = Endpoint(ref, "1")
                net = nets.get((path, pin), set())
                name = named_net(network, net)
                if not name and len(net) > 1:
                    name = ", ".join(f"{readable_path(page)} · {end.ref}.{end.pin}" for page, end in sorted(net) if end.pin and end != pin)
                yield (path, pin, name or "Bağlantı yok", part.options.expected, part.options.condition)


@dataclass(frozen=True)
class Difference:
    status: str
    page: str
    ref: str


def compare(before, after, before_modules=None, after_modules=None) -> list[Difference]:
    def parts(pages):
        return {part.uid: (page, part) for page, sheet in pages.items() for part in sheet.components.values()}

    def attached(pages):
        result = {}
        for page, sheet in pages.items():
            for wire in sheet.wires:
                for near, far in ((wire.start, wire.end), (wire.end, wire.start)):
                    if near.pin:
                        result.setdefault((page, near.ref), set()).add((near.pin, far.ref, far.pin, wire.corners))
        return result

    def connections(pages, modules):
        network = build_network(pages, modules or {})
        result = {}
        for net in network.nets:
            peers = tuple(sorted((path, pin.ref, pin.pin) for path, pin in net if pin.pin))
            if len(peers) < 2:
                continue
            for path, pin in net:
                if pin.pin:
                    key = network.origins[path], pin.ref
                    result.setdefault(key, set()).add((path, pin.pin, peers))
        return result

    old, new = parts(before), parts(after)
    old_attachments, new_attachments = attached(before), attached(after)
    old_connections, new_connections = connections(before, before_modules), connections(after, after_modules)
    by_reference = {(page, part.ref): key for key, (page, part) in old.items() if key not in new}
    matched = set()
    result = []
    for key, (page, part) in new.items():
        old_key = key if key in old else by_reference.get((page, part.ref))
        if old_key is None:
            result.append(Difference("Eklendi", page, part.ref))
            continue
        matched.add(old_key)
        previous_page, previous = old[old_key]
        changed = any(
            getattr(previous, field) != getattr(part, field)
            for field in ("ref", "kind", "value", "position", "rotation", "mirror_x", "mirror_y", "tolerance", "part_number", "options")
        )
        old_location, new_location = (previous_page, previous.ref), (page, part.ref)
        before_state = old_attachments.get(old_location, set())
        after_state = new_attachments.get(new_location, set())
        net_changed = old_connections.get(old_location, set()) != new_connections.get(new_location, set())
        symbol_changed = before[previous_page].symbol(previous.kind) != after[page].symbol(part.kind)
        if changed or previous_page != page or before_state != after_state or net_changed or symbol_changed:
            if net_changed:
                label = "Bağlantı değişti"
            elif before_state != after_state:
                label = "Kablo güzergâhı değişti"
            else:
                label = "Bileşen değişti"
            result.append(Difference(label, page, part.ref))
    result += [Difference("Silindi", page, part.ref) for key, (page, part) in old.items() if key not in matched]
    return sorted(result, key=lambda item: (item.page, item.ref, item.status))
