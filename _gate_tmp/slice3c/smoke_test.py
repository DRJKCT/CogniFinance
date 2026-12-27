"""Slice 3c lead smoke test: start llama-server with each config's exact argv and
send one non-thinking, JSON-mode chat request. Read-only w.r.t. the repo; writes
only under _gate_tmp/slice3c/ (server logs)."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
OUT = os.path.join(ROOT, "_gate_tmp", "slice3c")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http_json(url, payload=None, timeout=10):
    req = urllib.request.Request(url)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
        data = json.dumps(payload).encode("utf-8")
    else:
        data = None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, data=data, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def smoke(tag):
    cfg_path = os.path.join(r"C:\Users\Jeremy\AI\local_model", f"local_ai_{tag}.json")
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    weights = cfg["weights"]["path"]
    port = free_port()
    argv = [a.replace("{host}", "127.0.0.1").replace("{port}", str(port)).replace("{weights}", weights)
            for a in cfg["runtime"]["command"]]
    log = open(os.path.join(OUT, f"smoke_{tag}_server.log"), "wb")
    t0 = time.time()
    proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    print(f"[{tag}] started pid={proc.pid} port={port}")
    ready = None
    try:
        while time.time() - t0 < 120:
            if proc.poll() is not None:
                print(f"[{tag}] server exited early rc={proc.returncode}")
                break
            try:
                st, data = http_json(f"http://127.0.0.1:{port}/v1/models", timeout=2)
                if st == 200:
                    ready = time.time() - t0
                    print(f"[{tag}] ready in {ready:.1f}s models={[m.get('id') for m in data.get('data', [])]}")
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if ready is not None:
            payload = {
                "model": cfg["runtime"]["command"][cfg["runtime"]["command"].index("-a") + 1],
                "messages": [
                    {"role": "system", "content": "You reply with JSON only. No digits may appear in the reply."},
                    {"role": "user", "content": "Reply with the JSON object {\"status\":\"ok\"} and nothing else."},
                ],
                "temperature": 0,
                "max_tokens": 200,
                "stream": False,
                "response_format": {"type": "json_object"},
            }
            t1 = time.time()
            st, resp = http_json(f"http://127.0.0.1:{port}/v1/chat/completions", payload, timeout=180)
            dt = time.time() - t1
            msg = resp["choices"][0]["message"]
            print(f"[{tag}] chat HTTP {st} in {dt:.1f}s; content={msg.get('content')!r}; reasoning_content={'yes' if msg.get('reasoning_content') else 'no'}; usage={resp.get('usage')}")
        # who is listening (bind scope)
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        listen = [l.strip() for l in out.splitlines() if f":{port} " in l and "LISTENING" in l]
        print(f"[{tag}] listen sockets: {listen}")
    finally:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        except Exception:
            pass
        time.sleep(0.5)
        log.close()


if __name__ == "__main__":
    for tag in (sys.argv[1:] or ["4b"]):
        smoke(tag)
