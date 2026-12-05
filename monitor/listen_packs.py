"""Issuance and offline playback of single-take comparison listen packs.

A pack carries integer slots.  Every slot is either the dry sample of one
named seat from the original take, or the clipped output ("product") of one
designated listening seat.  A seat/mode whose product is absent is recomputed
from the dry samples of that seat and all of its upstream seats.
"""
from dataclasses import dataclass
from itertools import product

from draft.contributions import calculate_direct_mix
from draft.topology import FeedbackCycle
from issue.readback import get_signed_score
from monitor.takes import read_take
from session.lifecycle import RehearsalError, read_run, require_positive_integer
from session.seats import read_seats, require_text
from session.storage import decode_record, encode_record, write_transaction


LISTEN_SEAT_LIMIT = 5
MODES = ('original', 'mute')


@dataclass(frozen=True)
class ListenPackReceipt:
    request: dict
    record: dict


def _listen_seats(value):
    if not isinstance(value, list) or not value:
        raise RehearsalError(400, 'invalid_listen_seats')
    seats = tuple(require_text(item, 'seat') for item in value)
    if len(set(seats)) != len(seats):
        raise RehearsalError(400, 'duplicate_listen_seat')
    return seats


def _signature(tick, seats, mute):
    return {'tick': tick, 'seats': sorted(seats), 'mute': mute}


def read_receipt(db, run_id, pack_id):
    row = db.execute(
        'SELECT request, record FROM listen_packs WHERE run_id = ? AND pack_id = ?',
        (run_id, pack_id),
    ).fetchone()
    if row is None:
        return None
    return ListenPackReceipt(decode_record(row['request']), decode_record(row['record']))


def _ancestor_sets(seats, lines):
    predecessors = {seat: set() for seat in seats}
    for line in lines:
        predecessors[line.target].add(line.source)
    closures = {}
    for seat in seats:
        seen = set()
        stack = [seat]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(predecessors[current])
        closures[seat] = seen
    return closures


def _seat_options(seat, original, muted):
    if original[seat] == muted[seat]:
        # Both tracks hear the same value, so one product can serve both.
        return [(), ('shared',)]
    return [(), ('original',), ('mute',), ('original', 'mute')]


def select_slot_plan(seats, lines, listen, mute, original, muted):
    """Choose the fewest slots that make both tracks playable.

    Returns ``(dry_seats, products)`` where ``dry_seats`` is a set of seat ids
    whose dry sample must be in the bundle and ``products`` is an ordered list
    of ``{'seat', 'modes', 'value'}`` product slots.
    """
    closures = _ancestor_sets(seats, lines)
    mode_closure = {}
    for seat in listen:
        mode_closure[(seat, 'original')] = closures[seat]
        mode_closure[(seat, 'mute')] = closures[seat] - {mute}

    options = [_seat_options(seat, original, muted) for seat in listen]
    best = None
    for choice in product(*options):
        covered = set()
        products = []
        for seat, option in zip(listen, choice):
            if option == ('shared',):
                covered.add((seat, 'original'))
                covered.add((seat, 'mute'))
                products.append({
                    'seat': seat,
                    'modes': ['original', 'mute'],
                    'value': original[seat],
                })
            else:
                for mode in option:
                    covered.add((seat, mode))
                    products.append({
                        'seat': seat,
                        'modes': [mode],
                        'value': (original if mode == 'original' else muted)[seat],
                    })
        dry = set()
        for seat in listen:
            for mode in MODES:
                if (seat, mode) not in covered:
                    dry |= mode_closure[(seat, mode)]
        key = (len(products) + len(dry), len(products), tuple(sorted(dry)))
        if best is None or key < best[0]:
            best = (key, dry, products)
    return best[1], best[2]


def build_bundle(run_id, tick, score, seats, mute, listen, inputs, dry, products):
    slots = []
    dry_entries = []
    for seat in seats:
        if seat in dry:
            dry_entries.append({'seat': seat, 'slot': len(slots)})
            slots.append(inputs[seat])
    product_entries = []
    for item in products:
        product_entries.append({
            'seat': item['seat'],
            'modes': list(item['modes']),
            'slot': len(slots),
        })
        slots.append(item['value'])
    metadata = {
        'run': run_id,
        'tick': tick,
        'score': score.score,
        'seats': list(seats),
        'mute': mute,
        'listen': list(listen),
        'lines': [line.to_record() for line in score.lines],
        'dry': dry_entries,
        'products': product_entries,
    }
    return {'slots': slots, 'metadata': metadata}


def issue_listen_pack(db, run_id, body, capacity):
    pack_id = require_text(body.get('pack'), 'pack')
    tick = require_positive_integer(body.get('tick'), 'tick')
    listen = _listen_seats(body.get('seats'))
    mute = require_text(body.get('mute'), 'mute')
    signature = _signature(tick, listen, mute)

    with write_transaction(db):
        read_run(db, run_id)
        previous = read_receipt(db, run_id, pack_id)
        if previous is not None:
            if previous.request != signature:
                raise RehearsalError(409, 'pack_request_changed')
            return previous.record

        run_seats = read_seats(db, run_id)
        take = read_take(db, run_id, tick)
        if take is None:
            raise RehearsalError(404, 'take_not_found')
        if any(seat not in run_seats for seat in listen) or mute not in run_seats:
            raise RehearsalError(404, 'seat_not_found')

        score = get_signed_score(db, run_id, take.mix.score)
        if len(score.seats) > LISTEN_SEAT_LIMIT:
            raise RehearsalError(409, 'listen_run_seat_limit')
        try:
            inputs = {seat: take.inputs[seat] for seat in score.seats}
        except KeyError as error:
            raise RehearsalError(409, 'inconsistent_take') from error

        original_samples = tuple(inputs[seat] for seat in score.seats)
        muted_samples = tuple(
            0 if seat == mute else inputs[seat] for seat in score.seats
        )
        try:
            original_mixes, _ = calculate_direct_mix(score.seats, score.lines, original_samples)
            muted_mixes, _ = calculate_direct_mix(score.seats, score.lines, muted_samples)
        except FeedbackCycle as error:
            raise RehearsalError(409, 'feedback_cycle') from error
        original = {mix.seat: mix.output for mix in original_mixes}
        muted = {mix.seat: mix.output for mix in muted_mixes}

        dry, products = select_slot_plan(
            score.seats, score.lines, listen, mute, original, muted,
        )
        bundle = build_bundle(
            run_id, tick, score, score.seats, mute, listen, inputs, dry, products,
        )
        if len(bundle['slots']) > capacity:
            raise RehearsalError(409, 'listen_pack_capacity_exceeded')

        record = {
            'run': run_id,
            'pack': pack_id,
            'tick': tick,
            'score': take.mix.score,
            'bundle': bundle,
        }
        db.execute(
            'INSERT INTO listen_packs (run_id, pack_id, tick, request, record) '
            'VALUES (?, ?, ?, ?, ?)',
            (run_id, pack_id, tick, encode_record(signature), encode_record(record)),
        )
    return record
