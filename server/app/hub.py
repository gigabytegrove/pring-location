"""Live connections: browsers, phones and Home Assistant all listen on one WebSocket."""
import asyncio
import time
from dataclasses import dataclass, field


@dataclass(eq=False)
class Client:
    user_id: int | None
    kind: str
    token: str
    view: bool = False  # the map inside the phone app: gets positions, unlike the phone's own command socket
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    since: float = field(default_factory=time.monotonic)

    def end(self):
        """Whoever listens to the queue closes the connection. What was still in it comes again with the next one."""
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)


class Hub:
    def __init__(self):
        self.clients: set[Client] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def _put(self, targets, msg):
        for c in targets:
            if c.queue.full():  # a stalled client reconnects and gets full state again
                c.end()
            else:
                c.queue.put_nowait(msg)

    def viewers(self) -> set[int | None]:
        """Whose screens are open right now. None is Home Assistant."""
        return {c.user_id for c in self.clients.copy()}

    def show(self, viewer: int | None, msg: dict):
        """To one person's screens, already cut down to what they may see."""
        if self.loop:
            self.loop.call_soon_threadsafe(lambda: self._put([c for c in self.clients if c.user_id == viewer], msg))

    def send(self, msg: dict | None, *, user_id=None, kind=None, token=None):
        """Safe to call from any thread. No filters means everyone."""
        def go():
            self._put([c for c in self.clients
                       if (user_id is None or c.user_id == user_id)
                       and (kind is None or c.kind == kind)
                       and (token is None or c.token == token)], msg)
        if self.loop:
            self.loop.call_soon_threadsafe(go)
