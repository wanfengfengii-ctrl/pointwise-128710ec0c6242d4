import argparse
from copy import deepcopy
from http.server import ThreadingHTTPServer
from threading import Lock

from monitor.listen_play import MODES, decode_material, parse_record, play
from session.http import RehearsalHandler
from session.lifecycle import RehearsalError


class SlotMemory:
    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._lock = Lock()
        self._loaded = None

    def install(self, record, material):
        slots = record["bundle"]["slots"]
        if len(slots) > self.capacity:
            raise RehearsalError(409, "slot_capacity_exceeded")
        with self._lock:
            self._loaded = (deepcopy(record), material)

    def snapshot(self):
        with self._lock:
            return deepcopy(self._loaded)


def load_record(memory, body):
    record = parse_record(body)
    material = decode_material(record)
    memory.install(record, material)
    return {
        "run": record["run"],
        "pack": record["pack"],
        "tick": record["tick"],
        "score": record["score"],
    }


def listen(memory, body):
    if not isinstance(body, dict):
        raise RehearsalError(400, "expected_json_object")
    run = body.get("run")
    pack = body.get("pack")
    mode = body.get("mode")
    if not isinstance(run, str) or not run.strip() or "\x00" in run:
        raise RehearsalError(400, "invalid_run")
    if not isinstance(pack, str) or not pack.strip() or "\x00" in pack:
        raise RehearsalError(400, "invalid_pack")
    if not isinstance(mode, str) or mode not in MODES:
        raise RehearsalError(400, "invalid_listen_mode")
    loaded = memory.snapshot()
    if loaded is None:
        raise RehearsalError(404, "pack_not_loaded")
    record, material = loaded
    if record["run"] != run or record["pack"] != pack:
        raise RehearsalError(404, "pack_not_loaded")
    outputs = play(material, mode)
    return {
        "run": record["run"],
        "pack": record["pack"],
        "tick": record["tick"],
        "score": record["score"],
        "mode": mode,
        "outputs": outputs,
    }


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
        path = self._path()
        if path == ["load"]:
            return 200, load_record(self.memory, self._body())
        if path == ["listen"]:
            return 200, listen(self.memory, self._body())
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
