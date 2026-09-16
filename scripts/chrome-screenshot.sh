#!/usr/bin/env bash
# Take a viewport screenshot via chrome-mcp CDP on amvara2.
# Usage: chrome-screenshot.sh <url> <output.png>
# Hard limits: reuse existing page target; close extras after.
set -euo pipefail

URL="${1:?url required}"
OUT="${2:?output png path required}"
SSH_HOST="${CHROME_MCP_SSH:-amvara2}"
REMOTE_PROJECT="${CHROME_MCP_REMOTE:-/home/amvara/projects/chrome-mcp}"

if [[ "${OUT}" != *.png && "${OUT}" != *.PNG ]]; then
  echo "output must end in .png" >&2
  exit 2
fi

mkdir -p "$(dirname "$OUT")"
ABS_OUT="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"
REMOTE_TMP="/tmp/maestro-chrome-shot-$$.png"

# Ensure CDP is up (start only if status fails and start exists).
ssh -o BatchMode=yes -o ConnectTimeout=15 "$SSH_HOST" \
  "cd '$REMOTE_PROJECT' && ./scripts/status.sh >/dev/null || ./scripts/start.sh" >/dev/null

ssh -o BatchMode=yes -o ConnectTimeout=15 "$SSH_HOST" python3 - "$URL" "$REMOTE_TMP" <<'PY'
import base64, json, sys, time, urllib.request
import websocket

url, out_path = sys.argv[1], sys.argv[2]

def http_json(path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:9222{path}", method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw.strip() else {}

pages = [p for p in http_json("/json/list") if p.get("type") == "page"]
if not pages:
    # create one tab
    created = http_json(f"/json/new?{url}", method="PUT")
    if not created:
        created = http_json(f"/json/new?{url}")
    pages = [created]
    time.sleep(0.5)
    pages = [p for p in http_json("/json/list") if p.get("type") == "page"] or [created]

target = pages[0]
ws_url = target.get("webSocketDebuggerUrl")
if not ws_url:
    raise SystemExit("no webSocketDebuggerUrl for page target")

ws = websocket.create_connection(ws_url, timeout=60)
msg_id = 0

def call(method, params=None, wait=True):
    global msg_id
    msg_id += 1
    payload = {"id": msg_id, "method": method}
    if params is not None:
        payload["params"] = params
    ws.send(json.dumps(payload))
    if not wait:
        return {}
    while True:
        raw = ws.recv()
        data = json.loads(raw)
        if data.get("id") == msg_id:
            if "error" in data:
                raise RuntimeError(f"{method}: {data['error']}")
            return data.get("result") or {}

call("Page.enable")
call("Page.navigate", {"url": url})
# wait for load event (poll readyState)
deadline = time.time() + 25
while time.time() < deadline:
    result = call("Runtime.evaluate", {"expression": "document.readyState", "returnByValue": True})
    state = ((result.get("result") or {}).get("value")) or ""
    if state == "complete":
        break
    time.sleep(0.4)
time.sleep(0.8)
shot = call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
data = shot.get("data")
if not data:
    raise SystemExit("empty screenshot")
with open(out_path, "wb") as fp:
    fp.write(base64.b64decode(data))
ws.close()
print(out_path)
PY

scp -o BatchMode=yes -o ConnectTimeout=15 "${SSH_HOST}:${REMOTE_TMP}" "$ABS_OUT" >/dev/null
ssh -o BatchMode=yes -o ConnectTimeout=15 "$SSH_HOST" \
  "rm -f '$REMOTE_TMP'; cd '$REMOTE_PROJECT' && ./scripts/close-extra-tabs.sh >/dev/null 2>&1 || true"
echo "$ABS_OUT"
