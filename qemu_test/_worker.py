"""Serve one disposable guest on the Linux engine until the controller closes stdin."""

import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from .dockur import windows_guest


def main():
    control = Path(sys.argv[1]).resolve(strict=True)
    shared = control.parent
    spec = json.loads((control / "request.json").read_text())
    work = shared / spec["work"]
    output = sys.stdout

    def reply(**fields):
        print(json.dumps(fields), file=output, flush=True)

    with (
        redirect_stdout(sys.stderr),
        windows_guest(
            shared / spec["base"], shared, Path(spec["cache"]).expanduser(), work
        ) as guest,
    ):
        reply(ready=True)
        for line in sys.stdin:
            request = json.loads(line)
            try:
                op = request["op"]
                if op == "upload":
                    guest.upload(control / "payload", request["dest"])
                    value = None
                elif op == "execute":
                    value = guest.execute(
                        request["path"],
                        *request["args"],
                        timeout=request["timeout"],
                    )
                elif op == "info":
                    value = guest.call("guest-info")
                else:
                    raise ValueError(f"unknown operation {op!r}")
                reply(value=value)
            except (OSError, EOFError, ValueError, RuntimeError) as exc:
                reply(error=str(exc))


if __name__ == "__main__":
    main()
