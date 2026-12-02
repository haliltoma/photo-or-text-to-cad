"""Send MCP tool calls through the real driver. Usage: mcp.py '<json list of [tool, args]>'"""
import json, subprocess, sys
ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])
S = sys.argv[1]
calls = json.loads(open(sys.argv[2]).read()) if len(sys.argv) > 2 else json.loads(sys.stdin.read())
p = subprocess.Popen([f"{ROOT}/core/.venv/bin/python", f"{ROOT}/app/tests/mcp-driver/driver.py", "--data-dir", f"{S}/data"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
assert json.loads(p.stdout.readline()).get("ready")
total = 0
for i, (tool, args) in enumerate(calls, 1):
    p.stdin.write(json.dumps({"id": i, "op": "call", "tool": tool, "args": args}) + "\n"); p.stdin.flush()
    r = json.loads(p.stdout.readline())
    text = r.get("text") or r.get("error") or ""
    total += len(text)
    print(f"--- {tool} {args.get('action')} [{len(text)} chars]{' ERROR' if r.get('is_error') or not r.get('ok') else ''}")
    print(text)
p.stdin.write(json.dumps({"id": 99, "op": "close"}) + "\n"); p.stdin.flush(); p.wait(timeout=20)
print(f"=== total text {total} chars")
