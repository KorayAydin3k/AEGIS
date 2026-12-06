"""Measure sequential warm HTTP requests to a local AEGIS instance."""
import argparse
from http.client import HTTPConnection
import json
from math import ceil
import platform
from statistics import median
from time import perf_counter

from aegis.api import EXAMPLE, MODEL_ID


def measure(connection, route, payload, accounts, samples):
    body = json.dumps(payload).encode()
    durations = []
    for iteration in range(samples + 1):
        start = perf_counter()
        connection.request("POST", "/api/v1/" + route, body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = response.read()
        elapsed = perf_counter() - start
        if response.status != 200:
            raise ValueError(f"{route} returned HTTP {response.status}")
        result = json.loads(data)
        if result["model_id"] != MODEL_ID or result.get("accounts", 1) != accounts:
            raise ValueError(f"{route} returned an unexpected model or account count")
        if iteration:
            durations.append(elapsed)
    return {"route": route, "accounts_per_request": accounts, "samples": samples,
            "median_ms": round(1000 * median(durations), 2),
            "p95_ms_nearest_rank": round(1000 * sorted(durations)[ceil(.95 * samples) - 1], 2),
            "accounts_per_second_of_request_time": round(accounts * samples / sum(durations), 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    connection = HTTPConnection("127.0.0.1", args.port, timeout=120)
    try:
        rows = [measure(connection, "risk/predict", EXAMPLE, 1, args.samples),
                measure(connection, "portfolio/summary", {"accounts": [EXAMPLE] * 6000}, 6000, args.samples)]
    finally:
        connection.close()
    print(json.dumps({"model_id": MODEL_ID, "machine": platform.node(),
                      "architecture": platform.machine(), "python_client": platform.python_version(),
                      "method": "Sequential loopback HTTP, one discarded warm-up per endpoint, repeated synthetic account",
                      "results": rows}, indent=2))


if __name__ == "__main__":
    main()
