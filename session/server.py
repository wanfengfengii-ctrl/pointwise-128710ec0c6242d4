import argparse
from http.server import ThreadingHTTPServer

from session.http import build_handler
from session.storage import initialize_database


def make_server(database, host='127.0.0.1', port=8080, *, listen_slots=4):
    initialize_database(database)
    return ThreadingHTTPServer((host, port), build_handler(database, listen_slots=listen_slots))


def serve(database, host='127.0.0.1', port=8080, *, listen_slots=4):
    with make_server(database, host, port, listen_slots=listen_slots) as server:
        print(server.server_port, flush=True)
        server.serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local radio rehearsal monitor service')
    parser.add_argument('--database', required=True)
    parser.add_argument('--host', choices=('127.0.0.1', 'localhost'), default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--listen-slots', type=int, default=4)
    args = parser.parse_args(argv)
    if args.listen_slots < 1:
        parser.error('--listen-slots must be positive')
    try:
        serve(args.database, args.host, args.port, listen_slots=args.listen_slots)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
