#!/usr/bin/env python3
"""Sports Monitor PG3x plugin."""

import time
import threading
import hashlib

import udi_interface

from espn_api import LEAGUES
from sports_engine import SportsEngine
from sports_team import SportsTeam
from sports_startup import StartupSync

LOGGER = udi_interface.LOGGER

VERSION = "1.0.0"
MAX_TEAMS = 32


class Controller(udi_interface.Node):

    id = "sportsctrl"

    drivers = [
        {"driver": "ST", "value": 0, "uom": 25},
        {"driver": "GV1", "value": 0, "uom": 56},
        {"driver": "GV2", "value": 0, "uom": 56},
        {"driver": "GV3", "value": 0, "uom": 56},
    ]

    def __init__(self, polyglot, startup):
        super().__init__(
            polyglot,
            "controller",
            "controller",
            "Sports Monitor Controller",
        )

        self.poly = polyglot
        self.startup = startup
        self._first_publish = True
        self.engine = SportsEngine()
        self.params = {}
        self.team_nodes = {}

        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._pending = set()
        self._worker = None

    def configure(self, params):
        self.params = dict(params or {})
        LOGGER.info("Sports Monitor configuration received")

    @staticmethod
    def team_address(league, team_id):
        identity = f"{league}:{team_id}"
        digest = hashlib.sha256(identity.encode()).hexdigest()
        return "t" + digest[:13]

    def start(self):
        if self._worker and self._worker.is_alive():
            return

        for num in range(1, MAX_TEAMS + 1):
            prefix = f"team{num}_"

            league = str(
                self.params.get(prefix + "league") or ""
            ).strip()

            team_id = str(
                self.params.get(prefix + "id") or ""
            ).strip()

            name = str(
                self.params.get(prefix + "name") or ""
            ).strip()

            if not any((league, team_id, name)):
                continue

            if league not in LEAGUES or not team_id or not name:
                LOGGER.warning(
                    "Incomplete or invalid team configuration: %s",
                    num,
                )
                continue

            key = (league, team_id)

            if key in self.team_nodes:
                LOGGER.warning("Duplicate team: %s", key)
                continue

            address = self.team_address(league, team_id)

            node = SportsTeam(
                self.poly,
                self.address,
                address,
                name,
                league,
                team_id,
                self,
            )

            self.startup.add_node(node)
            self.team_nodes[key] = node
            self.engine.add_team(league, team_id)

            LOGGER.info(
                "Added team %s (%s/%s), address=%s",
                name, league, team_id, address,
            )

        self.setDriver("GV1", len(self.team_nodes))

        self._worker = threading.Thread(
            target=self._run,
            name="SportsMonitorWorker",
            daemon=True,
        )

        self._worker.start()

    def request_poll(self, key):
        with self._lock:
            if key in self.team_nodes:
                self._pending.add(key)

        self._wake.set()

    def poll_all(self, command=None):
        with self._lock:
            self._pending.update(self.team_nodes)

        self._wake.set()

    def _run(self):
        LOGGER.info("Sports Monitor worker started")

        while not self._stop.is_set():
            self._wake.clear()

            try:
                with self._lock:
                    pending = list(self._pending)
                    self._pending.clear()

                for key in pending:
                    if self._stop.is_set():
                        break
                    self.engine.poll_team(key, force=True)

                if self._stop.is_set():
                    break

                self.engine.tick()
                self.publish_states()

            except Exception:
                LOGGER.exception("Sports Monitor worker error")

            self._wake.wait(timeout=1)

        LOGGER.info("Sports Monitor worker stopped")

    def publish_states(self):
        online_count = 0
        offline_count = 0
        last_success = 0

        for key, node in self.team_nodes.items():
            state = self.engine.get_team_state(key)

            try:
                node.update_state(state)
                if self._first_publish:
                    node.reportDrivers()
            except Exception:
                LOGGER.exception(
                    "Unable to publish team state: %s", key
                )

            if state["online"] is True:
                online_count += 1
            elif state["online"] is False:
                offline_count += 1

            last_success = max(
                last_success,
                int(state["last_success"] or 0),
            )

        connection = (
            2 if online_count else
            1 if offline_count else 0
        )

        self.setDriver("ST", connection)
        self.setDriver("GV1", len(self.team_nodes))
        self.setDriver("GV2", online_count)
        self.setDriver("GV3", last_success)

        if self._first_publish:
            self.reportDrivers()
            self._first_publish = False

    def query(self, command=None):
        self.reportDrivers()

        for node in self.team_nodes.values():
            node.reportDrivers()

    def shutdown(self):
        self._stop.set()
        self._wake.set()

        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=5)

    commands = {
        "QUERY": query,
        "POLLALL": poll_all,
    }


if __name__ == "__main__":
    polyglot = None
    controller = None
    pending_params = {}
    config_ready = threading.Event()

    def custom_params_handler(params):
        global pending_params

        pending_params = dict(params or {})

        if controller is not None:
            controller.configure(pending_params)

    def config_done_handler():
        config_ready.set()
        LOGGER.info("Initial PG3x configuration received")

    def stop_handler():
        if controller is not None:
            controller.shutdown()

        if polyglot is not None:
            polyglot.stop()

    try:
        polyglot = udi_interface.Interface([])
        polyglot.start(VERSION)

        polyglot.subscribe(
            polyglot.CUSTOMPARAMS,
            custom_params_handler,
        )

        polyglot.subscribe(
            polyglot.CONFIGDONE,
            config_done_handler,
        )

        polyglot.subscribe(
            polyglot.STOP,
            stop_handler,
        )

        polyglot.ready()

        if not config_ready.wait(timeout=30):
            raise TimeoutError(
                "Timed out waiting for initial configuration"
            )

        startup = StartupSync(polyglot)

        try:
            startup.install_profile()

            controller = Controller(polyglot, startup)
            controller.configure(pending_params)

            startup.add_node(controller)
            controller.start()

        finally:
            startup.close()

        polyglot.runForever()

    except (KeyboardInterrupt, SystemExit):
        pass

    except Exception:
        LOGGER.exception("Unhandled Sports Monitor exception")

    finally:
        if controller is not None:
            controller.shutdown()
