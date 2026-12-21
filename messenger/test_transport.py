"""Transport-level regression tests for multi-client framed TCP delivery."""
import socket
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from messenger.transport import FrameError, LIMIT, TCPChat, receive, send


class TransportTest(unittest.TestCase):
    def test_length_prefixed_unicode_and_newline_frame(self):
        left, right = socket.socketpair()
        try:
            payload = {"message": "baris satu\nbaris dua", "emoji": "😀", "bytes": "00ff"}
            send(left, payload)
            self.assertEqual(receive(right), payload)
        finally:
            left.close()
            right.close()

    def test_rejects_oversized_frame_before_buffer_allocation(self):
        left, right = socket.socketpair()
        try:
            left.sendall((LIMIT + 1).to_bytes(4, "big"))
            with self.assertRaises(FrameError):
                receive(right)
        finally:
            left.close()
            right.close()

    def test_multi_client_delivery_and_clean_shutdown(self):
        seen = []
        lock = threading.Lock()

        def commit(metadata, data):
            time.sleep(0.01)
            with lock:
                seen.append((metadata["request_id"], metadata["text"], data))
                return {"id": len(seen)}

        chat = TCPChat(commit, timeout=2, max_clients=8, retries=1)
        try:
            def deliver(i):
                return chat.deliver(
                    {
                        "request_id": f"{i:032x}",
                        "text": f"line-{i}\nnext-line",
                    },
                    bytes([i]),
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(deliver, range(8)))

            self.assertEqual(sorted(x["id"] for x in results), list(range(1, 9)))
            self.assertEqual(len(seen), 8)
            self.assertTrue(all("\n" in text for _, text, _ in seen))
            self.assertEqual(chat.stats()["active"], 0)
            self.assertGreaterEqual(len(chat.stats()["events"]), 8)
        finally:
            chat.shutdown()

        self.assertFalse(chat.stats()["online"])
        with self.assertRaises(RuntimeError):
            chat.deliver({"request_id": "a" * 32, "text": "closed"}, b"")

    def test_reconnect_retries_after_transient_connect_failure(self):
        committed = []

        def commit(metadata, data):
            committed.append((metadata, data))
            return {"id": 1}

        chat = TCPChat(commit, timeout=2, retries=1)
        real_connect = socket.create_connection
        calls = 0

        def flaky_connect(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ConnectionRefusedError("simulated disconnect")
            return real_connect(*args, **kwargs)

        try:
            with patch("messenger.transport.socket.create_connection", side_effect=flaky_connect):
                result = chat.deliver({"request_id": "b" * 32, "text": "retry"}, b"data")
            self.assertEqual(result, {"id": 1})
            self.assertEqual(calls, 2)
            self.assertEqual(committed[0][0]["text"], "retry")
        finally:
            chat.shutdown()


if __name__ == "__main__":
    unittest.main()
