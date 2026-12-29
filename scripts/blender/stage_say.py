"""Say something to the live stage: run Python inside the open Blender through the MCP for Blender addon's own
socket, and print what it printed. The same door the `blender` MCP server uses, for when no connector is loaded in the
session or the loaded one does not answer.

  python scripts/blender/stage_say.py -c "import stage_lib as S, json; print(json.dumps(S.status()))"
  python scripts/blender/stage_say.py <file.py> [--port 9877] [--timeout 300]

The addon returns the code's stdout, so print what you want back (json.dumps of a verb's result).
Exit codes: 0 ran, 1 the code raised (type, message and traceback printed), 2 Blender did not answer.
"""
import argparse
import json
import socket
import sys


MOST = 64 << 20  # bytes of an answer


def main(argv):
    ap = argparse.ArgumentParser(prog="stage_say.py")
    ap.add_argument("file", nargs="?")
    ap.add_argument("-c", dest="code")
    ap.add_argument("--port", type=int, default=9877)
    ap.add_argument("--timeout", type=float, default=300.0)
    a = ap.parse_args(argv)
    if bool(a.file) == bool(a.code):
        ap.error("give a .py file or -c \"code\" (one of them)")
    code = a.code if a.code else open(a.file, encoding="utf-8").read()
    try:
        with socket.create_connection(("127.0.0.1", a.port), timeout=5) as s:
            s.settimeout(a.timeout)
            s.sendall(json.dumps({"type": "execute_code", "params": {"code": code}}).encode("utf-8"))
            buf, doc = b"", None
            while doc is None:
                chunk = s.recv(1 << 20)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > MOST:
                    print(f"STAGE SAY: the answer is over {MOST >> 20} MB; print less")
                    return 2
                try:
                    doc = json.loads(buf.decode("utf-8"))
                except ValueError:
                    continue
    except OSError as e:
        print(f"STAGE SAY: Blender did not answer on 127.0.0.1:{a.port} ({e}). Is the stage open "
              "(scripts/blender/stage_open.py) and the MCP for Blender addon running on that port?")
        return 2
    if doc is None:
        print("STAGE SAY: the connection closed before a complete answer")
        return 2
    if doc.get("status") == "success":
        sys.stdout.write(doc.get("result", {}).get("result", ""))
        return 0
    msg = doc.get("message", "")
    try:
        d = json.loads(msg)
        print(f"STAGE SAY: {d['exception_type']}: {d['message']}\n{d['traceback']}")
    except (ValueError, KeyError):
        print(f"STAGE SAY: {msg}")
    return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
