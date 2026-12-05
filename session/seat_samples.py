from collections.abc import Mapping

from session.lifecycle import RehearsalError


def normalize_samples(seats, value):
    if not isinstance(value, Mapping) or set(value) != set(seats):
        raise RehearsalError(400, 'invalid_input_seats')
    samples = tuple(value[seat] for seat in seats)
    if any(type(sample) is not int for sample in samples):
        raise RehearsalError(400, 'invalid_sample')
    return samples


def samples_by_seat(seats, samples):
    return dict(zip(seats, samples, strict=True))
