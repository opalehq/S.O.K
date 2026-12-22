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
import contextlib
import datetime
import ipaddress
import json
import os
import socket
import sqlite3
import ssl
import threading
import time

import asyncssh
import pytest

from sok.server import seedbox as sb
from sok.server.db import MIGRATIONS, Database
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


def _fetcher(db, box, certificate=None, margin=0, in_service=True):
    """In service: the user already said what to fetch first."""
    if in_service:
        sb.write_place(db, box.id, sb.Place.of(box, answered=True))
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


# The migrations of sok.db in S.O.K 1.7.0.
SCHEMA_1_7 = 14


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
    # Seen for the first time: checked, not shown as still moving.
    assert sorted(first.checking) == EXPECTED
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
    assert "Dune.2021.mkv" not in report.checking
    assert "Dune.2021.mkv" not in report.fetched
    assert not (tmp_path / "arrival" / "Dune.2021.mkv").exists()


@pytest.mark.parametrize("protocol", ["sftp", "ftp"])
def test_a_fetched_file_with_a_new_date_is_not_fetched_again(
    protocol, request, tmp_path, remote, db
):
    port = request.getfixturevalue(f"{protocol}_server")
    port = port["port"] if protocol == "sftp" else port
    fetcher = _fetcher(db, _box(tmp_path, protocol, port))
    _two_passes(fetcher)
    before = fetcher._seen()["Dune.2021.mkv"]
    os.utime(remote / "complete" / "Dune.2021.mkv", (1_600_000_000, 1_600_000_000))

    third, fourth = _two_passes(fetcher)

    # The date did change for the seedbox, and is the one kept now.
    assert fetcher._seen()["Dune.2021.mkv"][1] != before[1]
    for report in (third, fourth):
        assert report.error is None, report.detail
        assert report.fetched == [] and report.waiting == []
        assert report.to_fetch == 0
    assert _arrived(tmp_path) == EXPECTED


def test_a_fetched_file_with_a_new_size_is_fetched_again(
    sftp_server, tmp_path, remote, db
):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    put(remote / "complete" / "Dune.2021.mkv", 310_000)

    third, fourth = _two_passes(fetcher)

    assert third.waiting == ["Dune.2021.mkv"] and third.fetched == []
    assert fourth.fetched == ["Dune.2021.mkv"]
    assert (tmp_path / "arrival" / "Dune.2021 (2).mkv").stat().st_size == 310_000


@pytest.mark.parametrize("protocol", ["sftp", "ftp"])
def test_a_fetched_file_moved_there_is_not_fetched_again(
    protocol, request, tmp_path, remote, db
):
    port = request.getfixturevalue(f"{protocol}_server")
    port = port["port"] if protocol == "sftp" else port
    fetcher = _fetcher(db, _box(tmp_path, protocol, port))
    _two_passes(fetcher)
    with db.transaction() as conn:
        conn.execute("UPDATE seedbox_files SET date = '2026-01-01T00:00:00+00:00'")
    done = remote / "complete"
    (done / "seeding").mkdir()
    for name in ("Dune.2021.mkv", "Radiohead - In Rainbows"):
        os.rename(done / name, done / "seeding" / name)

    third, fourth = _two_passes(fetcher)

    for report in (third, fourth):
        assert report.error is None, report.detail
        assert report.fetched == [] and report.waiting == []
        assert report.to_fetch == 0
    assert _arrived(tmp_path) == EXPECTED
    # The old paths are followed, with their date: nothing was fetched today.
    assert sorted(fetcher._seen()) == [f"seeding/{path}" for path in EXPECTED]
    with db.transaction() as conn:
        dates = conn.execute("SELECT DISTINCT date FROM seedbox_files").fetchall()
    assert [row["date"] for row in dates] == ["2026-01-01T00:00:00+00:00"]


def test_a_slow_move_there_is_not_fetched_again(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    old = remote / "complete" / "Dune.2021.mkv"
    new = remote / "complete" / "seeding" / "Dune.2021.mkv"

    # To another disk: a partial copy first, the old file goes at the end.
    put(new, 100_000)
    copying = asyncio.run(fetcher.run_pass())
    put(new, 300_000)
    old.unlink()
    third, fourth = _two_passes(fetcher)

    assert copying.waiting == ["seeding/Dune.2021.mkv"]
    assert third.waiting == [] and third.fetched == [] and fourth.fetched == []
    assert _arrived(tmp_path) == EXPECTED


def test_a_copy_there_is_fetched(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    put(remote / "complete" / "again" / "Dune.2021.mkv", 300_000)

    _, report = _two_passes(fetcher)

    # The first is still there: this one is another file.
    assert report.fetched == ["again/Dune.2021.mkv"]


def test_one_moved_file_stands_for_one_only(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    done = remote / "complete"
    (done / "Dune.2021.mkv").unlink()
    put(done / "a" / "Dune.2021.mkv", 300_000)
    put(done / "b" / "Dune.2021.mkv", 300_000)
    # Same name but another size: another file.
    put(done / "c" / "Dune.2021.mkv", 299_999)

    _, report = _two_passes(fetcher)

    assert len(report.fetched) == 2 and "c/Dune.2021.mkv" in report.fetched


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
    part = tmp_path / "arrival" / sb.STAGING / "Dune.2021.mkv.part"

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


def test_a_seedbox_empty_for_a_while_is_not_fetched_again(
    sftp_server, tmp_path, remote, db
):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    done, away = remote / "complete", remote / "away"

    # The disk of the seedbox is not mounted, then comes back.
    os.rename(done, away)
    done.mkdir()
    empty, still_empty = _two_passes(fetcher)
    done.rmdir()
    os.rename(away, done)
    back, after = _two_passes(fetcher)

    assert empty.remote_count == still_empty.remote_count == 0
    for report in (back, after):
        assert report.error is None, report.detail
        assert report.fetched == [] and report.to_fetch == 0
    assert _arrived(tmp_path) == EXPECTED
    with db.transaction() as conn:
        rows = conn.execute("SELECT gone FROM seedbox_files").fetchall()
    assert [row["gone"] for row in rows] == [None] * 3


def test_a_move_seen_halfway_is_not_fetched_again(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    (remote / "complete" / "Dune.2021.mkv").unlink()
    asyncio.run(fetcher.run_pass())  # neither the old one nor the new one
    put(remote / "complete" / "seeding" / "Dune.2021.mkv", 300_000)

    third, fourth = _two_passes(fetcher)

    assert third.to_fetch == 0 and third.fetched == [] and fourth.fetched == []
    assert "Dune.2021.mkv" not in fetcher._seen()


def test_a_fetched_file_gone_is_forgotten_after_a_month(
    sftp_server, tmp_path, remote, db, monkeypatch
):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    _two_passes(fetcher)
    (remote / "complete" / "Dune.2021.mkv").unlink()
    today = datetime.datetime.now(datetime.timezone.utc)

    def on_day(days):
        date = today + datetime.timedelta(days=days)
        monkeypatch.setattr(sb, "_utc", lambda: date)
        asyncio.run(fetcher.run_pass())
        return "Dune.2021.mkv" in fetcher._seen()

    # Counted from the first pass without it, not from the last one.
    assert on_day(0) and on_day(20) and on_day(29)
    assert not on_day(31)
    put(remote / "complete" / "Dune.2021.mkv", 300_000)
    _, report = _two_passes(fetcher)
    assert report.fetched == ["Dune.2021.mkv"]


def test_the_files_fetched_in_1_7_stay_known(sftp_server, tmp_path):
    path = tmp_path / "sok.db"
    old = sqlite3.connect(path)
    for script in MIGRATIONS[:SCHEMA_1_7]:
        old.executescript(script)
    old.execute(f"PRAGMA user_version = {SCHEMA_1_7}")
    old.executemany(
        "INSERT INTO seedbox_files VALUES ('main', ?, ?, 1, 1, '2026-12-21')",
        [
            ("Dune.2021.mkv", 300_000),
            ("Radiohead - In Rainbows/01 - 15 Step.flac", 50_000),
            ("Radiohead - In Rainbows/02 - Nude.flac", 40_000),
        ],
    )
    old.commit()
    old.close()

    db = Database(path)
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    first, second = _two_passes(fetcher)
    db.close()

    assert first.error is None and first.to_fetch == 0
    assert second.fetched == []


def test_an_album_arrives_whole(sftp_server, tmp_path, remote, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    album = remote / "complete" / "Radiohead - In Rainbows"
    put(album / "03 - Weird Fishes.flac", 30_000, b"c")

    report = asyncio.run(fetcher.run_pass())

    # A new track moves: the whole album waits, the movie comes.
    assert report.fetched == ["Dune.2021.mkv"]
    assert "Radiohead - In Rainbows/01 - 15 Step.flac" in report.waiting
    # Its only change is a new track: checked, nothing shows it still moves.
    assert "Radiohead - In Rainbows/01 - 15 Step.flac" in report.checking
    assert not (tmp_path / "arrival" / "Radiohead - In Rainbows").exists()

    report = asyncio.run(fetcher.run_pass())

    assert len(report.fetched) == 3
    assert len(list((tmp_path / "arrival" / "Radiohead - In Rainbows").iterdir())) == 3
    assert not (tmp_path / "arrival" / sb.STAGING).exists()


def test_the_item_being_fetched_is_known_between_its_files(sftp_server, tmp_path, db):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    between = []

    def on_progress(transfer):
        if transfer is None:  # a file of the item is done, the next not started
            between.append(fetcher.item)

    asyncio.run(fetcher.run_pass(on_progress))

    # The screens never show the album as still on the seedbox in between.
    assert between.count("Radiohead - In Rainbows") == 2
    assert "Dune.2021.mkv" in between
    assert fetcher.item is None


def test_an_album_without_room_stays_staged(sftp_server, tmp_path, db, monkeypatch):
    fetcher = _fetcher(db, _box(tmp_path, "sftp", sftp_server["port"]))
    asyncio.run(fetcher.run_pass())
    room = {"left": 60_000}

    def free():
        # The room goes down as the staging folder fills.
        staged = tmp_path / "arrival" / sb.STAGING
        used = sum(p.stat().st_size for p in staged.rglob("*") if p.is_file())
        return room["left"] - used

    monkeypatch.setattr(fetcher, "_free", free)
    report = asyncio.run(fetcher.run_pass())

    # The first track fits, the second does not: nothing of the album shows.
    # The listing order is the server's: one track fits, the other does not.
    assert any(p.startswith("Radiohead") for p, _, _ in report.no_room)
    assert not (tmp_path / "arrival" / "Radiohead - In Rainbows").exists()
    room["left"] = 10**9
    report = asyncio.run(fetcher.run_pass())
    assert sorted(report.fetched) == EXPECTED
    assert _arrived(tmp_path) == EXPECTED


# ------------------------------------------------- settings, API, runner


@pytest.fixture
def api(tmp_path):
    from fastapi.testclient import TestClient

    from sok.server.app import create_app

    with TestClient(create_app(tmp_path / "server")) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        yield client


def _fields(tmp_path, port, **kwargs):
    fields = {
        "enabled": True,
        "protocol": "sftp",
        "host": "127.0.0.1",
        "port": port,
        "username": USER,
        "auth": "password",
        "password": PASSWORD,
        "remote_folder": "/complete",
        "arrival": str(tmp_path / "arrival"),
    }
    fields.update(kwargs)
    return fields


def test_the_secrets_never_come_back(api, tmp_path, client_key):
    answer = api.patch(
        "/api/seedbox",
        json={
            "fields": _fields(
                tmp_path, 22, auth="key", key=client_key.export_private_key().decode()
            )
        },
    ).json()["settings"]
    assert answer["password_set"] and answer["key_set"]
    assert answer["key_type"] == "ssh-ed25519"
    assert "password" not in answer and "key" not in answer
    stored = api.app.state.db.transaction
    with stored() as conn:
        raw = conn.execute("SELECT value FROM options WHERE key = 'seedbox'").fetchone()
    assert f'"{PASSWORD}"' not in raw["value"]
    assert "PRIVATE KEY" not in raw["value"]
    # Left out: kept. Empty: removed.
    answer = api.patch("/api/seedbox", json={"fields": {"rate_mb": 20}}).json()
    assert answer["settings"]["password_set"]
    answer = api.patch("/api/seedbox", json={"fields": {"password": ""}}).json()
    assert not answer["settings"]["password_set"]


@pytest.mark.parametrize(
    "fields, item",
    [
        ({"protocol": "scp"}, "protocol"),
        ({"port": 70000}, "port"),
        ({"remote_folder": "downloads"}, "remote_folder"),
        ({"arrival": "relative/folder"}, "arrival"),
        ({"rate_mb": 0}, "rate_mb"),
        ({"minutes": 0}, "minutes"),
        ({"key": "not a key"}, "key"),
        ({"key_type": "x"}, "key_type"),
        ({"nope": 1}, "nope"),
        ({"enabled": True}, "host"),
    ],
)
def test_wrong_fields_are_refused(api, fields, item):
    answer = api.patch("/api/seedbox", json={"fields": fields})
    assert answer.status_code == 422
    assert answer.json()["detail"]["item"] == item


def test_the_arrival_is_a_source(api, tmp_path):
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, 22)})
    settings = api.app.state.settings
    assert str(tmp_path / "arrival") in settings.sources()
    assert settings.folders()["sources"] == []
    api.patch("/api/seedbox", json={"fields": {"enabled": False}})
    assert settings.sources() == []


def test_the_test_key_does_not_save(api, sftp_server, tmp_path):
    answer = api.post(
        "/api/seedbox/test", json={"fields": _fields(tmp_path, sftp_server["port"])}
    ).json()
    assert answer["ok"] and answer["remote_count"] == 3
    assert answer["to_fetch"] == 3 and answer["to_fetch_bytes"] == 390_000
    assert answer["free"] is None or answer["free"] >= 0
    assert not api.get("/api/seedbox").json()["settings"]["enabled"]
    wrong = api.post(
        "/api/seedbox/test",
        json={"fields": _fields(tmp_path, sftp_server["port"], password="nope")},
    ).json()
    assert not wrong["ok"] and wrong["error"] == "refused"


def _in_service(api):
    """As if the user had already said what to fetch first."""
    box = api.app.state.settings.seedbox_box()
    place = sb.Place.of(box, answered=True)
    sb.write_place(api.app.state.db, box.id, place)


def _pass(api):
    assert api.post("/api/seedbox/pass").status_code == 202
    api.portal.call(api.app.state.seedbox.wait)
    return api.get("/api/seedbox").json()["status"]


def test_a_pass_by_hand_fetches(api, sftp_server, tmp_path):
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, sftp_server["port"])})

    _in_service(api)
    first = _pass(api)
    second = _pass(api)

    assert first["last"]["error"] is None
    assert sorted(first["last"]["waiting"]) == EXPECTED
    assert sorted(first["last"]["checking"]) == EXPECTED
    assert first["fetching"] is None
    assert sorted(second["last"]["fetched"]) == EXPECTED
    assert second["last"]["to_fetch"] == 0 and second["last"]["to_fetch_bytes"] == 0
    assert second["today"] == {"files": 3, "bytes": 390_000}
    assert second["next"] is not None and not second["running"]
    assert _arrived(tmp_path) == EXPECTED


@pytest.mark.parametrize("auto_sort", [True, False])
def test_what_arrives_is_sorted_at_once(
    api, sftp_server, tmp_path, monkeypatch, auto_sort
):
    monkeypatch.setattr("sok.server.watcher.SETTLE", 0.1)
    movies = tmp_path / "movies"
    movies.mkdir()
    change = {
        "settings": {"auto_sort": auto_sort, "auto_sort_minutes": 1440},
        "folders": {"movies": [str(movies)]},
    }
    assert api.patch("/api/settings", json=change).status_code == 200
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, sftp_server["port"])})
    _in_service(api)
    _pass(api)
    _pass(api)

    end = time.monotonic() + (10 if auto_sort else 1)
    # Not the temporary name the file has first ("….mkv.sok-1a2b3c4d").
    while time.monotonic() < end and not list(movies.glob("*.mkv")):
        time.sleep(0.05)
    found = [path.name for path in movies.iterdir()]
    assert found == (["Dune (2021).mkv"] if auto_sort else [])


ALBUM = "Radiohead - In Rainbows"


def test_the_first_listing_asks_what_to_fetch(sftp_server, tmp_path, db):
    box = _box(tmp_path, "sftp", sftp_server["port"])
    fetcher = _fetcher(db, box, in_service=False)

    for report in (*_two_passes(fetcher), asyncio.run(fetcher.run_pass())):
        assert report.error is None, report.detail
        assert report.asking and report.fetched == [] and report.waiting == []
        assert report.to_fetch == 3
    assert _arrived(tmp_path) == []
    # A server started again still asks.
    assert _fetcher(db, box, in_service=False).box == box and sb.is_asking(db, box)


def test_what_is_there_is_listed_the_most_recent_first(
    sftp_server, tmp_path, remote, db
):
    done = remote / "complete"
    os.utime(done / "Dune.2021.mkv", (1_600_000_000, 1_600_000_000))
    box = _box(tmp_path, "sftp", sftp_server["port"])
    asyncio.run(_fetcher(db, box, in_service=False).run_pass())

    assert sb.items_to_choose(db, box) == [
        {"name": ALBUM, "files": 2, "size": 90_000},
        {"name": "Dune.2021.mkv", "files": 1, "size": 300_000},
    ]


def test_only_what_is_chosen_is_fetched(sftp_server, tmp_path, remote, db):
    box = _box(tmp_path, "sftp", sftp_server["port"])
    fetcher = _fetcher(db, box, in_service=False)
    asyncio.run(fetcher.run_pass())
    put(remote / "complete" / "Alien.1979.mkv", 1_000)
    asyncio.run(fetcher.run_pass())  # came after the list was shown

    sb.choose(db, box, ["Dune.2021.mkv"], [ALBUM])
    reports = [*_two_passes(fetcher), asyncio.run(fetcher.run_pass())]

    fetched = [path for report in reports for path in report.fetched]
    assert sorted(fetched) == ["Alien.1979.mkv", "Dune.2021.mkv"]
    assert not any(report.asking for report in reports)
    assert reports[-1].to_fetch == 0
    # What was left is still offered, and can be fetched later.
    assert [item["name"] for item in sb.items_to_choose(db, box)] == [ALBUM]
    sb.choose(db, box, [ALBUM], [])
    report = asyncio.run(fetcher.run_pass())
    assert sorted(report.fetched) == EXPECTED[1:]
    assert sb.items_to_choose(db, box) == []


def test_only_what_comes_next(sftp_server, tmp_path, remote, db):
    box = _box(tmp_path, "sftp", sftp_server["port"])
    fetcher = _fetcher(db, box, in_service=False)
    asyncio.run(fetcher.run_pass())
    done = remote / "complete"
    # Dune is still downloading there: same size (reserved), a new date.
    os.utime(done / "Dune.2021.mkv", (1_700_000_000, 1_700_000_000))

    sb.choose(db, box, [], ["Dune.2021.mkv", ALBUM])
    first, second = _two_passes(fetcher)
    # Once left for good, a new date or a move changes nothing.
    for track in (done / ALBUM).iterdir():
        os.utime(track, (1_700_000_000, 1_700_000_000))
    os.rename(done / ALBUM, done / "In Rainbows")
    put(done / "Alien.1979.mkv", 1_000)
    third, fourth = _two_passes(fetcher)

    assert first.waiting == ["Dune.2021.mkv"]
    assert second.fetched == ["Dune.2021.mkv"]
    assert third.fetched == [] and fourth.fetched == ["Alien.1979.mkv"]
    assert [i["name"] for i in sb.items_to_choose(db, box)] == ["In Rainbows"]


def test_an_empty_seedbox_asks_nothing(sftp_server, tmp_path, remote, db):
    done = remote / "complete"
    os.rename(done, remote / "away")
    done.mkdir()
    box = _box(tmp_path, "sftp", sftp_server["port"])
    fetcher = _fetcher(db, box, in_service=False)

    assert not asyncio.run(fetcher.run_pass()).asking
    put(done / "Alien.1979.mkv", 1_000)
    _, report = _two_passes(fetcher)
    assert report.fetched == ["Alien.1979.mkv"]


def test_the_question_outlives_an_empty_listing(sftp_server, tmp_path, remote, db):
    """The disk of the seedbox goes away before the answer, then comes back."""
    done = remote / "complete"
    box = _box(tmp_path, "sftp", sftp_server["port"])
    fetcher = _fetcher(db, box, in_service=False)
    assert asyncio.run(fetcher.run_pass()).asking

    os.rename(done, remote / "away")
    done.mkdir()
    asyncio.run(fetcher.run_pass())
    done.rmdir()
    os.rename(remote / "away", done)
    first, second = _two_passes(fetcher)

    assert first.asking and second.asking and second.fetched == []


def test_what_was_left_elsewhere_does_not_answer_for_another_folder(
    sftp_server, tmp_path, remote, db
):
    port = sftp_server["port"]
    old = _box(tmp_path, "sftp", port)
    fetcher = _fetcher(db, old, in_service=False)
    asyncio.run(fetcher.run_pass())
    names = [item["name"] for item in sb.items_to_choose(db, old)]
    sb.choose(db, old, [], names)
    asyncio.run(fetcher.run_pass())
    assert sb.items_to_choose(db, old)

    # Another folder, not listed yet: nothing to choose from, no answer kept.
    put(remote / "other" / "Alien.1979.mkv", 1_000)
    new = _box(tmp_path, "sftp", port, remote_folder="/other")
    assert sb.items_to_choose(db, new) == []
    sb.choose(db, new, names, [])
    first, second = _two_passes(_fetcher(db, new, in_service=False))

    assert first.asking and second.asking and second.fetched == []


def test_another_folder_asks_again(sftp_server, tmp_path, remote, db):
    port = sftp_server["port"]
    _two_passes(_fetcher(db, _box(tmp_path, "sftp", port)))
    # The same folder, written another way.
    same = _box(tmp_path, "sftp", port, remote_folder="/complete/")
    assert not asyncio.run(_fetcher(db, same, in_service=False).run_pass()).asking

    # One level up: the files already fetched are known, a new one asks.
    above = _box(tmp_path, "sftp", port, remote_folder="/")
    os.rename(remote / "complete" / "Dune.2021.mkv", remote / "Dune.2021.mkv")
    put(remote / "Alien.1979.mkv", 1_000)
    report = asyncio.run(_fetcher(db, above, in_service=False).run_pass())

    assert report.asking
    assert [i["name"] for i in sb.items_to_choose(db, above)] == ["Alien.1979.mkv"]


@pytest.mark.parametrize(
    "enabled, rows, asks", [(True, 0, False), (False, 1, False), (False, 0, True)]
)
def test_a_seedbox_of_1_7_in_service_is_not_asked(
    sftp_server, tmp_path, enabled, rows, asks
):
    path = tmp_path / "sok.db"
    old = sqlite3.connect(path)
    for script in MIGRATIONS[:SCHEMA_1_7]:
        old.executescript(script)
    old.execute(f"PRAGMA user_version = {SCHEMA_1_7}")
    saved = {"enabled": enabled, "host": "127.0.0.1", "remote_folder": "/complete/"}
    old.execute("INSERT INTO options VALUES ('seedbox', ?)", (json.dumps(saved),))
    for number in range(rows):
        old.execute(
            "INSERT INTO seedbox_files VALUES ('main', ?, 1, 1, 1, '2026-12-21')",
            (f"{number}.mkv",),
        )
    old.commit()
    old.close()

    db = Database(path)
    box = _box(tmp_path, "sftp", sftp_server["port"])
    report = asyncio.run(_fetcher(db, box, in_service=False).run_pass())
    db.close()

    assert report.error is None and report.asking is asks


def test_the_choice_by_the_api(api, sftp_server, tmp_path):
    answer = api.post("/api/seedbox/choice", json={"leave": []})
    assert answer.status_code == 409
    assert api.get("/api/seedbox/items").json() == {"items": []}
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, sftp_server["port"])})

    asked = _pass(api)["to_choose"]
    names = [i["name"] for i in api.get("/api/seedbox/items").json()["items"]]

    assert asked["asking"] and asked["items"] == 2 and asked["files"] == 3
    assert asked["size"] == 390_000 and asked["free"] >= 0
    assert sorted(names) == ["Dune.2021.mkv", ALBUM]

    choice = {"fetch": ["Dune.2021.mkv"], "leave": [ALBUM]}
    answer = api.post("/api/seedbox/choice", json=choice)
    assert answer.status_code == 200
    api.portal.call(api.app.state.seedbox.wait)
    status = api.get("/api/seedbox").json()["status"]

    # The pass comes at once: the size was seen before.
    assert status["last"]["fetched"] == ["Dune.2021.mkv"]
    assert status["today"] == {"files": 1, "bytes": 300_000}
    left = status["to_choose"]
    assert not left["asking"] and left["items"] == 1 and left["size"] == 90_000


def test_the_test_key_counts_like_a_pass(api, sftp_server, tmp_path, remote):
    fields = _fields(tmp_path, sftp_server["port"])
    api.patch("/api/seedbox", json={"fields": fields})
    _in_service(api)
    _pass(api)
    _pass(api)
    done = remote / "complete"
    # A new date, a move, and one file never fetched.
    os.utime(done / "Dune.2021.mkv", (1_600_000_000, 1_600_000_000))
    os.rename(done / "Radiohead - In Rainbows", done / "In Rainbows")
    put(done / "Alien.1979.mkv", 1_000)

    answer = api.post("/api/seedbox/test", json={"fields": fields}).json()

    assert answer["ok"] and answer["remote_count"] == 4
    assert answer["to_fetch"] == 1 and answer["to_fetch_bytes"] == 1_000
    assert _pass(api)["last"]["to_fetch"] == 1


def test_the_events_give_the_seedbox_on_connect(api, sftp_server, tmp_path):
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, sftp_server["port"])})
    _in_service(api)
    _pass(api)

    # A page that reconnects after a cut (a tab put to sleep) is up to date.
    with api.stream("GET", "/api/events") as stream:
        lines = stream.iter_lines()
        events = []
        for line in lines:
            if line.startswith("data: "):
                events.append(json.loads(line.removeprefix("data: ")))
            if len(events) == 2:
                break

    assert [event["type"] for event in events] == ["scan", "seedbox"]
    assert sorted(events[1]["last"]["waiting"]) == EXPECTED


def test_a_pass_needs_the_seedbox_on(api):
    answer = api.post("/api/seedbox/pass")
    assert answer.status_code == 409
    assert answer.json()["detail"]["code"] == "seedbox_off"


def test_another_host_trusts_its_key_again(api, sftp_server, tmp_path):
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, sftp_server["port"])})
    _pass(api)
    sftp_server["restart_with_new_key"]()
    assert _pass(api)["last"]["error"] == "host_key_changed"
    api.post("/api/seedbox/trust-key")
    assert _pass(api)["last"]["error"] is None


def test_the_sources_of_the_analysis_tell_the_seedbox(api, tmp_path):
    api.patch("/api/seedbox", json={"fields": _fields(tmp_path, 22)})
    sources = api.app.state.scans._sources([])
    assert sources == [
        {
            "path": str(tmp_path / "arrival"),
            "files": 0,
            "missing": False,
            "seedbox": True,
        }
    ]


def test_the_watch_skips_the_staging_folder(tmp_path):
    from sok.server.watcher import snapshot

    put(tmp_path / "arrival" / sb.STAGING / "Album" / "01.flac", 10)
    put(tmp_path / "arrival" / "Dune.mkv", 10)
    assert list(snapshot([str(tmp_path / "arrival")])) == [
        str(tmp_path / "arrival" / "Dune.mkv")
    ]


def test_the_runner_waits_its_minutes(tmp_path, db):
    class FakeSettings:
        def __init__(self):
            self.on = True

        def seedbox_box(self):
            return _box(tmp_path, "sftp", 1) if self.on else None

        def seedbox(self):
            return {"minutes": 5, "enabled": self.on, "host": "h", "protocol": "sftp"}

        def value(self, key):
            return 1

    now = [1000.0]
    settings = FakeSettings()
    runner = sb.SeedboxRunner(db, settings, None, clock=lambda: now[0])
    assert runner._due()
    runner._last_pass = now[0]
    now[0] += 299
    assert not runner._due()
    now[0] += 1
    assert runner._due()
    settings.on = False
    assert not runner._due() and runner._last_pass is None


@contextlib.contextmanager
def _greeting(line, close=False):
    """A server that says one line, then waits or closes."""
    listener = socket.create_server(("127.0.0.1", 0))
    kept = []

    def greet():
        conn, _ = listener.accept()
        conn.sendall(line)
        kept.append(conn)
        if close:
            conn.close()

    thread = threading.Thread(target=greet, daemon=True)
    thread.start()
    yield listener.getsockname()[1]
    thread.join(5)
    for conn in kept:
        conn.close()
    listener.close()


def test_a_server_that_does_not_speak_ftp(tmp_path):
    """A greeting that is not FTP gives unreachable, not an exception."""
    with _greeting(b"HTTP/1.1 400 Bad Request\r\n", close=True) as port:
        box = _box(tmp_path, "ftp", port)
        assert asyncio.run(check_connection(box)).error == "unreachable"


@pytest.mark.parametrize("protocol", ["ftp", "ftps"])
def test_an_sftp_port_is_told_at_once(tmp_path, protocol):
    """An SSH server keeps the line open: no wait until the timeout."""
    with _greeting(b"SSH-2.0-OpenSSH_9.6\r\n") as port:
        start = time.monotonic()
        report = asyncio.run(check_connection(_box(tmp_path, protocol, port)))
    assert report.error == "sftp_port"
    assert time.monotonic() - start < 5
