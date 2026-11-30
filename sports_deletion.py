"""PG3x node deletion acknowledgement handling."""

import threading
import udi_interface

LOGGER = udi_interface.LOGGER


class DeletionSync:

    def __init__(self, polyglot):
        self.poly = polyglot
        self._lock = threading.Lock()
        self._pending = {}

        self.poly.subscribe(
            self.poly.DELNODEDONE,
            self._node_deleted,
        )

    def _node_deleted(self, result):
        if not isinstance(result, dict):
            return

        address = result.get("address")

        with self._lock:
            pending = self._pending.get(address)

            if pending is not None:
                pending["result"] = dict(result)
                pending["event"].set()

    def delete_node(self, address, timeout=30):
        event = threading.Event()
        pending = {"event": event, "result": None}

        with self._lock:
            if address in self._pending:
                raise RuntimeError("Deletion already in progress")

            if address not in self.poly.nodes_internal:
                raise LookupError("Node not found")

            self._pending[address] = pending

        try:
            self.poly.delNode(address)

            if not event.wait(timeout):
                raise TimeoutError(
                    f"Node deletion acknowledgement timed out: {address}"
                )

            result = pending["result"]

            LOGGER.info(
                "Node deletion response: %s",
                result,
            )

            if result.get("success") is False or result.get("error"):
                raise RuntimeError(
                    f"PG3x reported node deletion failure: {address}"
                )

            return result

        finally:
            with self._lock:
                self._pending.pop(address, None)

    def close(self):
        self.poly.unsubscribe(
            self.poly.DELNODEDONE,
            self._node_deleted,
        )
