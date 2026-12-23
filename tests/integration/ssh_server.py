"""A minimal SSH server (paramiko) that only does what an SSH tunnel needs: log in and forward TCP.

Accepts one user by password and/or public key and opens direct-tcpip channels to whatever the
client asks for (sshtunnel's local port forwarding). Pure Python, so it runs anywhere the tests do.
"""

import contextlib
import select
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import paramiko

ACCEPT_TIMEOUT_SECONDS = 0.2
CHUNK = 32 * 1024
HOST_KEY_BITS = 2048
USERNAME = "reedis"
PASSWORD = "ssh-secret"
KEY_PASSPHRASE = "key-secret"


@dataclass(frozen=True)
class SshServer:
    port: int
    username: str
    password: str
    key_file: Path  # client private key the server accepts, encrypted with key_passphrase
    key_passphrase: str
    forwards: list  # (host, port) of every forwarded connection, to assert the tunnel was used


class _Auth(paramiko.ServerInterface):
    def __init__(self, server: SshServer, allowed_key: paramiko.PKey, destinations: dict):
        self._server = server
        self._allowed_key = allowed_key
        self._destinations = destinations

    def get_allowed_auths(self, username):
        return "password,publickey"

    def check_auth_password(self, username, password):
        ok = (username, password) == (self._server.username, self._server.password)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        ok = username == self._server.username and key.get_base64() == self._allowed_key.get_base64()
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED  # no shells

    def check_channel_direct_tcpip_request(self, chanid, origin, destination):
        self._destinations[chanid] = destination
        return paramiko.OPEN_SUCCEEDED


def _pump(channel: paramiko.Channel, target: socket.socket) -> None:
    """Copy bytes both ways until either side closes."""
    try:
        while True:
            readable, _, _ = select.select([channel, target], [], [])
            for source, sink in ((channel, target), (target, channel)):
                if source in readable:
                    data = source.recv(CHUNK)
                    if not data:
                        return
                    sink.sendall(data)
    except OSError, EOFError:
        return
    finally:
        target.close()
        with contextlib.suppress(EOFError, OSError):  # the client may already have dropped the transport
            channel.close()


def _serve_client(client: socket.socket, host_key, server: SshServer, allowed_key, stop: threading.Event) -> None:
    transport = paramiko.Transport(client)
    transport.add_server_key(host_key)
    destinations: dict = {}
    try:
        transport.start_server(server=_Auth(server, allowed_key, destinations))
    except paramiko.SSHException, EOFError, OSError:
        return  # failed handshake or login
    while transport.is_active() and not stop.is_set():
        channel = transport.accept(ACCEPT_TIMEOUT_SECONDS)
        if channel is None:
            continue
        host, port = destinations.pop(channel.get_id())
        server.forwards.append((host, port))
        try:
            target = socket.create_connection((host, port))
        except OSError:
            channel.close()
            continue
        threading.Thread(target=_pump, args=(channel, target), daemon=True).start()
    transport.close()


@contextmanager
def ssh_server(workdir: Path) -> Iterator[SshServer]:
    host_key = paramiko.RSAKey.generate(HOST_KEY_BITS)
    client_key = paramiko.RSAKey.generate(HOST_KEY_BITS)
    key_file = workdir / "id_rsa"
    client_key.write_private_key_file(str(key_file), password=KEY_PASSPHRASE)

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(ACCEPT_TIMEOUT_SECONDS)
    server = SshServer(listener.getsockname()[1], USERNAME, PASSWORD, key_file, KEY_PASSPHRASE, [])
    stop = threading.Event()

    def accept_loop():
        while not stop.is_set():
            try:
                client, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            args = (client, host_key, server, client_key, stop)
            threading.Thread(target=_serve_client, args=args, daemon=True).start()

    acceptor = threading.Thread(target=accept_loop, daemon=True)
    acceptor.start()
    try:
        yield server
    finally:
        stop.set()
        acceptor.join()
        listener.close()
