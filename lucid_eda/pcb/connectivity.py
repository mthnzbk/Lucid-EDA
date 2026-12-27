from collections import Counter
from dataclasses import dataclass, replace
from itertools import islice, product

from ..reports import named_net, physical_id, physical_ref
from ..schematic.model import Endpoint, SCHEMATIC_MARKERS, VIRTUAL_INSTRUMENTS
from .footprints import FOOTPRINTS, default_footprint
from .model import Board, Net, PadRef, PlacedPart, hole_span, pad_dimensions, pad_position, point_in_polygon, rotate_point, validate_board


def schematic_changes(previous, current):
    old_parts = {part.id: part for part in previous.parts}
    new_parts = {part.id: part for part in current.parts}
    parts = [f"Eklenecek · {new_parts[key].ref} ({new_parts[key].footprint.name})" for key in new_parts.keys() - old_parts.keys()]
    parts.extend(f"Kaldırılacak · {old_parts[key].ref} ({old_parts[key].footprint.name})" for key in old_parts.keys() - new_parts.keys())
    pads = []
    for key in old_parts.keys() & new_parts.keys():
        old, new = old_parts[key], new_parts[key]
        if old.ref != new.ref or old.value != new.value:
            parts.append(f"Referans / değer · {old.ref} {old.value} → {new.ref} {new.value}")
        if old.footprint != new.footprint:
            parts.append(f"Kılıf / pad geometrisi · {new.ref}: {old.footprint.name} → {new.footprint.name}")
        if old.pin_mapping and old.pin_mapping != new.pin_mapping:
            before, after = dict(old.pin_mapping), dict(new.pin_mapping)
            for pin in sorted(before.keys() | after.keys()):
                if before.get(pin) != after.get(pin):
                    pads.append(f"{new.ref} pin {pin} · Pad {before.get(pin, '—')} → Pad {after.get(pin, '—')}")

    old_pads = {pad: net.name for net in previous.nets for pad in net.pads}
    new_pads = {pad: net.name for net in current.nets for pad in net.pads}
    for pad in sorted(old_pads.keys() | new_pads.keys()):
        if old_pads.get(pad) != new_pads.get(pad):
            part = new_parts.get(pad.part) or old_parts[pad.part]
            pads.append(f"{part.ref}.{pad.number} · {old_pads.get(pad, 'Bağlantısız')} → {new_pads.get(pad, 'Bağlantısız')}")

    removed = {}
    for label, old_items, new_items in (("yol", previous.tracks, current.tracks), ("via", previous.vias, current.vias)):
        surviving = Counter(replace(item, net="") for item in new_items)
        for item in old_items:
            geometry = replace(item, net="")
            if surviving[geometry]:
                surviving[geometry] -= 1
            else:
                removed.setdefault(item.net, Counter())[label] += 1
    routes = [f"{name} · {counts['yol']} yol, {counts['via']} via kaldırılacak" for name, counts in sorted(removed.items())]
    return sorted(parts), sorted(pads), routes


@dataclass(frozen=True)
class PhysicalPart:
    key: str
    assignment_key: str
    ref: str
    value: str
    pins: dict[str, str]
    locations: tuple[tuple[str, str], ...]
    default: tuple[str, dict[str, str]] | None
    kind: str = ""


def physical_parts(network, variant=""):
    grouped = {}
    for path, sheet in network.pages.items():
        for part in sheet.components.values():
            if part.kind in SCHEMATIC_MARKERS or part.kind in VIRTUAL_INSTRUMENTS or part.options.source or variant in part.options.exclusions:
                continue
            grouped.setdefault(physical_id(path, part), []).append((path, sheet, part))

    for key, units in grouped.items():
        path, sheet, part = units[0]
        pins = {}
        defaults = {}
        for _, unit_sheet, unit in units:
            symbol = unit_sheet.symbol(unit.kind)
            pins.update({pin.key: pin.label for pin in symbol.pins})
            choice = default_footprint(unit.kind, symbol)
            if choice:
                name, mapping = choice
                defaults.setdefault(name, {}).update(mapping)
        default = next(iter(defaults.items())) if len(defaults) == 1 else None
        yield PhysicalPart(key, part.options.package or part.uid, physical_ref(path, part), part.value, pins,
                           tuple((page, unit.ref) for page, _, unit in units), default, part.kind)


def resolve_footprint(part, assignments, custom_footprints=None):
    resolved = assignments.get(part.assignment_key, part.default)
    if resolved is None:
        raise ValueError(f"{part.ref} · {part.value} için PCB kılıfı seçilmedi.")
    key, mapping = resolved
    footprint = (custom_footprints or {}).get(key, FOOTPRINTS.get(key))
    if footprint is None:
        raise ValueError(f"{part.ref} · Kılıf bulunamadı ({key}).")
    pads = {pad.number for pad in footprint.pads}
    if not part.pins.keys() <= mapping.keys() or not set(mapping.values()) <= pads or len(set(mapping.values())) != len(mapping):
        raise ValueError(f"{part.ref} · Pin/pad eşlemesi geçersiz.")
    return footprint, mapping


def part_bounds(part):
    turned = part.rotation in (90, 270)
    width, height = (part.footprint.height, part.footprint.width) if turned else (part.footprint.width, part.footprint.height)
    xs = [part.x - width / 2, part.x + width / 2]
    ys = [part.y - height / 2, part.y + height / 2]
    for pad in part.footprint.pads:
        x, y = pad_position(part, pad)
        width, height = pad_dimensions(pad)
        if (part.rotation + pad.angle) % 180:
            width, height = height, width
        xs.extend((x - width / 2, x + width / 2))
        ys.extend((y - height / 2, y + height / 2))
    for hole in part.footprint.holes:
        start, end, diameter = hole_span(hole)
        for x, y in (rotate_point(*start, part.rotation), rotate_point(*end, part.rotation)):
            xs.extend((part.x + x - diameter / 2, part.x + x + diameter / 2))
            ys.extend((part.y + y - diameter / 2, part.y + y + diameter / 2))
    return min(xs), min(ys), max(xs), max(ys)


def place_new(part, footprint, board, occupied):
    template = PlacedPart(part.key, part.ref, part.value, footprint, 0., 0., kind=part.kind)
    x0, y0, x1, y1 = part_bounds(template)
    width = board.width if board.outline else max(board.width, x1 - x0 + 8)
    height = board.height if board.outline else max(board.height, y1 - y0 + 8)
    west, north = 4 - x0, 4 - y0
    rows = range(round(north), round(height - 4 - y1) + 1, 2)
    columns = range(round(west), round(width - 4 - x1) + 1, 2)
    for y, x in islice(product(rows, columns), 30_000):
        left, top, right, bottom = x + x0, y + y0, x + x1, y + y1
        if board.outline and not all(point_in_polygon(point, board.outline)
                                     for point in ((left, top), (right, top), (right, bottom), (left, bottom))):
            continue
        if all(right + 2 < a or left - 2 > c or bottom + 2 < b or top - 2 > d for a, b, c, d in occupied):
            return replace(template, x=x, y=y), width, height
    if board.outline:
        candidate = replace(template, x=min(9999., board.width + west), y=north)
        return candidate, board.width, board.height
    candidate = replace(template, x=west, y=height + north)
    return candidate, width, height + y1 - y0 + 8


def board_from_schematic(network, previous=None, *, variant="", assignments=None, custom_footprints=None,
                         upgrade_pin_mapping=False):
    previous = previous if previous is not None else Board()
    assignments = assignments if assignments is not None else {}
    old_parts = {part.id: part for part in previous.parts}
    parts = []
    pending = []
    endpoints = {}
    missing = []
    for part in physical_parts(network, variant):
        try:
            footprint, mapping = resolve_footprint(part, assignments, custom_footprints)
        except ValueError as error:
            missing.append(str(error))
            continue
        original = old_parts.get(part.key)
        pin_mapping = tuple(sorted((pin, mapping[pin]) for pin in part.pins))
        if original is None:
            pending.append((part, footprint, pin_mapping))
        else:
            parts.append(replace(original, ref=part.ref, value=part.value, footprint=footprint, kind=part.kind,
                                 pin_mapping=pin_mapping if original.pin_mapping or upgrade_pin_mapping else ()))
        for path, ref in part.locations:
            sheet = network.pages[path]
            symbol = sheet.symbol(sheet.components[ref].kind)
            for pin in symbol.pins:
                location = Endpoint(ref, pin.key)
                if location not in sheet.no_connect:
                    endpoints[(path, location)] = PadRef(part.key, mapping[pin.key])

    board = previous
    occupied = [part_bounds(item) for item in parts]
    for part, footprint, pin_mapping in sorted(pending, key=lambda item: -item[1].width * item[1].height):
        item, width, height = place_new(part, footprint, board, occupied)
        occupied.append(part_bounds(item))
        parts.append(replace(item, pin_mapping=pin_mapping))
        board = replace(board, width=width, height=height)

    nets, used = [], set()
    pad_nodes = {}
    for number, group in enumerate(sorted(network.nets, key=min), 1):
        pads = tuple(sorted({endpoints[endpoint] for endpoint in group if endpoint in endpoints}))
        if len(pads) < 2:
            continue
        base = named_net(network, group) or f"N{number}"
        name = base
        index = 2
        while name in used:
            name = f"{base} ({index})"
            index += 1
        for pad in pads:
            if pad in pad_nodes:
                raise ValueError(f"{pad.number} numaralı fiziksel pad birden fazla nette bulunuyor.")
            pad_nodes[pad] = name
        used.add(name)
        nets.append(Net(name, pads))

    def pad_locations(part):
        return {pad.number: (pad.x, pad.y) for pad in part.footprint.pads}

    same_geometry = {part.id for part in parts if part.id in old_parts and pad_locations(old_parts[part.id]) == pad_locations(part)}
    remapped, renamed = {}, {}
    nets_by_first_pad = {pad: net for net in nets for pad in net.pads}
    for net in previous.nets:
        successor = nets_by_first_pad.get(net.pads[0]) if net.pads else None
        if successor and all(pad in successor.pads for pad in net.pads):
            renamed[net.name] = successor.name
            if all(pad.part in same_geometry for pad in net.pads):
                remapped[net.name] = successor.name
    tracks = tuple(replace(track, net=remapped[track.net]) for track in previous.tracks if track.net in remapped)
    vias = tuple(replace(via, net=remapped[via.net]) for via in previous.vias if via.net in remapped)
    pours = tuple(replace(pour, net=renamed[pour.net]) for pour in previous.pours if pour.net in renamed)
    rules = {}
    for rule in previous.net_rules:
        if name := renamed.get(rule.net):
            other = rules.get(name, rule)
            rules[name] = replace(rule, net=name, width=max(rule.width, other.width), clearance=max(rule.clearance, other.clearance))
    priorities = previous.route_priorities
    if priorities is not None:
        priorities = tuple(dict.fromkeys(renamed[name] for name in priorities if name in renamed))
    pairs, paired = [], set()
    for pair in previous.differential_pairs:
        positive, negative = renamed.get(pair.positive), renamed.get(pair.negative)
        members = {positive, negative}
        if None not in members and len(members) == 2 and not members & paired:
            pairs.append(replace(pair, positive=positive, negative=negative))
            paired.update(members)
    board = replace(board, parts=tuple(sorted(parts, key=lambda part: part.ref)), nets=tuple(nets), tracks=tracks, vias=vias,
                    pours=pours, net_rules=tuple(rules.values()), route_priorities=priorities, differential_pairs=tuple(pairs))
    validate_board(board)
    return board, tuple(missing)
