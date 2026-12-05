"""Parsing and offline playback of a portable comparison listen bundle."""
from draft.contributions import calculate_direct_mix
from draft.lines import Line
from draft.topology import FeedbackCycle, direct_order
from session.lifecycle import RehearsalError


MODES = ('original', 'mute')


def _positive_integer(value):
    return type(value) is int and value > 0


def _invalid(code='invalid_bundle'):
    return RehearsalError(400, code)


def _unfulfillable(code='listen_material_missing'):
    return RehearsalError(409, code)


def parse_record(record):
    """Structurally validate a console 201 response.  Raises 400 when malformed."""
    if not isinstance(record, dict):
        raise _invalid('invalid_bundle')
    for field in ('run', 'pack', 'score'):
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise _invalid('invalid_bundle')
    if not _positive_integer(record.get('tick')):
        raise _invalid('invalid_bundle')
    bundle = record.get('bundle')
    if not isinstance(bundle, dict):
        raise _invalid('invalid_bundle')
    slots = bundle.get('slots')
    metadata = bundle.get('metadata')
    if not isinstance(slots, list) or any(type(value) is not int for value in slots):
        raise _invalid('invalid_bundle')
    if not isinstance(metadata, dict):
        raise _invalid('invalid_bundle')
    return record


def _slot_index(slots, entry):
    if not isinstance(entry, dict) or type(entry.get('slot')) is not int:
        raise _invalid('invalid_bundle')
    index = entry['slot']
    if not 0 <= index < len(slots):
        raise _unfulfillable('listen_material_missing')
    return index


def decode_material(record):
    """Return the parsed playback material, or 409 if slots cannot fulfil it."""
    slots = record['bundle']['slots']
    metadata = record['bundle']['metadata']

    seats = metadata.get('seats')
    if not isinstance(seats, list) or not seats:
        raise _invalid('invalid_bundle')
    if any(not isinstance(seat, str) or not seat.strip() for seat in seats):
        raise _invalid('invalid_bundle')
    if len(set(seats)) != len(seats):
        raise _invalid('invalid_bundle')

    mute = metadata.get('mute')
    listen = metadata.get('listen')
    if not isinstance(mute, str) or mute not in seats:
        raise _invalid('invalid_bundle')
    if not isinstance(listen, list) or not listen:
        raise _invalid('invalid_bundle')
    if any(not isinstance(seat, str) or seat not in seats for seat in listen):
        raise _invalid('invalid_bundle')
    if len(set(listen)) != len(listen):
        raise _invalid('invalid_bundle')

    lines = metadata.get('lines')
    if not isinstance(lines, list):
        raise _invalid('invalid_bundle')
    parsed_lines = []
    for item in lines:
        if not isinstance(item, dict):
            raise _invalid('invalid_bundle')
        line_id = item.get('line')
        source = item.get('source')
        target = item.get('target')
        gain = item.get('gain')
        if (not isinstance(line_id, str) or not isinstance(source, str)
                or not isinstance(target, str) or source not in seats
                or target not in seats or type(gain) is not int
                or gain not in (-2, -1, 1, 2)):
            raise _invalid('invalid_bundle')
        parsed_lines.append(Line(line_id, source, target, gain))

    dry = metadata.get('dry')
    products = metadata.get('products')
    if not isinstance(dry, list) or not isinstance(products, list):
        raise _invalid('invalid_bundle')

    dry_values = {}
    for entry in dry:
        index = _slot_index(slots, entry)
        seat = entry.get('seat')
        if not isinstance(seat, str) or seat not in seats:
            raise _invalid('invalid_bundle')
        if seat in dry_values:
            raise _invalid('invalid_bundle')
        dry_values[seat] = slots[index]

    product_values = {}
    for entry in products:
        index = _slot_index(slots, entry)
        seat = entry.get('seat')
        modes = entry.get('modes')
        if not isinstance(seat, str) or seat not in listen:
            raise _invalid('invalid_bundle')
        if not isinstance(modes, list) or not modes:
            raise _invalid('invalid_bundle')
        if any(not isinstance(mode, str) or mode not in MODES for mode in modes):
            raise _invalid('invalid_bundle')
        if len(set(modes)) != len(modes):
            raise _invalid('invalid_bundle')
        for mode in modes:
            if (seat, mode) in product_values:
                raise _invalid('invalid_bundle')
            product_values[(seat, mode)] = slots[index]

    material = (tuple(seats), tuple(listen), mute, tuple(parsed_lines),
                dry_values, product_values)
    _verify_playable(material)
    return material


def _require_dry(closures, dry_values, mute, seat, mode):
    needed = closures[seat] if mode == 'original' else closures[seat] - {mute}
    if not needed <= set(dry_values):
        raise _unfulfillable('listen_material_missing')
    return needed


def _closures(seats, lines):
    predecessors = {seat: set() for seat in seats}
    for line in lines:
        predecessors[line.target].add(line.source)
    result = {}
    for seat in seats:
        seen = set()
        stack = [seat]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(predecessors[current])
        result[seat] = seen
    return result


def _verify_playable(material):
    seats, listen, mute, lines, dry_values, product_values = material
    closures = _closures(seats, lines)
    needs_recompute = any(
        (seat, mode) not in product_values for seat in listen for mode in MODES
    )
    if needs_recompute:
        try:
            direct_order(seats, lines)
        except FeedbackCycle as error:
            raise _unfulfillable('listen_material_unfulfillable') from error
    for seat in listen:
        if (seat, 'original') not in product_values:
            _require_dry(closures, dry_values, mute, seat, 'original')
        if (seat, 'mute') not in product_values:
            _require_dry(closures, dry_values, mute, seat, 'mute')


def play(material, mode):
    if mode not in MODES:
        raise RehearsalError(400, 'invalid_listen_mode')
    seats, listen, mute, lines, dry_values, product_values = material
    closures = _closures(seats, lines)

    outputs = {}
    for seat in listen:
        if (seat, mode) in product_values:
            outputs[seat] = product_values[(seat, mode)]
            continue
        needed = _require_dry(closures, dry_values, mute, seat, mode)
        samples = tuple(dry_values[item] if item in needed else 0 for item in seats)
        mixes, _ = calculate_direct_mix(seats, lines, samples)
        outputs[seat] = next(mix.output for mix in mixes if mix.seat == seat)
    return outputs
