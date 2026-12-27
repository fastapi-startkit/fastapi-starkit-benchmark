"""Measures every contender and writes raw results, one JSON object per line.

The server and client are reached through command prefixes, such as
--server "ssh ubuntu@10.0.0.5" or --server "docker exec bench-server". An empty
prefix means this machine. See README.md.
"""
import argparse
import json
import pathlib
import random
import shlex
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

CONTENDERS = ["xito", "axum", "starlette-uvicorn", "starlette-granian", "fastapi",
              "fastapi-startkit", "laravel"]
MODES = ["one", "all"]
PORT = 8000
BODY = json.dumps({
    "id": 7, "name": "Ada Lovelace", "email": "ada@example.com", "active": True, "manager": None,
    "tags": ["math", "engines", "poetry"],
    "address": {"street": "12 St James's Square", "city": "London", "country": "UK"},
    "orders": [{"id": i, "title": f"Order number {i}", "quantity": i * 3, "paid": i % 2 == 0}
               for i in range(12)],
    "notes": "x" * 60,
}, separators=(",", ":"))
CONNECTIONS = 256
CASES = {  # name: (path, body)
    "json": ("/", None),
    "params": ("/items/7?name=Ada", None),
    "echo": ("/echo", BODY),
}
ANSWERS = {"json": {"hello": "world"}, "params": {"id": 7, "name": "Ada"},
           "echo": json.loads(BODY)}
# What each machine reports before and after a run.
PROBE = "head -1 /proc/stat; tail -n +3 /proc/net/dev"


class Machine:
    def __init__(self, prefix, directory):
        self.prefix = shlex.split(prefix)
        self.directory = directory

    def run(self, script, timeout=300):
        script = f"cd {shlex.quote(self.directory)} && {script}"
        if self.prefix and self.prefix[0] == "ssh":  # ssh joins its arguments with spaces
            command = self.prefix + [f"bash -c {shlex.quote(script)}"]
        else:
            command = self.prefix + ["bash", "-c", script]
        r = subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        if r.returncode:
            raise RuntimeError(f"{script}\n{r.stdout}{r.stderr}")
        return r.stdout

    def probe(self):
        """Returns total, idle and stolen CPU time, then bytes received and sent."""
        lines = self.run(PROBE).splitlines()
        cpu = [int(x) for x in lines[0].split()[1:9]]
        cards = [line.split(":")[1].split() for line in lines[1:] if not line.strip().startswith("lo:")]
        return (sum(cpu), cpu[3] + cpu[4], cpu[7],
                sum(int(c[0]) for c in cards), sum(int(c[8]) for c in cards))


def percent(part, whole):
    return round(100 * part / whole, 1) if whole else 0.0


class Bench:
    def __init__(self, args):
        self.args = args
        self.server = Machine(args.server, args.directory)
        self.client = Machine(args.client, args.directory)
        self.cores = {"server": int(self.server.run("nproc")), "client": int(self.client.run("nproc"))}
        self.out = open(args.out, "a")
        self.pool = ThreadPoolExecutor()

    def write(self, **record):
        self.out.write(json.dumps(record) + "\n")
        self.out.flush()

    def start(self, contender, mode, case):
        """Starts a server and checks that it answers correctly."""
        path, body = CASES[case]
        self.server.run(f"scripts/server.sh start {contender} {mode}")
        post = f"-H 'content-type: application/json' -d {shlex.quote(body)}" if body else ""
        fetch = f"curl -s -m 5 -i {post} {shlex.quote(self.url(path))}"
        for _ in range(150):
            try:
                answer = self.client.run(fetch).replace("\r", "")
                break
            except RuntimeError:
                time.sleep(0.2)
        else:
            raise RuntimeError(f"{contender} did not start: " + self.server.run("cat build/bench.log"))
        head, _, content = answer.partition("\n\n")
        assert " 200 " in head.splitlines()[0], f"{contender} {case}: {answer}"
        assert json.loads(content) == ANSWERS[case], f"{contender} {case}: {answer}"
        time.sleep(1)  # let the other workers finish starting

    def usage(self):
        """Returns the server's memory in MiB and the CPU seconds it has used."""
        memory, cpu = self.server.run("scripts/server.sh usage").split()
        return round(int(memory) / 1024, 1), int(cpu) / 100

    def usage_later(self, seconds):
        time.sleep(seconds)
        return self.usage()

    def url(self, path):
        return f"http://{self.args.target}:{PORT}{path}"

    def load(self, case, seconds, rate=None):
        path, body = CASES[case]
        threads = max(1, self.cores["client"] * 3 // 4)
        tool = "build/wrk2/wrk" if rate else "build/wrk/wrk"
        command = (f"{tool} -t{threads} -c{CONNECTIONS} -d{seconds}s --timeout 5s -s scripts/wrk/load.lua "
                   + (f"-R{rate} " if rate else "") + shlex.quote(self.url(path)))
        if body:
            command = f"BENCH_BODY={shlex.quote(body)} {command}"
        before = self.server.probe(), self.client.probe()
        used_before = self.usage()[1]
        halfway = self.pool.submit(self.usage_later, seconds / 2)
        output = self.client.run(f"ulimit -n 65535; TIMEFORMAT='CPU %U %S'; {{ time {command}; }} 2>&1",
                                 timeout=seconds + 120)
        used_after = self.usage()[1]
        after = self.server.probe(), self.client.probe()
        result = json.loads(next(x[7:] for x in output.splitlines() if x.startswith("RESULT ")))
        used = sum(map(float, next(x[4:] for x in output.splitlines() if x.startswith("CPU ")).split()))
        for name, a, b in zip(("server", "client"), before, after):
            total = b[0] - a[0]
            result[f"{name}_cpu"] = percent(total - (b[1] - a[1]), total)
            result[f"{name}_cores"] = round(result[f"{name}_cpu"] * self.cores[name] / 100, 2)
            result[f"{name}_steal"] = percent(b[2] - a[2], total)
            sent, received = (8 * (b[i] - a[i]) / result["seconds"] / 1e9 for i in (4, 3))
            result[f"{name}_gbps"] = round(max(sent, received), 2)
        result["generator_busy"] = percent(used, threads * result["seconds"])
        result["rps"] = result["requests"] / result["seconds"]
        result["memory"] = halfway.result()[0]
        result["process_cores"] = round((used_after - used_before) / result["seconds"], 2)
        result["cpu_us_per_request"] = round(1e6 * (used_after - used_before) / max(1, result["requests"]), 2)
        return result

    def measure(self, kind, round_, contender, mode, case, rate=None):
        args = self.args
        self.start(contender, mode, case)
        try:
            idle = self.usage()[0]
            # At a fixed rate the warm-up must not overload the server.
            self.load(case, args.warmup, rate)
            result = self.load(case, args.latency_seconds if rate else args.seconds, rate)
        finally:
            self.server.run("scripts/server.sh stop")
        self.write(kind=kind, round=round_, contender=contender, mode=mode, case=case,
                   rate=rate, memory_idle=idle, **result)
        return result

    def describe(self):
        for name, machine in (("server", self.server), ("client", self.client)):
            self.write(kind="machine", name=name, details=machine.run(
                "uname -srm; . /etc/os-release; echo $PRETTY_NAME; nproc; lscpu | grep 'Model name';"
                "grep MemTotal /proc/meminfo; sysctl net.core.somaxconn net.ipv4.tcp_congestion_control").strip())
        self.write(kind="versions", details=self.server.run(
            "build/xito/.codon/bin/codon --version; build/venv/starlette/bin/python --version; "
            "for app in starlette fastapi fastapi-startkit; do echo \"$app:\"; "
            "build/uv/uv pip freeze --python build/venv/$app/bin/python"
            " | grep -E '^(fastapi|fastapi-startkit|granian|pydantic|starlette|uvicorn|uvloop|httptools)=='; done; "
            "grep -A1 'name = \"laravel-rust\"' apps/laravel/Cargo.lock; "
            "RUSTUP_HOME=build/rustup build/cargo/bin/rustc --version; "
            "grep -A1 -E 'name = \"(axum|hyper|tokio)\"' apps/axum/Cargo.lock").strip())
        self.write(kind="settings", **{k: v for k, v in vars(self.args).items()
                                       if k not in ("server", "client", "target")})

    def all(self):
        args = self.args
        self.describe()
        combinations = [(c, m, k) for k in args.cases for m in args.modes for c in args.contenders]
        begin = time.time()
        best = {}
        total = len(combinations) * (args.rounds + args.latency_rounds)
        count = 0
        for round_ in range(args.rounds):
            random.shuffle(combinations)
            for contender, mode, case in combinations:
                r = self.measure("throughput", round_, contender, mode, case)
                best.setdefault((contender, mode, case), []).append(r["rps"])
                count += 1
                print(f"[{count}/{total} {time.time() - begin:.0f}s] {case} {mode} {contender}: "
                      f"{r['rps']:,.0f} req/s, {r['process_cores']} cores, {r['memory']} MB, generator "
                      f"{r['generator_busy']}%", flush=True)
        # The same load for everyone: 70% of what the slowest contender can take.
        rates = {(mode, case): int(0.7 * min(statistics.median(best[c, mode, case])
                                             for c in args.contenders))
                 for mode in args.modes for case in args.cases}
        for round_ in range(args.latency_rounds):
            random.shuffle(combinations)
            for contender, mode, case in combinations:
                r = self.measure("latency", round_, contender, mode, case, rates[mode, case])
                count += 1
                print(f"[{count}/{total} {time.time() - begin:.0f}s] {case} {mode} {contender} at "
                      f"{rates[mode, case]:,}/s: p50 {r['p50']} p99 {r['p99']} p99.9 {r['p999']} ms",
                      flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server", required=True)
    p.add_argument("--client", default="")
    p.add_argument("--target", required=True, help="the server's address, as the client sees it")
    p.add_argument("--directory", default=str(pathlib.Path(__file__).resolve().parent.parent))
    p.add_argument("--out", required=True)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--seconds", type=int, default=10)
    p.add_argument("--latency-rounds", type=int, default=2)
    # wrk2 spends the first 10 seconds calibrating and does not count them.
    p.add_argument("--latency-seconds", type=int, default=20)
    p.add_argument("--warmup", type=int, default=3)
    p.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    p.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    p.add_argument("--contenders", nargs="+", choices=CONTENDERS, default=CONTENDERS)
    args = p.parse_args()
    if pathlib.Path(args.out).exists():
        sys.exit(f"{args.out} already exists")
    Bench(args).all()


if __name__ == "__main__":
    main()
