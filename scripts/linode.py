#!/usr/bin/env python3
"""Rents the two benchmark machines on Linode, and deletes them.

  linode.py up XITO_REPOSITORY   rent, copy the files over and set up (costs money)
  linode.py run [OPTIONS]        start the benchmark on the load machine (options: see run.py)
  linode.py status               show its progress
  linode.py fetch FILE           copy the raw results here
  linode.py down                 delete everything that "up" created

Needs an API token in LINODE_TOKEN, with read and write access to Linodes and Firewalls.
Linode charges until the machines are deleted, even if they are switched off.
"""
import json
import os
import pathlib
import secrets
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATE = ROOT / "build" / "linode"
KEY = STATE / "key"
NAME = "http-benchmark"
REGION = os.environ.get("REGION", "us-ord")
TYPES = {"server": "g7-dedicated-16-8", "client": "g7-dedicated-32-16"}
PRIVATE = {"server": "10.0.0.1", "client": "10.0.0.2"}


def api(method, path, body=None):
    request = urllib.request.Request(
        "https://api.linode.com/v4" + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + os.environ["LINODE_TOKEN"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode()}") from None


def remember(name, value):
    """Notes what was created right away, so that "down" can always delete it."""
    (STATE / name).write_text(str(value))
    return value


def recall(name):
    file = STATE / name
    return file.read_text() if file.exists() else None


def ssh(role, command, **options):
    return subprocess.run(
        ["ssh", "-i", KEY, "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
         "-o", f"UserKnownHostsFile={STATE}/known_hosts", "-o", "ServerAliveInterval=30",
         f"root@{recall(role + '-ip')}", command], **options)


def create(role, firewall, group):
    machine = api("POST", "/linode/instances", {
        "label": f"{NAME}-{role}", "region": REGION, "type": TYPES[role],
        "image": "linode/ubuntu24.04", "root_pass": secrets.token_urlsafe(32),
        "authorized_keys": [(STATE / "key.pub").read_text().strip()],
        "firewall_id": firewall, "placement_group": {"id": group},
        "interface_generation": "legacy_config",
        "interfaces": [{"purpose": "public"},
                       {"purpose": "vlan", "label": NAME, "ipam_address": PRIVATE[role] + "/24"}]})
    remember(role, machine["id"])
    remember(role + "-ip", machine["ipv4"][0])


def prepare(role, xito):
    for _ in range(100):
        if ssh(role, "true", capture_output=True).returncode == 0:
            break
        time.sleep(3)
    files = subprocess.run(["tar", "czf", "-", "--no-xattrs", "apps", "scripts"], cwd=ROOT,
                           check=True, capture_output=True, env={**os.environ, "COPYFILE_DISABLE": "1"})
    ssh(role, "mkdir -p web/build/xito && tar xzf - -C web", input=files.stdout, check=True)
    if role == "server":
        files = subprocess.run(["git", "-C", xito, "archive", "HEAD"], check=True, capture_output=True)
        ssh(role, "tar xf - -C web/build/xito", input=files.stdout, check=True)
    else:  # the load machine starts and stops the servers over SSH
        ssh(role, "umask 077; cat >.ssh/bench", input=KEY.read_bytes(), check=True)
    with open(ROOT / "build" / f"setup-{role}.log", "w") as log:
        ssh(role, f"web/scripts/setup.sh {role}", stdout=log, stderr=log, check=True)
    print(role, "ready", flush=True)


def up(xito):
    if STATE.exists():
        sys.exit(f"{STATE} exists: run 'linode.py down' first")
    STATE.mkdir(parents=True)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", NAME, "-f", KEY], check=True)
    with urllib.request.urlopen("https://checkip.amazonaws.com", timeout=20) as response:
        here = response.read().decode().strip()
    # Only this computer can connect. The rules do not apply to the private network.
    firewall = remember("firewall", api("POST", "/networking/firewalls", {
        "label": NAME, "rules": {
            "inbound_policy": "DROP", "outbound_policy": "ACCEPT", "outbound": [],
            "inbound": [{"label": "ssh", "action": "ACCEPT", "protocol": "TCP", "ports": "22",
                         "addresses": {"ipv4": [here + "/32"]}}]}})["id"])
    # Two different physical hosts, so that the machines do not share a CPU.
    group = remember("group", api("POST", "/placement/groups", {
        "label": NAME, "region": REGION, "placement_group_type": "anti_affinity:local",
        "placement_group_policy": "strict"})["id"])
    for role in TYPES:
        create(role, firewall, group)
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda role: prepare(role, xito), TYPES))


def run(*options):
    server = "ssh -i /root/.ssh/bench -o StrictHostKeyChecking=accept-new root@" + PRIVATE["server"]
    command = shlex.join(["python3", "scripts/run.py", "--server", server, "--target",
                          PRIVATE["server"], "--out", "results.jsonl", *options])
    ssh("client", f"cd web && {{ nohup {command} >run.log 2>&1 </dev/null & }} >/dev/null 2>&1", check=True)


def status():
    ssh("client", "tail -5 web/run.log", check=True)


def fetch(file):
    with open(file, "wb") as out:
        ssh("client", "cat web/results.jsonl", stdout=out, check=True)


def down():
    for name, path in (("server", "/linode/instances/"), ("client", "/linode/instances/"),
                       ("group", "/placement/groups/"), ("firewall", "/networking/firewalls/")):
        if recall(name) is None:
            continue
        for attempt in range(20):  # the group is busy until its machines are gone
            try:
                api("DELETE", path + recall(name))
                break
            except RuntimeError as e:
                if ": 404 " in str(e):
                    break
                if attempt == 19:
                    raise
                time.sleep(5)
        (STATE / name).unlink()
        print("deleted", name)
    for file in STATE.iterdir():
        file.unlink()
    STATE.rmdir()


COMMANDS = {"up": up, "run": run, "status": status, "fetch": fetch, "down": down}
if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](*sys.argv[2:])
