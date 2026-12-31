"""State shared by the main window's panels: open sessions, the selected connection and db, background tasks."""

from redis import Redis

from core.redis_handler import ConnectedServer, RedisSession
from window.task_runner import TaskRunner

# Pages of ui.stackedContents.
STACK_INFO, STACK_STRING, STACK_TABLE = 0, 1, 2
# TaskRunner channels: a newer request on a channel makes older results stale.
CHANNEL_CONNECT, CHANNEL_COUNTS = "connect", "counts"
CHANNEL_KEYS, CHANNEL_FIND, CHANNEL_CONTENT = "keys", "find", "content"


class Workspace:
    def __init__(self, tasks: TaskRunner):
        self.tasks = tasks
        # connection id -> open session; every session here must be closed exactly once.
        self.sessions: dict[int, RedisSession] = {}
        # connection id -> INFO / db count fetched at connect time.
        self.servers: dict[int, ConnectedServer] = {}
        self.connection_id: int | None = None  # the connection whose data the panels show
        self.db = 0

    def add_server(self, connection_id: int, server: ConnectedServer) -> None:
        self.sessions[connection_id] = server.session
        self.servers[connection_id] = server

    def current_server(self) -> ConnectedServer | None:
        return self.servers.get(self.connection_id)

    def current_redis(self) -> Redis | None:
        """Client bound to the selected db (never SELECT: it only switches one pooled connection)."""
        session = self.sessions.get(self.connection_id)
        return session.client_for_db(self.db) if session else None

    @property
    def read_only(self) -> bool:
        """Whether the connection the panels show refuses writes."""
        session = self.sessions.get(self.connection_id)
        return session is not None and session.read_only

    def close_session(self, connection_id: int | None) -> None:
        self.servers.pop(connection_id, None)
        session = self.sessions.pop(connection_id, None)
        if session is not None:
            session.close()

    def close_all(self) -> None:
        self.tasks.cancel_all()  # late results must not touch closed sessions or a closed window
        for connection_id in list(self.sessions):
            self.close_session(connection_id)
        self.connection_id = None
