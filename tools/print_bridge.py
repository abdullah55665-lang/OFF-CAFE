"""SALMA print bridge: runs on a small computer on the restaurant LAN (e.g. Raspberry Pi).

It asks SALMA for kitchen tickets and sends them to the kitchen printer over the
network (ESC/POS on TCP port 9100). It reports back only what really happened:
"sent_to_printer" when the printer accepted the bytes, or the error.

Setup:
  1. In SALMA: register a device of type "print_bridge" for the store (Settings > Devices)
     and approve it. Keep the device token it shows.
  2. On the bridge computer:
       python3 print_bridge.py --server https://salma.example.com --token <device token> \
           --printer 192.168.1.50
Arabic: many thermal printers cannot print Arabic text from ESC/POS without an
Arabic code page. The ticket has English lines for every item; use --arabic only
after testing that your printer prints the cp864 code page correctly.
"""
import argparse
import json
import socket
import sys
import time
import urllib.request

ESC_INIT = b"\x1b@"
CUT = b"\n\n\n\x1dV\x00"
BIG = b"\x1d!\x11"
NORMAL = b"\x1d!\x00"


def api(server: str, token: str, path: str, body: dict | None = None):
    req = urllib.request.Request(server.rstrip("/") + path, method="POST" if body is not None else "GET",
                                 headers={"X-Device-Token": token, "Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"null")


def _is_arabic(ch: str) -> bool:
    return 0x0600 <= ord(ch) <= 0x06FF or 0xFB50 <= ord(ch) <= 0xFEFF


def render(payload: str, arabic: bool) -> bytes:
    out = bytearray(ESC_INIT)
    for line in payload.splitlines():
        has_ar = any(_is_arabic(ch) for ch in line)
        if has_ar and not arabic:
            # Keep the Latin part (car plate, numbers, English names); drop Arabic letters.
            line = "".join(ch for ch in line if not _is_arabic(ch)).strip(" /")
            has_ar = False
            if not line.strip():
                continue
        data = line.encode("cp864", "replace") if has_ar else line.encode("ascii", "replace")
        if line.startswith("ORDER #"):
            out += BIG + data + b"\n" + NORMAL
        else:
            out += data + b"\n"
    out += CUT
    return bytes(out)


def send(printer: str, port: int, data: bytes) -> None:
    with socket.create_connection((printer, port), timeout=8) as s:
        s.sendall(data)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True)
    p.add_argument("--token", required=True)
    p.add_argument("--printer", required=True, help="printer IP address")
    p.add_argument("--port", type=int, default=9100)
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--arabic", action="store_true")
    a = p.parse_args()
    print("SALMA print bridge running", file=sys.stderr)
    while True:
        try:
            for job in api(a.server, a.token, "/api/print/jobs") or []:
                try:
                    send(a.printer, a.port, render(job["payload"], a.arabic))
                    api(a.server, a.token, f"/api/print/jobs/{job['id']}/ack", {"ok": True})
                except OSError as exc:
                    api(a.server, a.token, f"/api/print/jobs/{job['id']}/ack", {"ok": False, "error": str(exc)[:200]})
        except Exception as exc:  # network down: try again
            print("bridge error:", exc, file=sys.stderr)
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
