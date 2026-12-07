# ===----------------------------------------------------------------------=== #
#
# This source file is part of the S.O.K open source project
#
# Copyright (c) 2026 Opale
# Licensed under the MIT License
#
# See LICENSE for license information
#
# ===----------------------------------------------------------------------=== #
"""The seedbox engine against real small SFTP, FTP and FTPS servers."""

import asyncio
import datetime
import ipaddress
import os
import ssl
import threading
import time

import asyncssh
import pytest

from sok.server import seedbox as sb
from sok.server.db import Database
from sok.server.seedbox import Fetcher, Seedbox, SeedboxError, check_connection

USER, PASSWORD = "william", "secret"


def put(path, size, byte=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(byte * size)
    return path


@pytest.fixture
def remote(tmp_path):
    """The seedbox's files: a movie and an album folder, plus a download in
    progress of its client, never taken."""
    root = tmp_path / "remote"
    complete = root / "complete"
    put(complete / "Dune.2021.mkv", 300_000)
    put(complete / "Radiohead - In Rainbows" / "01 - 15 Step.flac", 50_000, b"a")
    put(complete / "Radiohead - In Rainbows" / "02 - Nude.flac", 40_000, b"b")
    put(complete / "Severance.S02E05.mkv.part", 10_000)
    return root


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "sok.db")
    yield database
    database.close()


# ------------------------------------------------------------------ servers


class _SshServer(asyncssh.SSHServer):
    def begin_auth(self, username):
        return True

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return username == USER and password == PASSWORD


@pytest.fixture
def client_key():
    return asyncssh.generate_private_key("ssh-ed25519")


@pytest.fixture
def sftp_server(remote, client_key):
    """A real SFTP server in a thread of its own, chrooted to `remote`."""
    loop = asyncio.new_event_loop()
    started = threading.Event()
    state = {}

    async def start(host_key):
        server = await asyncssh.listen(
            "127.0.0.1",
            0,
            server_factory=_SshServer,
            server_host_keys=[host_key],
            authorized_client_keys=asyncssh.import_authorized_keys(
                client_key.export_public_key().decode()
            ),
            sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(remote)),
        )
        state["server"] = server
        state["port"] = server.sockets[0].getsockname()[1]
        started.set()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(start(asyncssh.generate_private_key("ssh-ed25519")))
        loop.run_forever()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    started.wait(10)

    def restart_with_new_key():
        async def again():
            state["server"].close()
            await state["server"].wait_closed()
            server = await asyncssh.listen(
                "127.0.0.1",
                state["port"],
                server_factory=_SshServer,
                server_host_keys=[asyncssh.generate_private_key("ssh-ed25519")],
                sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(remote)),
            )
            state["server"] = server

        asyncio.run_coroutine_threadsafe(again(), loop).result(10)

    state["restart_with_new_key"] = restart_with_new_key
    yield state
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)


def _ftp_server(remote, tls_cert=None):
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler, TLS_FTPHandler
    from pyftpdlib.servers import FTPServer

    authorizer = DummyAuthorizer()
    authorizer.add_user(USER, PASSWORD, str(remote), perm="elr")
    if tls_cert:
        handler = type("Tls", (TLS_FTPHandler,), {})
        handler.certfile = str(tls_cert)
        handler.tls_control_required = True
        handler.tls_data_required = True
    else:
        handler = type("Plain", (FTPHandler,), {})
    handler.authorizer = authorizer
    server = FTPServer(("127.0.0.1", 0), handler)
    stop = threading.Event()

    def serve():
        # Poll in small steps: the server is closed from this thread only.
        while not stop.is_set():
            server.serve_forever(timeout=0.05, blocking=False)
        server.close_all()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return server, stop, thread


@pytest.fixture
def ftp_server(remote):
    server, stop, thread = _ftp_server(remote)
    yield server.socket.getsockname()[1]
    stop.set()
    thread.join(5)


@pytest.fixture
def certificate(tmp_path):
    """A self-signed certificate for 127.0.0.1, and its file."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = tmp_path / "cert.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    return path


@pytest.fixture
def ftps_server(remote, certificate):
    server, stop, thread = _ftp_server(remote, certificate)
    yield server.socket.getsockname()[1]
    stop.set()
    thread.join(5)


def _box(tmp_path, protocol, port, **kwargs):
    values = {
        "host": "127.0.0.1",
        "port": port,
        "protocol": protocol,
        "username": USER,
        "password": PASSWORD,
        "remote_folder": "/complete",
        "arrival": tmp_path / "arrival",
    }
    values.update(kwargs)
    return Seedbox(**values)


def _fetcher(db, box, certificate=None, margin=0):
    context = (
        ssl.create_default_context(cafile=str(certificate)) if certificate else None
    )
    return Fetcher(db, box, margin, connect=lambda b: sb.open_client(b, context))


def _two_passes(fetcher):
    """The first pass learns the sizes, the second fetches what did not move."""
    first = asyncio.run(fetcher.run_pass())
    second = asyncio.run(fetcher.run_pass())
    return first, second


def _arrived(tmp_path):
    folder = tmp_path / "arrival"
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


EXPECTED = [
    "Dune.2021.mkv",
    "Radiohead - In Rainbows/01 - 15 Step.flac",
    "Radiohead - In Rainbows/02 - Nude.flac",
]


# -------------------------------------------------------------------- tests


@pytest.mark.parametrize("protocol", ["sftp", "ftp", "ftps"])
def test_a_finished_file_is_fetched_on_the_second_pass(
    protocol, request, tmp_path, db, certificate
):
    port = request.getfixturevalue(f"{protocol}_server")
    port = port["port"] if protocol == "sftp" else port
    fetcher = _fetcher(
        db, _box(tmp_path, protocol, port), certificate if protocol == "ftps" else None
    )

    first, second = _two_passes(fetcher)

    assert first.error is None, first.detail
    assert first.fetched == [] and sorted(first.waiting) == EXPECTED
    assert first.remote_count == 3
    assert second.error is None, second.detail
    assert sorted(second.fetched) == EXPECTED
    assert _arrived(tmp_path) == EXPECTED
    assert (tmp_path / "arrival" / "Dune.2021.mkv").stat().st_size == 300_000
    # Left on the seedbox.
    assert (tmp_path / "remote" / "complete" / "Dune.2021.mkv").exists()
    # Never twice.
    third = asyncio.run(fetcher.run_pass())
    assert third.fetched == [] and third.to_fetch == 0


def test_a_file_still_growing_waits(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    growing = remote / "complete" / "Dune.2021.mkv"
    with open(growing, "ab") as out:
        out.write(b"y" * 1000)

    report = asyncio.run(fetcher.run_pass())

    assert "Dune.2021.mkv" in report.waiting
    assert "Dune.2021.mkv" not in report.fetched
    assert not (tmp_path / "arrival" / "Dune.2021.mkv").exists()


def test_a_key_logs_in(sftp_server, tmp_path, db, client_key):
    box = _box(
        tmp_path,
        "sftp",
        sftp_server["port"],
        password="",
        key=client_key.export_private_key().decode(),
    )
    _, second = _two_passes(_fetcher(db, box))
    assert second.error is None and len(second.fetched) == 3


@pytest.mark.parametrize("protocol", ["sftp", "ftp"])
def test_a_wrong_password_is_refused(protocol, request, tmp_path, db):
    port = request.getfixturevalue(f"{protocol}_server")
    port = port["port"] if protocol == "sftp" else port
    box = _box(tmp_path, protocol, port, password="nope")
    report = asyncio.run(check_connection(box))
    assert report.error == "refused"


def test_nothing_answers(tmp_path, db):
    report = asyncio.run(check_connection(_box(tmp_path, "sftp", 1)))
    assert report.error == "unreachable"


@pytest.mark.parametrize("protocol", ["sftp", "ftp"])
def test_a_missing_folder(protocol, request, tmp_path, db):
    port = request.getfixturevalue(f"{protocol}_server")
    port = port["port"] if protocol == "sftp" else port
    box = _box(tmp_path, protocol, port, remote_folder="/nope")
    assert asyncio.run(check_connection(box)).error == "no_folder"


def test_the_test_key_counts_the_files(ftp_server, tmp_path):
    report = asyncio.run(check_connection(_box(tmp_path, "ftp", ftp_server)))
    assert report.error is None and report.remote_count == 3


def test_ftps_checks_the_certificate(ftps_server, tmp_path):
    report = asyncio.run(check_connection(_box(tmp_path, "ftps", ftps_server)))
    assert report.error == "certificate"


def test_a_changed_host_key_stops(sftp_server, tmp_path, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    assert asyncio.run(fetcher.run_pass()).error is None
    sftp_server["restart_with_new_key"]()

    report = asyncio.run(fetcher.run_pass())

    assert report.error == "host_key_changed"
    fetcher.forget_host_key()
    assert asyncio.run(fetcher.run_pass()).error is None


def test_a_cut_resumes_from_the_part(sftp_server, tmp_path, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    seen = []

    def cut(transfer):
        if transfer and transfer.path == "Dune.2021.mkv" and transfer.done > 100_000:
            seen.append(transfer.done)
            fetcher.stop()

    stopped = asyncio.run(fetcher.run_pass(cut))
    part = tmp_path / "arrival" / "Dune.2021.mkv.part"

    assert stopped.error == "cut"
    assert part.exists() and 100_000 <= part.stat().st_size < 300_000
    kept = part.stat().st_size

    starts = []
    report = asyncio.run(
        fetcher.run_pass(lambda t: t and not starts and starts.append(t.resumed_from))
    )

    assert report.error is None
    assert starts and starts[0] == kept
    assert (tmp_path / "arrival" / "Dune.2021.mkv").stat().st_size == 300_000
    assert not part.exists()


def test_no_room_waits(sftp_server, tmp_path, db, monkeypatch):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    monkeypatch.setattr(fetcher, "_free", lambda: 100_000)

    report = asyncio.run(fetcher.run_pass())

    assert [path for path, _, _ in report.no_room] == ["Dune.2021.mkv"]
    assert sorted(report.fetched) == EXPECTED[1:]
    assert not (tmp_path / "arrival" / "Dune.2021.mkv").exists()


def test_the_rate_is_kept(sftp_server, tmp_path, db):
    # 0.5 MB/s: the 390 kB of the second pass take more than half a second.
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"], rate_mb=0.5))
    asyncio.run(fetcher.run_pass())
    start = time.monotonic()
    report = asyncio.run(fetcher.run_pass())
    assert len(report.fetched) == 3
    assert time.monotonic() - start > 0.5


def test_the_throttle():
    throttle = sb.Throttle(1)
    assert throttle.delay(500_000) > 0.4
    assert sb.Throttle(None).delay(10**9) == 0


def test_a_file_already_there_gets_a_free_name(sftp_server, tmp_path, db):
    put(tmp_path / "arrival" / "Dune.2021.mkv", 10)
    _, second = _two_passes(_fetcher(db, _box(tmp_path, "sftp", sftp_server["port"])))
    assert "Dune.2021.mkv" in second.fetched
    assert (tmp_path / "arrival" / "Dune.2021 (2).mkv").stat().st_size == 300_000
    assert (tmp_path / "arrival" / "Dune.2021.mkv").stat().st_size == 10


def test_a_seedbox_error_has_a_code():
    error = SeedboxError("refused", "530")
    assert error.code == "refused" and "530" in str(error)


def test_a_file_gone_from_the_seedbox_is_forgotten(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    os.remove(remote / "complete" / "Dune.2021.mkv")
    asyncio.run(fetcher.run_pass())
    assert "Dune.2021.mkv" not in fetcher._seen()
