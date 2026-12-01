import http.client
import http.server
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from clearparcel.datawatch.dashboard import _BoundedThreadingHTTPServer
from clearparcel.datawatch.file_lock import FileLock
from clearparcel.datawatch.transport import drain_unread_request
from loopback_fixtures import running_http_server


class LoopbackLifecycleTests(unittest.TestCase):
    def test_fixture_drains_active_handler_before_storage_teardown(self):
        entered = threading.Event()
        close_started = threading.Event()
        released = threading.Event()
        with tempfile.TemporaryDirectory() as scratch:
            lock_path = Path(scratch) / "synthetic.lock"

            class Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_GET(self):
                    with FileLock(lock_path, timeout=1):
                        entered.set()
                        if not close_started.wait(5):
                            raise RuntimeError("fixture close never started")
                        # Hold the lock briefly while server_close waits for the handler.
                        threading.Event().wait(0.1)
                    released.set()

            server = _BoundedThreadingHTTPServer(
                ("127.0.0.1", 0), Handler, request_timeout=10)
            close = server.server_close

            def observed_close():
                close_started.set()
                close()

            server.server_close = observed_close
            with running_http_server(server):
                self.assertFalse(server.daemon_threads)
                self.assertTrue(server.block_on_close)
                client = http.client.HTTPConnection("127.0.0.1", server.server_port,
                                                    timeout=3)
                try:
                    client.request("GET", "/")
                    self.assertTrue(entered.wait(3))
                finally:
                    client.close()
            self.assertTrue(released.is_set(), "request handler still holds fixture storage")
            lock_path.unlink()

    def test_rejection_drain_half_closes_and_caps_discard_bytes(self):
        conn = Mock()
        conn.recv.side_effect = lambda n: b"x" * n
        with patch("clearparcel.datawatch.transport.time.monotonic", return_value=10):
            drain_unread_request(conn)
        conn.shutdown.assert_called_once_with(socket.SHUT_WR)
        self.assertEqual(sum(call.args[0] for call in conn.recv.call_args_list), 1024 * 1024)
        self.assertEqual(conn.recv.call_count, 16)

    def test_rejection_drain_uses_absolute_not_per_read_deadline(self):
        conn = Mock()
        conn.recv.return_value = b"x"
        with patch("clearparcel.datawatch.transport.time.monotonic",
                   side_effect=[10, 10.0, 10.75, 11.0]):
            drain_unread_request(conn)
        self.assertEqual([call.args[0] for call in conn.settimeout.call_args_list], [1.0, 0.25])
        self.assertEqual(conn.recv.call_count, 2)

    def test_rejection_drain_stops_on_eof_or_socket_error(self):
        for result in (b"", OSError("synthetic reset")):
            with self.subTest(result=result):
                conn = Mock()
                if isinstance(result, OSError):
                    conn.recv.side_effect = result
                else:
                    conn.recv.return_value = result
                drain_unread_request(conn)
                conn.recv.assert_called_once()
