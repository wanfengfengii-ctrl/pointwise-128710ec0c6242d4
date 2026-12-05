import argparse
from copy import deepcopy
from http.server import ThreadingHTTPServer
from threading import Lock

from session.http import RehearsalHandler
from session.lifecycle import RehearsalError


class SlotMemory:
    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._lock = Lock()
        self._record = None

    def replace(self, slots, metadata):
        if not isinstance(slots, list) or any(type(value) is not int for value in slots):
            raise RehearsalError(400, "invalid_slots")
        if not isinstance(metadata, dict):
            raise RehearsalError(400, "invalid_slot_metadata")
        if len(slots) > self.capacity:
            raise RehearsalError(409, "slot_capacity_exceeded")
        with self._lock:
            self._record = (tuple(slots), deepcopy(metadata))

    def snapshot(self):
        with self._lock:
            return deepcopy(self._record)


class BoxHandler(RehearsalHandler):
    memory = None

    def _dispatch(self, operation):
        try:
            status, body = operation()
        except RehearsalError as error:
            status, body = error.status, {"error": error.code}
        self._reply(status, body)

    def _get(self):
        if self._path() == ["health"]:
            return 200, {"status": "ready", "slots": self.memory.capacity}
        raise RehearsalError(404, "route_not_found")

    def _post(self):
        raise RehearsalError(404, "route_not_found")


def make_server(port=8081, *, slots=4):
    class Handler(BoxHandler):
        memory = SlotMemory(slots)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Portable rehearsal listen box")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--slots", type=int, default=4)
    args = parser.parse_args(argv)
    if args.slots < 1:
        parser.error("--slots must be positive")
    try:
        with make_server(args.port, slots=args.slots) as server:
            print(server.server_port, flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
