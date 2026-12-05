from dataclasses import dataclass

from draft.contributions import SeatMix, calculate_direct_mix
from issue.freeze import SignedScore


@dataclass(frozen=True)
class TakeMix:
    score: str
    seats: tuple[SeatMix, ...]


def mix_take(score: SignedScore, samples: tuple[int, ...]) -> TakeMix:
    mixes, _ = calculate_direct_mix(score.seats, score.lines, samples)
    return TakeMix(score.score, mixes)
