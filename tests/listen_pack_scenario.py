import argparse
import json
import selectors
import subprocess
import sys
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory


PRIMARY_LINES = (("A", "B", 2), ("A", "C", 2), ("A", "D", 2), ("E", "D", 1))
CHAIN_LINES = (("A", "B", 2), ("E", "B", 1), ("B", "C", -1),
               ("B", "D", -1), ("A", "C", 1), ("A", "D", 1))
TARGETS = ["B", "C", "D"]
ORIGINAL = {"B": 41, "C": 42, "D": 127}
MUTED = {"B": 1, "C": 2, "D": 127}


def check(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {expected!r}, got {actual!r}")


def request(port, path, *, body=None, status=200):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        if body is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(body).encode("utf-8"),
                               {"Content-Type": "application/json"})
        response = connection.getresponse()
        record = json.loads(response.read())
        if response.status != status:
            raise AssertionError(f"{path}: expected HTTP {status}, got {response.status}: {record}")
        return record
    finally:
        connection.close()


@contextmanager
def running(module, *args):
    command = [sys.executable, "-B", "-m", module, "--port", "0", *args]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=10):
                    raise TimeoutError(f"{module} did not report its port")
            line = process.stdout.readline().strip()
            if not line.isdecimal():
                raise RuntimeError(f"{module} did not start: {line!r}")
            port = int(line)
            check(request(port, "/health")["status"], "ready")
            yield port
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def console(database, slots):
    return running("session.server", "--database", str(database), "--listen-slots", str(slots))


def seed(port, run, lines, inputs):
    base = f"/runs/{run}"
    request(port, "/runs", body={"run": run, "name": "返听对照", "seats": list(inputs)}, status=201)
    for source, target, gain in lines:
        revision = request(port, base + "/drafts", body={"line": source + target,
                           "source": source, "target": target, "gain": gain}, status=201)["revision"]
    preview = request(port, base + "/previews", body={"revision": revision,
                      "inputs": dict(inputs, A=0)}, status=201)
    request(port, base + "/scores", body={"score": "S", "preview": preview["preview"]}, status=201)
    request(port, base + "/open", body={"score": "S"})
    return request(port, base + "/ticks", body={"tick": 1, "inputs": inputs}), preview


def outputs(record):
    return {item["seat"]: item["output"] for item in record["seats"] if item["seat"] in TARGETS}


def scenario(database, feature):
    pack_path = "/runs/study/listen-packs"
    issue = {"pack": "P", "tick": 1, "seats": TARGETS, "mute": "A"}
    reference = {"run": "study", "pack": "P", "tick": 1, "score": "S"}
    with running("monitor.listen_box", "--slots", "4") as box:
        check(request(box, "/health")["slots"], 4)
        with console(database, 4) as control:
            take, preview = seed(control, "study", PRIMARY_LINES, dict(A=20, B=1, C=2, D=127, E=0))
            check(outputs(take), ORIGINAL)
            check(outputs(preview), MUTED)
            check(take["seats"][3], {"seat": "D", "total": 167, "output": 127})
            request(control, "/runs/study/drafts", body={"line": "CB", "source": "C",
                    "target": "B", "gain": -1}, status=201)
            if feature:
                pack = request(control, pack_path, body=issue, status=201)
                check({key: pack[key] for key in reference}, reference)
                check(len(pack["bundle"]["slots"]), 4)
                load = request(box, "/load", body=pack)
                check({key: load[key] for key in reference}, reference)
                chain, chain_mute = seed(control, "chain", CHAIN_LINES, dict(A=20, B=127, C=2, D=3, E=0))
                check(outputs(chain), {"B": 127, "C": -105, "D": -104})
                check(outputs(chain_mute), {"B": 127, "C": -125, "D": -124})
                request(control, "/runs/chain/listen-packs", body=issue, status=409)
            review = request(control, "/runs/study/close", body={"close": "R"}, status=201)
            check(review["seats"][3], {"seat": "D", "peak": 127, "clippedTicks": 1})
        if feature:
            played = []
            for mode, expected in (("mute", MUTED), ("original", ORIGINAL), ("mute", MUTED)):
                reply = request(box, "/listen", body={"run": "study", "pack": "P", "mode": mode})
                check(reply, dict(reference, mode=mode, outputs=expected))
                played.append(reply)
    with console(database, 3) as control:
        check(request(control, "/reviews/R"), review)
        if feature:
            request(control, pack_path, body=dict(issue, pack="Q"), status=409)
    if feature:
        with running("monitor.listen_box", "--slots", "3") as smaller:
            request(smaller, "/load", body=pack, status=409)
        with console(database, 4) as control:
            check(request(control, pack_path, body=issue, status=201), pack)
            request(control, pack_path, body=dict(issue, mute="E"), status=409)
            request(control, pack_path, body=dict(issue, pack="Q"), status=201)
            check(request(control, "/runs/study/ticks", body={"tick": 1, "inputs": take["inputs"]}), take)
            check(request(control, "/reviews/R"), review)
        print(json.dumps({"slots": len(pack["bundle"]["slots"]), "offline": played,
                          "originalReviewD": review["seats"][3]}, ensure_ascii=False))
    else:
        print(json.dumps({"tick": take, "mutePreview": outputs(preview),
                          "originalReviewD": review["seats"][3]}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Run the comparison-listen scenario")
    parser.add_argument("--feature", action="store_true", help="exercise issuance and offline listening")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="listen-pack-") as directory:
        scenario(Path(directory) / "rehearsal.sqlite3", args.feature)


if __name__ == "__main__":
    main()
