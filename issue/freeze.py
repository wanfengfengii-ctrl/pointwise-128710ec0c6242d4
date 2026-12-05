from dataclasses import dataclass

from draft.lines import Line


@dataclass(frozen=True)
class SignedScore:
    run: str
    score: str
    revision: int
    preview: int
    seats: tuple[str, ...]
    lines: tuple[Line, ...]

    def to_record(self):
        return {
            'run': self.run,
            'score': self.score,
            'revision': self.revision,
            'preview': self.preview,
            'seats': list(self.seats),
            'lines': [line.to_record() for line in self.lines],
        }

    @classmethod
    def from_record(cls, record):
        return cls(
            run=record['run'],
            score=record['score'],
            revision=record['revision'],
            preview=record['preview'],
            seats=tuple(record['seats']),
            lines=tuple(Line(**line) for line in record['lines']),
        )


def freeze_score(score_id, seats, revision, preview):
    return SignedScore(
        run=revision.run,
        score=score_id,
        revision=revision.revision,
        preview=preview['preview'],
        seats=tuple(seats),
        lines=tuple(revision.lines),
    )
