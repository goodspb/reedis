"""Redis clients for read-only connections: anything but a known read is refused before it is sent."""

import redis
from redis.cluster import RedisCluster

# An allowlist, so a write we did not think of (scripts, module commands, new Redis versions) is refused
# too. Names as redis-py passes them to execute_command. Reading with a new command? Add it here.
READ_COMMANDS = frozenset(
    {
        "COMMAND",  # RedisCluster fetches the command table when it connects
        "CONFIG GET",
        "GET",
        "HSCAN",
        "INFO",
        "LINDEX",
        "LRANGE",
        "PING",
        "SCAN",
        "SSCAN",
        "TTL",
        "TYPE",
        "XRANGE",
        "ZSCAN",
    }
)


class ReadOnlyError(Exception):
    """A command was refused because the connection is read-only; nothing was sent to Redis."""

    def __init__(self, command: str):
        super().__init__(f"This connection is read-only: {command} was not sent, nothing was changed.")


class ReadOnlyMixin:
    """Put before a redis-py client class: its command methods all go through execute_command or pipeline."""

    def execute_command(self, *args, **options):
        command = str(args[0]).upper() if args else ""
        if command not in READ_COMMANDS:
            raise ReadOnlyError(command)
        return super().execute_command(*args, **options)

    def pipeline(self, *args, **kwargs):
        # A pipeline sends its commands itself, past execute_command above; Reedis only writes with them.
        raise ReadOnlyError("PIPELINE")


class ReadOnlyRedis(ReadOnlyMixin, redis.Redis):
    pass


class ReadOnlyRedisCluster(ReadOnlyMixin, RedisCluster):
    pass
