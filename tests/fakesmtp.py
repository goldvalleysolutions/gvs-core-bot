"""In-process SMTP sink for CI. No real mail leaves the machine."""

from __future__ import annotations

import contextlib
import socket
import threading


class FakeSMTP:
    def __init__(self, host: str = "127.0.0.1") -> None:
        self.messages: list[bytes] = []
        self.host = host
        self._sock = socket.socket()
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, 0))
        self._sock.listen(5)
        self.port = self._sock.getsockname()[1]
        self._stop = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> FakeSMTP:
        self.thread.start()
        return self

    def close(self) -> None:
        self._stop = True
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
        self._sock.close()

    def _run(self) -> None:
        while not self._stop:
            try:
                self._sock.settimeout(0.3)
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            try:
                self._handle(conn)
            finally:
                conn.close()

    def _handle(self, conn: socket.socket) -> None:
        def send(line: str) -> None:
            conn.sendall(line.encode())

        send("220 fake SMTP\r\n")
        data_mode = False
        buf = b""
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                return
            buf += chunk
            if data_mode:
                if b"\r\n.\r\n" in buf:
                    self.messages.append(buf)
                    buf = b""
                    data_mode = False
                    send("250 OK\r\n")
                continue
            while b"\r\n" in buf:
                line, buf = buf.split(b"\r\n", 1)
                cmd = line.decode(errors="replace").upper()
                if cmd.startswith("DATA"):
                    send("354 go\r\n")
                    data_mode = True
                    break
                if cmd.startswith("QUIT"):
                    send("221 bye\r\n")
                    return
                send("250 OK\r\n")


if __name__ == "__main__":
    import time

    smtp = FakeSMTP(host="0.0.0.0").start()
    print(smtp.port, flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        smtp.close()
