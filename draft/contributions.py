from dataclasses import dataclass

from draft.lines import Line
from draft.topology import direct_order
from session.seat_samples import samples_by_seat


SAMPLE_LIMIT = 127


@dataclass(frozen=True)
class SeatMix:
    seat: str
    total: int
    output: int

    def to_record(self):
        return {'seat': self.seat, 'total': self.total, 'output': self.output}


def clamp_sample(value):
    return max(-SAMPLE_LIMIT, min(SAMPLE_LIMIT, value))


def calculate_direct_mix(
    seats: tuple[str, ...], lines: tuple[Line, ...], samples: tuple[int, ...]
):
    order = direct_order(seats, lines)
    local = samples_by_seat(seats, samples)
    incoming = {seat: [] for seat in seats}
    for line in lines:
        incoming[line.target].append(line)

    mixes = {}
    contributions = {}
    for seat in order:
        total = local[seat]
        for line in incoming[seat]:
            value = mixes[line.source].output * line.gain
            total += value
            contributions[line.line] = {
                'line': line.line, 'source': line.source, 'target': seat, 'value': value,
            }
        mixes[seat] = SeatMix(seat, total, clamp_sample(total))

    return (
        tuple(mixes[seat] for seat in seats),
        tuple(contributions[line_id] for line_id in sorted(contributions)),
    )
