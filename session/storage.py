import json
import sqlite3
from contextlib import closing, contextmanager


SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    phase TEXT NOT NULL CHECK (phase IN ('preparing', 'rehearsing', 'closed')),
    score_id TEXT,
    CHECK ((phase = 'preparing' AND score_id IS NULL) OR
           (phase IN ('rehearsing', 'closed') AND score_id IS NOT NULL)),
    FOREIGN KEY (run_id, score_id) REFERENCES signed_scores (run_id, score_id)
);
CREATE TABLE IF NOT EXISTS seats (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    seat_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    PRIMARY KEY (run_id, seat_id),
    UNIQUE (run_id, position)
);
CREATE TABLE IF NOT EXISTS line_identities (
    run_id TEXT NOT NULL,
    line_id TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    PRIMARY KEY (run_id, line_id),
    FOREIGN KEY (run_id, source) REFERENCES seats (run_id, seat_id),
    FOREIGN KEY (run_id, target) REFERENCES seats (run_id, seat_id)
);
CREATE TABLE IF NOT EXISTS draft_revisions (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    lines TEXT NOT NULL,
    PRIMARY KEY (run_id, revision)
);
CREATE TABLE IF NOT EXISTS previews (
    run_id TEXT NOT NULL,
    preview_id INTEGER NOT NULL CHECK (preview_id > 0),
    revision INTEGER NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (run_id, preview_id),
    FOREIGN KEY (run_id, revision) REFERENCES draft_revisions (run_id, revision)
);
CREATE TABLE IF NOT EXISTS signed_scores (
    run_id TEXT NOT NULL,
    score_id TEXT NOT NULL,
    preview_id INTEGER NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (run_id, score_id),
    FOREIGN KEY (run_id, preview_id) REFERENCES previews (run_id, preview_id)
);
CREATE TABLE IF NOT EXISTS progress (
    run_id TEXT PRIMARY KEY NOT NULL REFERENCES runs (run_id),
    next_tick INTEGER NOT NULL CHECK (next_tick > 0)
);
CREATE TABLE IF NOT EXISTS takes (
    run_id TEXT NOT NULL,
    tick INTEGER NOT NULL CHECK (tick > 0),
    score_id TEXT NOT NULL,
    facts TEXT NOT NULL,
    PRIMARY KEY (run_id, tick),
    FOREIGN KEY (run_id, score_id) REFERENCES signed_scores (run_id, score_id)
);
CREATE TABLE IF NOT EXISTS reviews (
    close_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL UNIQUE,
    score_id TEXT NOT NULL,
    record TEXT NOT NULL,
    FOREIGN KEY (run_id, score_id) REFERENCES signed_scores (run_id, score_id)
);
CREATE TABLE IF NOT EXISTS listen_packs (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    pack_id TEXT NOT NULL,
    tick INTEGER NOT NULL CHECK (tick > 0),
    request TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (run_id, pack_id),
    FOREIGN KEY (run_id, tick) REFERENCES takes (run_id, tick)
);
COMMIT;
'''


SQLITE_INTEGER_MAX = (1 << 63) - 1


def connect_database(database):
    db = sqlite3.connect(database, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
    except BaseException:
        db.close()
        raise
    return db


def initialize_database(database):
    with closing(connect_database(database)) as db:
        db.executescript(SCHEMA)


@contextmanager
def write_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def encode_record(record):
    return json.dumps(record, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def decode_record(record):
    return json.loads(record)
