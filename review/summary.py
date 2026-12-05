from dataclasses import dataclass

from draft.contributions import SAMPLE_LIMIT
from review.coverage import TakeCoverage


@dataclass(frozen=True)
class SeatSummary:
    seat: str
    peak: int
    clipped_ticks: int

    def to_record(self):
        return {'seat': self.seat, 'peak': self.peak, 'clippedTicks': self.clipped_ticks}


def summarize_takes(seats: tuple[str, ...], coverage: TakeCoverage):
    peaks = dict.fromkeys(seats, 0)
    clips = dict.fromkeys(seats, 0)
    for take in coverage.takes:
        for mix in take.mix.seats:
            peaks[mix.seat] = max(peaks[mix.seat], abs(mix.output))
            if abs(mix.total) > SAMPLE_LIMIT:
                clips[mix.seat] += 1
    return tuple(SeatSummary(seat, peaks[seat], clips[seat]) for seat in seats)
