from heapq import heapify, heappop, heappush

from draft.lines import Line


class FeedbackCycle(Exception):
    pass


def direct_order(seats: tuple[str, ...], lines: tuple[Line, ...]) -> tuple[str, ...]:
    position = {seat: index for index, seat in enumerate(seats)}
    outgoing = {seat: [] for seat in seats}
    pending = dict.fromkeys(seats, 0)
    for line in lines:
        outgoing[line.source].append(line.target)
        pending[line.target] += 1

    ready = [position[seat] for seat in seats if pending[seat] == 0]
    heapify(ready)
    ordered = []
    while ready:
        source = seats[heappop(ready)]
        ordered.append(source)
        for target in outgoing[source]:
            pending[target] -= 1
            if pending[target] == 0:
                heappush(ready, position[target])

    if len(ordered) != len(seats):
        raise FeedbackCycle('the direct lines contain a feedback cycle')
    return tuple(ordered)
