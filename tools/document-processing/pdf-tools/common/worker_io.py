"""Serve stateless PDF operations over the JobRunner's private JSON-lines pipe."""

from collections.abc import Callable
from contextlib import redirect_stdout
import json
import sys

from .protocol import Json
from .task_control import Cancelled

type Message = dict[str, Json]


def serve(run: Callable[[Message, Callable[[Message], None]], Message]) -> int:
    """Dispatch serial requests, preserving stdout exclusively for worker replies."""
    stream = sys.stdout

    def send(reply: Message) -> None:
        print(json.dumps(reply, ensure_ascii=True), file=stream, flush=True)

    for line in sys.stdin:
        try:
            with redirect_stdout(sys.stderr):
                reply: Message = run(json.loads(line), send)
        except Cancelled as exc:
            reply = {"kind": "cancelled", "message": str(exc)}
        except Exception as exc:
            reply = {"kind": "error", "message": str(exc)}
        send(reply)
    return 0
