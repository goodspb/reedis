"""Real Redis deployments for integration tests: TLS, Sentinel and Cluster, run as local processes.

Needs ``redis-server`` (built with TLS) and ``redis-cli`` on PATH. Everything lives in a temp dir
and is stopped when the fixture ends.
"""

import datetime
import ipaddress
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import redis
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

STARTUP_TIMEOUT_SECONDS = 15
POLL_SECONDS = 0.05
NODE_PASSWORD = "node-secret"
MASTER_NAME = "reedis-master"
CLUSTER_SIZE = 3


def binaries_available() -> bool:
    return all(shutil.which(name) for name in ("redis-server", "redis-cli"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until(check, what: str) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    last_error = None
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except Exception as error:  # not up yet
            last_error = error
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"{what} did not come up: {last_error}")


@dataclass
class _Processes:
    procs: list[subprocess.Popen] = field(default_factory=list)
    logs: list = field(default_factory=list)

    def start(self, config: Path, *, sentinel: bool = False) -> None:
        args = ["redis-server", str(config)] + (["--sentinel"] if sentinel else [])
        log = config.with_suffix(".log").open("wb")
        self.logs.append(log)
        self.procs.append(subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=config.parent))

    def stop(self) -> None:
        for proc in self.procs:
            proc.terminate()
        for proc in self.procs:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        for log in self.logs:
            log.close()


def _write(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n")
    return path


def _base_config(port: int, workdir: Path) -> list[str]:
    return [f"port {port}", "bind 127.0.0.1", f"dir {workdir}", "save ''", "appendonly no", "protected-mode no"]


# --- TLS ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TlsFiles:
    ca: Path
    server_cert: Path
    server_key: Path
    client_cert: Path
    client_key: Path


def _key_and_cert(name: str, issuer_key, issuer_name, *, ca: bool, usage) -> tuple:
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.UTC)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_name or subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        # Python 3.13+ verifies strictly (VERIFY_X509_STRICT): key identifiers must be present.
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key((issuer_key or key).public_key()), critical=False
        )
    )
    if ca:
        builder = builder.add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
    if usage is not None:
        builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    if usage == ExtendedKeyUsageOID.SERVER_AUTH:
        sans = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        builder = builder.add_extension(x509.SubjectAlternativeName(sans), critical=False)
    cert = builder.sign(issuer_key or key, hashes.SHA256())
    return key, cert


def make_tls_files(directory: Path) -> TlsFiles:
    """A throwaway CA, a server certificate for localhost/127.0.0.1 and a client certificate."""
    ca_key, ca_cert = _key_and_cert("reedis-test-ca", None, None, ca=True, usage=None)
    files = {}
    for name, usage in (("server", ExtendedKeyUsageOID.SERVER_AUTH), ("client", ExtendedKeyUsageOID.CLIENT_AUTH)):
        key, cert = _key_and_cert(f"reedis-test-{name}", ca_key, ca_cert.subject, ca=False, usage=usage)
        files[f"{name}_key"] = directory / f"{name}.key"
        files[f"{name}_cert"] = directory / f"{name}.crt"
        files[f"{name}_key"].write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        files[f"{name}_cert"].write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ca_path = directory / "ca.crt"
    ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    return TlsFiles(ca=ca_path, **files)


@dataclass(frozen=True)
class TlsServer:
    port: int
    files: TlsFiles
    password: str


@contextmanager
def tls_server(workdir: Path, *, require_client_cert: bool) -> Iterator[TlsServer]:
    files = make_tls_files(workdir)
    port = free_port()
    config = _base_config(0, workdir) + [
        f"tls-port {port}",
        f"tls-cert-file {files.server_cert}",
        f"tls-key-file {files.server_key}",
        f"tls-ca-cert-file {files.ca}",
        f"tls-auth-clients {'yes' if require_client_cert else 'no'}",
        f"requirepass {NODE_PASSWORD}",
    ]
    procs = _Processes()
    procs.start(_write(workdir / "tls.conf", config))
    try:
        probe = redis.Redis(
            port=port,
            password=NODE_PASSWORD,
            ssl=True,
            ssl_ca_certs=str(files.ca),
            ssl_certfile=str(files.client_cert),
            ssl_keyfile=str(files.client_key),
        )
        _wait_until(probe.ping, "TLS redis")
        probe.close()
        yield TlsServer(port=port, files=files, password=NODE_PASSWORD)
    finally:
        procs.stop()


# --- Plain (the target behind an SSH tunnel) -----------------------------------------------------


@dataclass(frozen=True)
class PlainServer:
    port: int
    password: str


@contextmanager
def plain_server(workdir: Path) -> Iterator[PlainServer]:
    port = free_port()
    procs = _Processes()
    procs.start(_write(workdir / "plain.conf", _base_config(port, workdir) + [f"requirepass {NODE_PASSWORD}"]))
    try:
        probe = redis.Redis(port=port, password=NODE_PASSWORD)
        _wait_until(probe.ping, "plain redis")
        probe.close()
        yield PlainServer(port, NODE_PASSWORD)
    finally:
        procs.stop()


# --- Sentinel ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class SentinelSetup:
    sentinel_port: int
    master_port: int
    master_name: str
    password: str


@contextmanager
def sentinel_setup(workdir: Path) -> Iterator[SentinelSetup]:
    """A password-protected master, one replica and one sentinel watching them."""
    master_port, replica_port, sentinel_port = free_port(), free_port(), free_port()
    auth = [f"requirepass {NODE_PASSWORD}", f"masterauth {NODE_PASSWORD}"]
    procs = _Processes()
    try:
        master_dir, replica_dir, sentinel_dir = (workdir / n for n in ("master", "replica", "sentinel"))
        for d in (master_dir, replica_dir, sentinel_dir):
            d.mkdir()
        procs.start(_write(master_dir / "redis.conf", _base_config(master_port, master_dir) + auth))
        procs.start(
            _write(
                replica_dir / "redis.conf",
                _base_config(replica_port, replica_dir) + auth + [f"replicaof 127.0.0.1 {master_port}"],
            )
        )
        master = redis.Redis(port=master_port, password=NODE_PASSWORD)
        _wait_until(lambda: master.info("replication")["connected_slaves"] >= 1, "sentinel master and replica")
        master.close()
        sentinel_conf = [
            f"port {sentinel_port}",
            "bind 127.0.0.1",
            f"dir {sentinel_dir}",
            "protected-mode no",
            f"sentinel monitor {MASTER_NAME} 127.0.0.1 {master_port} 1",
            f"sentinel auth-pass {MASTER_NAME} {NODE_PASSWORD}",
            f"sentinel down-after-milliseconds {MASTER_NAME} 5000",
        ]
        procs.start(_write(sentinel_dir / "sentinel.conf", sentinel_conf), sentinel=True)
        probe = redis.Redis(port=sentinel_port)
        _wait_until(lambda: probe.sentinel_master(MASTER_NAME)["num-slaves"] >= 1, "sentinel")
        probe.close()
        yield SentinelSetup(sentinel_port, master_port, MASTER_NAME, NODE_PASSWORD)
    finally:
        procs.stop()


# --- Cluster -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ClusterSetup:
    ports: tuple[int, ...]
    password: str


@contextmanager
def cluster_setup(workdir: Path) -> Iterator[ClusterSetup]:
    """CLUSTER_SIZE password-protected masters sharing all 16384 slots."""
    ports = tuple(free_port() for _ in range(CLUSTER_SIZE))
    procs = _Processes()
    try:
        for port in ports:
            node_dir = workdir / f"node-{port}"
            node_dir.mkdir()
            config = _base_config(port, node_dir) + [
                "cluster-enabled yes",
                f"cluster-port {free_port()}",  # default is port + 10000, which overflows for high ports
                f"cluster-config-file nodes-{port}.conf",
                f"requirepass {NODE_PASSWORD}",
                f"masterauth {NODE_PASSWORD}",
            ]
            procs.start(_write(node_dir / "redis.conf", config))
        for port in ports:
            node = redis.Redis(port=port, password=NODE_PASSWORD)
            _wait_until(node.ping, f"cluster node {port}")
            node.close()
        subprocess.run(
            ["redis-cli", "-a", NODE_PASSWORD, "--no-auth-warning", "--cluster", "create"]
            + [f"127.0.0.1:{p}" for p in ports]
            + ["--cluster-replicas", "0", "--cluster-yes"],
            check=True,
            capture_output=True,
            timeout=STARTUP_TIMEOUT_SECONDS,
        )
        nodes = [redis.Redis(port=p, password=NODE_PASSWORD) for p in ports]
        _wait_until(lambda: all(n.cluster("info")["cluster_state"] == "ok" for n in nodes), "cluster")
        for n in nodes:
            n.close()
        yield ClusterSetup(ports, NODE_PASSWORD)
    finally:
        procs.stop()
