# HTTP framework benchmark

Compares plain HTTP speed: no database, no templates, no TLS. The setup follows [Laravel's 2026 benchmark](https://github.com/laravel/laravel-framework-benchmarking-2026): one folder per app, the same API in each, and a separate machine that generates the load.

| App | Server |
|---|---|
| [Xito](apps/xito/app.codon) | its own, compiled with Codon |
| [Axum](apps/axum/src/main.rs) | Hyper on Tokio, compiled with Rust |
| [Laravel Rust](apps/laravel/src/main.rs) | Hyper on Tokio, compiled with Rust |
| [Starlette](apps/starlette/app.py) | Uvicorn (uvloop, httptools) |
| [Starlette](apps/starlette/app.py) | Granian (uvloop) |
| [FastAPI](apps/fastapi/app.py) | Uvicorn (uvloop, httptools) |
| [FastAPI Startkit](apps/fastapi-startkit/app.py) | Uvicorn (uvloop, httptools) |

Each app has three endpoints:

| Endpoint | Answer |
|---|---|
| `GET /` | `{"hello":"world"}` |
| `GET /items/7?name=Ada` | `{"id":7,"name":"Ada"}` |
| `POST /echo` | the 1 KB JSON body, parsed and written again |

## How it measures

- **Two machines** in the same Linode data center, on different physical hosts, connected by a private network. The server has 8 dedicated CPU cores (vCPUs) and the load generator has 16.
- **Two sizes:** one CPU core, and all cores with one worker or thread per core.
- **Maximum throughput:** `wrk` with 256 connections, three runs of 10 seconds. The report shows the median and the range.
- **Latency:** `wrk2` sends every server the same fixed number of requests per second, two runs of 20 seconds. The rate is 70% of what the slowest server can handle, so no server is overloaded.
- **Memory and CPU:** memory when idle and halfway through the load, and CPU time per request. Both cover all processes of the server.
- Each round is in a new random order. Every run starts a fresh server, checks its answer and warms it up for 3 seconds.
- The report marks a run with ⚠ if requests failed, the load generator was too busy, the network was almost full, another customer's machine took CPU time or the fixed rate was missed.

## Run it

Rent the machines on Linode and run everything. You need an API token with read and write access to Linodes and Firewalls, and a local copy of the Xito repository. **This costs money until you run `down`**, even if the machines are switched off.

```bash
export LINODE_TOKEN=...
scripts/linode.py up ../xito
scripts/linode.py run
scripts/linode.py status
mkdir -p results
scripts/linode.py fetch results/linode.jsonl
scripts/linode.py down
python3 scripts/report.py results/linode.jsonl
```

To use two Ubuntu 24.04 machines of your own, copy this repository to both. Copy Xito to `build/xito` on the server. Then run `scripts/setup.sh server` on one, `scripts/setup.sh client` on the other, and [scripts/run.py](scripts/run.py) on the client.

## Try one server with k6

[scripts/k6/load.js](scripts/k6/load.js) is a gentle load test for a single running server. It calls all three endpoints and checks every answer:

```bash
k6 run -e URL=http://127.0.0.1:8000 -e RATE=500 -e DURATION=30s scripts/k6/load.js
```

The comparison uses `wrk` and `wrk2` instead, because k6 needs much more CPU per request and could reach its own limit before the fastest servers do.

## Limits

- Each framework keeps its default middleware, so some do more work per request. For example, Laravel Rust and FastAPI Startkit add a request ID, and Laravel Rust also trims the text it receives and adds security headers.

- The results are for one type of x86_64 machine. Others can rank differently.
- The handlers do almost no work. In a real app, your own code and database usually take most of the time, so the difference between frameworks is smaller.
- With one core, only the server process is held to that core. The system can handle network traffic on the others.
