"""Turns raw results into Markdown tables. Usage: report.py RESULTS.jsonl"""
import json
import statistics
import sys

NAMES = {"xito": "Xito", "axum": "Axum", "starlette-uvicorn": "Starlette on Uvicorn",
         "starlette-granian": "Starlette on Granian", "fastapi": "FastAPI",
         "fastapi-startkit": "FastAPI Startkit", "laravel": "Laravel Rust"}
CASES = {"json": "GET / (small JSON)", "params": "GET /items/{id}?name= (path and query parameters)",
         "echo": "POST /echo (1 KB JSON, parsed and returned)"}
NETWORK_GBPS = 6  # what the server's plan allows
MODES = {"one": "one core", "all": "all cores"}


def problems(r):
    """Why a run cannot be trusted."""
    found = [f"{r[k]} {k} errors" for k in ("connect", "read", "write", "status", "timeout") if r[k]]
    if r["generator_busy"] > 85 or r["client_cpu"] > 85:
        found.append("load generator was the limit")
    if r["server_gbps"] > 0.8 * NETWORK_GBPS:
        found.append(f"network almost full ({r['server_gbps']} Gbit/s)")
    if r["server_steal"] > 1 or r["client_steal"] > 1:
        found.append("CPU taken by other tenants")
    if r["kind"] == "latency" and r["rps"] < 0.97 * r["rate"]:
        found.append(f"only reached {r['rps']:,.0f} req/s")
    return found


def main():
    records = [json.loads(line) for line in open(sys.argv[1])]
    runs = [r for r in records if r["kind"] in ("throughput", "latency")]
    flagged = []
    for mode in MODES:
        for case in CASES:
            chosen = [r for r in runs if r["mode"] == mode and r["case"] == case]
            if not chosen:
                continue
            print(f"\n### {CASES[case]}, {MODES[mode]}\n")
            rate = next((r["rate"] for r in chosen if r["rate"]), None)
            at = f"at {rate:,} req/s" if rate else ""
            print("| Server | Max requests/s (range) | Cores used | CPU µs per request "
                  f"| Memory idle / under load (MiB) | p50 ms {at} | p99 ms | p99.9 ms |")
            print("|---|---|---|---|---|---|---|---|")
            for name in NAMES:
                fast = [r for r in chosen if r["contender"] == name and r["kind"] == "throughput"]
                slow = [r for r in chosen if r["contender"] == name and r["kind"] == "latency"]
                if not fast:
                    continue
                bad = [(r, problems(r)) for r in fast + slow if problems(r)]
                flagged += bad
                rps = [r["rps"] for r in fast]
                cells = [f"{statistics.median(rps):,.0f} ({min(rps):,.0f}-{max(rps):,.0f})",
                         f"{statistics.median(r['process_cores'] for r in fast):.1f}",
                         f"{statistics.median(r['cpu_us_per_request'] for r in fast):.1f}",
                         f"{statistics.median(r['memory_idle'] for r in fast):.0f} / "
                         f"{statistics.median(r['memory'] for r in fast):.0f}"]
                cells += [f"{statistics.median(r[k] for r in slow):.2f}" if slow else "-"
                          for k in ("p50", "p99", "p999")]
                print(f"| {NAMES[name]}{' ⚠' if bad else ''} | " + " | ".join(cells) + " |")
    print("\n### Runs with problems (⚠)\n")
    for r, why in flagged:
        print(f"- {r['case']}, {MODES[r['mode']]}, {NAMES[r['contender']]}, {r['kind']} run "
              f"{r['round'] + 1}: {', '.join(why)}")
    if not flagged:
        print("None.")
    print("\n### Setup\n")
    for r in records:
        if r["kind"] in ("machine", "versions"):
            print(f"{r.get('name', 'versions')}:\n\n```\n{r['details']}\n```\n")


if __name__ == "__main__":
    main()
