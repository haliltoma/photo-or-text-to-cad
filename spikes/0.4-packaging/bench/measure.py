#!/usr/bin/env python3
"""Startup-latency experiments. Usage: measure.py <treatment> [reps]

Each rep copies the package to a fresh, never-executed path, runs the export job once
(`first`), then 3 more times on the same copy (`warm`). Also counts syspolicyd
"GK performScan" log lines in the window of the first run (Gatekeeper scans).
Results are appended to bench/results.jsonl.
"""
import json, os, resource, shutil, subprocess, sys, tempfile, time, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
INT_ROOT = Path(os.environ.get("INT_ROOT", "/private/tmp/cadai-bench-int"))   # internal SSD
EXT_ROOT = HERE / "bench" / "tmp-ext"                                          # external volume
RESULTS = HERE / "bench" / "results.jsonl"


def cmd_for(kind: str, root: Path, extra):
    if kind == "pyi":
        return [str(root / "cadai-core"), *extra]
    return [str(root / "python/bin/python3.12"), "-m", "cadai_core_spike", *extra]


def run(cmd):
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True)
    w = time.time() - t
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    assert p.returncode == 0, p.stderr[-500:]
    return t, w, (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)


def scans(t0, t1):
    time.sleep(3)
    f = lambda t: datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
    out = subprocess.run(["/usr/bin/log", "show", "--start", f(t0 - 1), "--end", f(t1 + 3),
                          "--predicate", 'process == "syspolicyd"', "--style", "compact"],
                         capture_output=True, text=True).stdout
    return out.count("GK performScan")


def sign_all(root: Path):
    MAG = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}
    files = []
    for r, _, fs in os.walk(root):
        for f in fs:
            p = Path(r) / f
            if p.is_symlink():
                continue
            with open(p, "rb") as fh:
                if fh.read(4) in MAG:
                    files.append(p)
    for p in files:
        subprocess.run(["codesign", "--force", "-s", "-", str(p)], check=True, capture_output=True)
    return len(files)


def http(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def serve_probe(kind, root, preload):
    """time-to-/health, time-to-heavy_loaded, first and second POST /export."""
    cmd = cmd_for(kind, root, ["--serve"] + (["--preload"] if preload else []))
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    port = json.loads(p.stdout.readline())["port"]
    base = f"http://127.0.0.1:{port}"
    http(base + "/health")
    res = {"t_health": time.time() - t0}
    if preload:
        while not http(base + "/health")["heavy_loaded"]:
            time.sleep(0.2)
        res["t_heavy_loaded"] = time.time() - t0
    out = tempfile.mkdtemp(dir=INT_ROOT)
    t = time.time(); http(base + "/export", {"out": out}); res["export1"] = time.time() - t
    t = time.time(); http(base + "/export", {"out": out}); res["export2"] = time.time() - t
    p.terminate(); p.wait()
    return res


def main():
    treat = sys.argv[1]
    reps = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    kind = "pyi" if treat.startswith("pyi") else "emb"
    src = HERE / ("dist/cadai-core" if kind == "pyi" else "embedded")
    root_dir = EXT_ROOT if "_ext" in treat else INT_ROOT
    root_dir.mkdir(parents=True, exist_ok=True)
    INT_ROOT.mkdir(parents=True, exist_ok=True)

    if "_signed" in treat:       # sign once, copy many (what an installer would ship)
        prep = INT_ROOT / f"prep-{treat}"
        shutil.rmtree(prep, ignore_errors=True)
        shutil.copytree(src, prep, symlinks=True)
        print("signed", sign_all(prep), "files")
        src = prep
    if "_pyc" in treat:          # precompile bytecode before copying
        prep = INT_ROOT / f"prep-{treat}"
        shutil.rmtree(prep, ignore_errors=True)
        shutil.copytree(src, prep, symlinks=True)
        subprocess.run([str(prep / "python/bin/python3.12"), "-m", "compileall", "-q", "-j", "4", str(prep / "python/lib")], check=True)
        src = prep

    for i in range(reps):
        dst = root_dir / f"{treat}-{i}-{int(time.time())}"
        if treat.endswith("samepath"):
            dst = root_dir / "samepath-fixed"
            shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst, symlinks=True)
        rec = {"treatment": treat, "rep": i, "when": datetime.now().isoformat(timespec="seconds")}
        if "serve" in treat:
            rec.update(serve_probe(kind, dst, preload="preload" in treat))
        else:
            out = tempfile.mkdtemp(dir=INT_ROOT)
            t0, w, cpu = run(cmd_for(kind, dst, ["--out", out]))
            rec.update(first_s=round(w, 2), first_cpu_s=round(cpu, 2), scans=scans(t0, t0 + w))
            ws = [round(run(cmd_for(kind, dst, ["--out", out]))[1], 2) for _ in range(3)]
            rec["warm_s"] = ws
        print(json.dumps(rec), flush=True)
        with open(RESULTS, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if not treat.endswith("samepath"):
            shutil.rmtree(dst, ignore_errors=True)
    shutil.rmtree(INT_ROOT / f"prep-{treat}", ignore_errors=True)


main()
