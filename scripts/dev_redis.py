"""Tiny Redis-compatible server for local development on machines without Docker or Redis.

    python scripts/dev_redis.py --port 6390       # then REDIS_URL=redis://127.0.0.1:6390/0

It runs fakeredis (an in-memory Python implementation of the Redis protocol, from requirements-dev.txt).
Use it only for local testing and benchmarks; Docker Compose and production use real Redis.
"""

from __future__ import annotations

import argparse

from fakeredis import TcpFakeServer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6390)
    args = parser.parse_args()
    server = TcpFakeServer((args.host, args.port), server_type="redis")
    print(f"dev Redis (fakeredis) listening on redis://{args.host}:{args.port}/0", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
