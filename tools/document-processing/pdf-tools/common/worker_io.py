"""Serve stateless PDF operations over the JobRunner's private JSON-lines pipe."""

from collections.abc import Callable
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import tempfile

from .protocol import Json, REPLACE_SOURCE, source_identity
from .task_control import Cancelled, TaskControl

type Message = dict[str, Json]


def run_output(request: Message, run: Callable[[Message], Message],
               close_input: Callable[[], None] | None = None) -> Message:
    """Stage an explicitly confirmed source replacement and release cached readers before publishing."""
    if request.get("overwrite") != REPLACE_SOURCE:
        return run(request)
    source = Path(str(request["path"]))
    target = Path(str(request["output"])).resolve()
    identity = source_identity(source.stat())
    if not target.samefile(source):
        raise ValueError("The selected file changed. Choose the destination again.")
    with tempfile.TemporaryDirectory(prefix=".pdf-replace-", dir=target.parent) as directory:
        staged = Path(directory) / "result.pdf"
        reply = run({**request, "output": str(staged), "overwrite": False})
        if reply.get("kind") != "exported":
            return reply
        if close_input is not None:
            close_input()
        TaskControl.from_request(request).checkpoint()
        if source_identity(target.stat()) != identity:
            raise ValueError("The source changed during processing. Its replacement was cancelled.")
        staged.replace(target)
        key = "output" if "output" in reply else "path"
        return {**reply, key: request["output"], "source_replaced": target == source.resolve()}


def serve(run: Callable[[Message, Callable[[Message], None]], Message]) -> int:
    """Dispatch serial requests, preserving stdout exclusively for worker replies."""
    stream = sys.stdout

    def send(reply: Message) -> None:
        print(json.dumps(reply, ensure_ascii=True), file=stream, flush=True)

    for line in sys.stdin:
        try:
            with redirect_stdout(sys.stderr):
                reply: Message = run_output(json.loads(line), lambda request: run(request, send))
        except Cancelled as exc:
            reply = {"kind": "cancelled", "message": str(exc)}
        except Exception as exc:
            reply = {"kind": "error", "message": str(exc)}
        send(reply)
    return 0
