"""Test-only HTTP server lifecycle; do not change production thread/deadline policy."""
from contextlib import contextmanager
import threading


@contextmanager
def running_http_server(server):
    """Join the listener and accepted handlers before releasing test resources."""
    with server:
        # ThreadingMixIn.server_close joins non-daemon handler threads. Configure
        # only this fresh synthetic server instance, before serving any request.
        server.daemon_threads = False
        server.block_on_close = True
        worker = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(5)
            if worker.is_alive():
                raise AssertionError("loopback listener failed to stop")
