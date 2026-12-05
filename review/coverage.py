from dataclasses import dataclass

from monitor.takes import Take, list_takes
from session.lifecycle import RehearsalError


@dataclass(frozen=True)
class TakeCoverage:
    score: str
    takes: tuple[Take, ...]

    @property
    def first_tick(self):
        return self.takes[0].tick

    @property
    def last_tick(self):
        return self.takes[-1].tick

    def references(self):
        return tuple((take.tick, take.mix.score) for take in self.takes)


def collect_coverage(db, run_id, score_id):
    takes = list_takes(db, run_id)
    if not takes:
        raise RehearsalError(409, 'run_has_no_takes')
    for expected_tick, take in enumerate(takes, start=1):
        if take.tick != expected_tick or take.mix.score != score_id:
            raise RehearsalError(409, 'inconsistent_take_coverage')
    return TakeCoverage(score_id, takes)
