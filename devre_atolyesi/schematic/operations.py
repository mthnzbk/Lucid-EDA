from collections import Counter
from collections.abc import Collection
from dataclasses import replace
from uuid import uuid4

from .library import Symbol
from .model import Endpoint, Point, Schematic, Wire


def fragment(source: Schematic, refs: set[str], junctions: set[str], notes: set[str]) -> Schematic:
    parts = {ref: replace(source.components[ref]) for ref in sorted(refs)}
    wire_refs = refs | source.junctions.keys()
    wires = [wire for wire in source.wires if {wire.start.ref, wire.end.ref} <= wire_refs]
    # Retain paths between copied parts. Strip branches that used to end at an omitted part.
    while True:
        degree = Counter(endpoint.ref for wire in wires for endpoint in wire.endpoints)
        loose = {ref for ref in source.junctions.keys() - junctions if degree[ref] < 2}
        retained = [wire for wire in wires if loose.isdisjoint((wire.start.ref, wire.end.ref))]
        if retained == wires:
            break
        wires = retained
    reachable = refs | junctions
    while True:
        expanded = reachable | {
            endpoint.ref for wire in wires if not reachable.isdisjoint((wire.start.ref, wire.end.ref))
            for endpoint in wire.endpoints
        }
        if expanded == reachable:
            break
        reachable = expanded
    wires = [wire for wire in wires if {wire.start.ref, wire.end.ref} <= reachable]
    kinds = {part.kind for part in parts.values()}
    return Schematic(
        parts, wires, {ref: position for ref, position in source.junctions.items() if ref in reachable},
        {kind: symbol for kind, symbol in source.symbols.items() if kind in kinds},
        {pin for pin in source.no_connect if pin.ref in refs},
        {key: note for key, note in source.notes.items() if key in notes},
    )


def paste(
    destination: Schematic, source: Schematic, offset: Point, reserved: Collection[str] = (),
) -> tuple[list[str], list[str], list[str]]:
    def translated(point: Point) -> Point:
        return point[0] + offset[0], point[1] + offset[1]

    kinds = {}
    for key, symbol in source.symbols.items():
        kind = key
        if key in destination.symbols and destination.symbols[key] != symbol:
            kind = f"user_{uuid4().hex[:24]}"
        destination.symbols[kind] = symbol
        kinds[key] = kind

    refs = {}
    part_refs, junction_refs, note_refs = [], [], []
    taken = set(reserved)
    packages = {}
    for component in source.components.values():
        kind = kinds.get(component.kind, component.kind)
        options = component.options
        part = destination.place(kind, translated(component.position), taken)
        if options.package:
            if options.package not in packages:
                package_ref = destination.next_ref("U", taken)
                used = {ref.casefold() for ref in destination.components.keys() | taken}
                suffixes = {
                    unit.options.unit or ("B" if unit.kind == "opamp_b" else "A")
                    for unit in source.components.values() if unit.options.package == options.package
                }
                while {(package_ref + suffix).casefold() for suffix in suffixes} & used:
                    taken.add(package_ref)
                    package_ref = destination.next_ref("U", taken)
                packages[options.package] = uuid4().hex, package_ref
                taken.add(package_ref)
            package, package_ref = packages[options.package]
            suffix = options.unit or ("B" if component.kind == "opamp_b" else "A")
            destination.rename_component(part.ref, package_ref + suffix)
            options = replace(options, package=package, package_ref=package_ref)
        destination.components[part.ref] = replace(
            component, ref=part.ref, kind=kind, position=part.position, uid=part.uid, options=options,
        )
        refs[component.ref] = part.ref
        part_refs.append(part.ref)
    for ref, position in source.junctions.items():
        new_ref = destination.next_ref("#J")
        destination.junctions[new_ref] = translated(position)
        refs[ref] = new_ref
        junction_refs.append(new_ref)
    for note in source.notes.values():
        new_ref = destination.next_ref("#NOTE")
        destination.notes[new_ref] = replace(note, position=translated(note.position))
        note_refs.append(new_ref)
    for wire in source.wires:
        destination.connect(Wire(
            Endpoint(refs[wire.start.ref], wire.start.pin), Endpoint(refs[wire.end.ref], wire.end.pin),
            tuple(map(translated, wire.corners)),
        ))
    destination.no_connect.update(Endpoint(refs[pin.ref], pin.pin) for pin in source.no_connect)
    return part_refs, junction_refs, note_refs


def unmatched_pins(schematic: Schematic, ref: str, pin_keys: set[str]) -> set[str]:
    return {
        endpoint.pin for wire in schematic.wires for endpoint in wire.endpoints
        if endpoint.ref == ref and endpoint.pin not in pin_keys
    }


def connected_symbol_changes(schematic: Schematic, kind: str, symbol: Symbol) -> list[tuple[Endpoint, bool]]:
    before = {pin.key: pin for pin in schematic.symbols[kind].pins}
    after = {pin.key: pin for pin in symbol.pins}
    used = {
        endpoint for wire in schematic.wires for endpoint in wire.endpoints
        if endpoint.pin and schematic.components[endpoint.ref].kind == kind
    }
    return [
        (pin, pin.pin not in after) for pin in sorted(used)
        if before[pin.pin] != after.get(pin.pin)
    ]


def update_symbol(schematic: Schematic, kind: str, symbol: Symbol) -> None:
    if schematic.symbols[kind] == symbol:
        return
    keys = {pin.key for pin in symbol.pins}
    refs = {part.ref for part in schematic.components.values() if part.kind == kind}
    wires = {
        wire for wire in schematic.wires
        if any(pin.ref in refs and pin.pin not in keys for pin in wire.endpoints)
    }
    if wires:
        schematic.remove(set(), wires)
    schematic.no_connect = {pin for pin in schematic.no_connect if pin.ref not in refs or pin.pin in keys}
    schematic.symbols[kind] = symbol
