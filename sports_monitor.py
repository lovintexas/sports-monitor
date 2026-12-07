#!/usr/bin/env python3
"""Sports Monitor PG3x plugin."""

import time
import threading
from queue import Queue, Empty
from concurrent.futures import Future
import json
import os
import sys
import subprocess
from pathlib import Path
from copy import deepcopy

import udi_interface
import markdown2

from sports_engine import SportsEngine
from sports_team import SportsTeam
from sports_startup import StartupSync
from sports_deletion import DeletionSync
from sports_config import (
    configured_teams,
    team_address,
    add_team,
    rename_team,
    remove_team,
)
from sports_config_sync import ConfigSync
from sports_config_bridge import start_bridge

LOGGER = udi_interface.LOGGER

VERSION = "1.2.0"


class Controller(udi_interface.Node):

    id = "sportsctrl"

    drivers = [
        {"driver": "ST", "value": 0, "uom": 25},
        {"driver": "GV1", "value": 0, "uom": 56},
        {"driver": "GV2", "value": 0, "uom": 56},
        {"driver": "GV3", "value": 0, "uom": 56},
        {"driver": "GV4", "value": 0, "uom": 151},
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
        self.deletion = DeletionSync(polyglot)
        self._first_publish = True
        self.engine = SportsEngine()
        self.params = {}
        self.team_nodes = {}

        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._pending = set()
        self._operations = Queue()
        self._config_lock = threading.Lock()
        self._states_lock = threading.Lock()
        self._states = {}
        self._worker = None

    def configure(self, params):
        self.params = dict(params or {})
        LOGGER.info("Sports Monitor configuration received")

    def add_configured_team(self, team):
        league = team["league"]
        team_id = team["id"]
        name = team["name"]
        key = (league, team_id)

        if key in self.team_nodes:
            raise ValueError("Team is already monitored")

        address = team_address(league, team_id)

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
        self.engine.add_team(league, team_id)

        with self._lock:
            self.team_nodes[key] = node

        LOGGER.info(
            "Added team %s (%s/%s), address=%s",
            name, league, team_id, address,
        )

        return node

    def start(self):
        if self._worker and self._worker.is_alive():
            return

        for team in configured_teams(self.params):
            if not team["valid"]:
                LOGGER.warning(
                    "Invalid team configuration in slot %s: %s",
                    team["slot"], team.get("error"),
                )
                continue

            key = (team["league"], team["id"])

            if key in self.team_nodes:
                LOGGER.warning("Duplicate team: %s", key)
                continue

            self.add_configured_team(team)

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

    def add_team_live(self, config_sync, request):
        with self._config_lock:
            params = config_sync.snapshot(timeout=15)

            updated, team = add_team(
                params,
                request.get("league"),
                request.get("id"),
                request.get("name"),
            )

            key = (team["league"], team["id"])

            if key in self.team_nodes:
                raise ValueError("Team is already monitored")

            config_sync.save(self.poly, updated, timeout=15)

            try:
                node = self.add_configured_team(team)
            except Exception:
                LOGGER.exception(
                    "Team saved but node registration failed: %s",
                    team["name"],
                )
                raise RuntimeError(
                    "Configuration saved, but IoX node registration "
                    "failed. Restart Sports Monitor to retry."
                )

            self.request_poll(key)
            self.publish_states()

            LOGGER.info("Live team addition completed: %s", node.name)

            return {
                **team,
                "added": True,
                "restart_required": False,
                "poll_queued": True,
            }

    def rename_team_live(self, config_sync, request):
        with self._config_lock:
            address = request.get("address")
            name = request.get("name")

            params = config_sync.snapshot(timeout=15)
            updated, team = rename_team(params, address, name)

            key = (team["league"], team["id"])
            node = self.team_nodes.get(key)

            if node is None:
                raise ValueError("Live team node not found")

            if node.address != address:
                raise ValueError("Team node identity mismatch")

            old_name = node.name

            if updated != params:
                config_sync.save(self.poly, updated, timeout=15)

            if old_name != team["name"]:
                self.poly.renameNode(address, team["name"])

                if node.name != team["name"]:
                    raise RuntimeError(
                        "Configuration saved, but local node rename "
                        "failed. Restart Sports Monitor to retry."
                    )

            self.publish_states()

            LOGGER.info(
                "Renamed team %s to %s (%s)",
                old_name, team["name"], address,
            )

            return {
                **team,
                "old_name": old_name,
                "renamed": True,
                "restart_required": False,
            }

    def remove_team_live(self, config_sync, address):
        with self._config_lock:
            params = config_sync.snapshot(timeout=15)
            updated, team = remove_team(params, address)

            key = (team["league"], team["id"])
            node = self.team_nodes.get(key)

            if node is None:
                raise ValueError("Live team node not found")

            if node.address != address:
                raise ValueError("Team node identity mismatch")

            try:
                self.deletion.delete_node(address)
            except Exception:
                LOGGER.exception(
                    "Node deletion could not be confirmed: %s",
                    address,
                )

                if address not in self.poly.nodes_internal:
                    with self._lock:
                        self.team_nodes.pop(key, None)
                        self._pending.discard(key)

                    self.engine.remove_team(*key)
                    self.publish_states()

                raise RuntimeError(
                    "Deletion could not be confirmed. Configuration "
                    "retained. Restart Sports Monitor to recover."
                )

            with self._lock:
                self.team_nodes.pop(key, None)
                self._pending.discard(key)

            self.engine.remove_team(*key)
            self.publish_states()

            try:
                config_sync.save(self.poly, updated, timeout=15)
            except Exception:
                LOGGER.exception(
                    "Node deleted but configuration save failed"
                )
                raise RuntimeError(
                    "IoX node deleted, but configuration save could "
                    "not be confirmed. Refresh configuration before "
                    "restarting or retrying."
                )

            LOGGER.info(
                "Live team removal completed: %s (%s)",
                team["name"], address,
            )

            return {
                **team,
                "deleted": True,
                "restart_required": False,
            }

    def submit_operation(self, callback, *args, **kwargs):
        if self._stop.is_set():
            raise RuntimeError("Sports Monitor is stopping")

        if self._worker is None or not self._worker.is_alive():
            raise RuntimeError("Sports Monitor worker is unavailable")

        future = Future()

        self._operations.put(
            (future, callback, args, kwargs)
        )

        self._wake.set()
        return future

    def process_operations(self):
        while not self._stop.is_set():
            try:
                future, callback, args, kwargs = (
                    self._operations.get_nowait()
                )
            except Empty:
                break

            try:
                if future.set_running_or_notify_cancel():
                    try:
                        result = callback(*args, **kwargs)
                    except Exception as exc:
                        LOGGER.exception(
                            "Sports Monitor operation failed"
                        )
                        future.set_exception(exc)
                    else:
                        future.set_result(result)
            finally:
                self._operations.task_done()

    def _run(self):
        LOGGER.info("Sports Monitor worker started")

        while not self._stop.is_set():
            self._wake.clear()

            try:
                self.process_operations()

                with self._lock:
                    pending = list(self._pending)
                    self._pending.clear()

                for key in pending:
                    if self._stop.is_set():
                        break
                    if key in self.team_nodes:
                        self.engine.poll_team(key, force=True)

                if self._stop.is_set():
                    break

                self.engine.tick()
                self.publish_states()

            except Exception:
                LOGGER.exception("Sports Monitor worker error")

            self._wake.wait(timeout=1)

        LOGGER.info("Sports Monitor worker stopped")

    def get_states(self):
        """Return a consistent snapshot for the web interface."""
        with self._states_lock:
            return deepcopy(self._states)

    def poll_address(self, address):
        """Queue an immediate poll for a configured team."""
        with self._lock:
            for key, node in self.team_nodes.items():
                if node.address == address:
                    self._pending.add(key)
                    self._wake.set()
                    return {"queued": True, "address": address}

        raise ValueError("Unknown team node")

    def publish_states(self):
        snapshots = {}
        online_count = 0
        offline_count = 0
        last_success = 0

        for key, node in self.team_nodes.items():
            state = self.engine.get_team_state(key)

            # Keep full season schedules in the polling engine.
            # The web dashboard only needs summary and selected games.
            web_state = {
                name: value
                for name, value in state.items()
                if name != "schedule"
            }

            schedule = state.get("schedule")

            web_state["schedule"] = (
                {
                    name: value
                    for name, value in schedule.items()
                    if name != "games"
                }
                if schedule is not None
                else None
            )

            snapshots[node.address] = {
                "address": node.address,
                "name": node.name,
                **deepcopy(web_state),
            }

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

        with self._states_lock:
            self._states = snapshots

        connection = (
            2 if online_count else
            1 if offline_count else 0
        )

        self.setDriver("ST", connection)
        self.setDriver("GV1", len(self.team_nodes))
        self.setDriver("GV2", online_count)
        self.setDriver("GV3", last_success)
        self.setDriver("GV4", last_success)

        if self._first_publish:
            self.reportDrivers()
            self._first_publish = False

    def query(self, command=None):
        self.reportDrivers()

        with self._lock:
            nodes = list(self.team_nodes.values())

        for node in nodes:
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
    startup = None
    pending_params = {}
    config_ready = threading.Event()
    config_sync = ConfigSync()
    config_bridge = None
    web_process = None
    web_watchdog_stop = threading.Event()
    web_watchdog_thread = None

    def start_web_editor():
        global web_process

        if web_process is not None and web_process.poll() is None:
            return

        base = Path(__file__).resolve().parent

        identity = {
            "uuid": polyglot.uuid,
            "profileNum": str(polyglot.profileNum),
        }

        path = base / "sports_identity.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(identity))
        os.chmod(temporary, 0o600)
        subprocess.run(
            ["/bin/setfacl", "-m", "u:eisyui:r:allow", str(temporary)],
            check=True,
        )
        temporary.replace(path)

        log_dir = base / "logs"
        log_dir.mkdir(exist_ok=True)

        with (log_dir / "sports_web.log").open("a") as output:
            web_process = subprocess.Popen(
                [sys.executable, str(base / "sports_web.py")],
                cwd=str(base),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                env={
                    **os.environ,
                    "SPORTS_MANAGED_WEB": "1",
                    "PYTHONUNBUFFERED": "1",
                },
            )

        LOGGER.info(
            "Started Sports Monitor HTTPS editor (PID %s)",
            web_process.pid,
        )

    def web_watchdog():
        while not web_watchdog_stop.wait(5):
            try:
                if web_process is None or web_process.poll() is not None:
                    LOGGER.warning(
                        "Sports Monitor HTTPS editor unavailable; restarting"
                    )
                    start_web_editor()
            except Exception:
                LOGGER.exception("HTTPS editor watchdog error")

    def start_web_watchdog():
        global web_watchdog_thread

        web_watchdog_stop.clear()
        web_watchdog_thread = threading.Thread(
            target=web_watchdog,
            name="SportsWebWatchdog",
            daemon=True,
        )
        web_watchdog_thread.start()
        LOGGER.info("HTTPS editor watchdog started")

    def stop_web_watchdog():
        web_watchdog_stop.set()

        if web_watchdog_thread is not None:
            web_watchdog_thread.join()

    def stop_web_editor():
        global web_process

        stop_web_watchdog()

        if web_process is None:
            return

        if web_process.poll() is None:
            web_process.terminate()
            try:
                web_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                web_process.kill()
                web_process.wait()

        web_process = None

    def restart_plugin():
        def perform_restart():
            time.sleep(1)
            polyglot.send({"restart": {}}, "system")

        threading.Thread(
            target=perform_restart,
            daemon=True,
        ).start()

        return {"restarting": True}

    def stop_bridge():
        global config_bridge

        if config_bridge is not None:
            config_bridge.shutdown()
            config_bridge.server_close()
            config_bridge = None

            path = Path(__file__).resolve().parent / "sports_config.sock"
            if path.is_socket():
                path.unlink()


    def custom_params_handler(params):
        global pending_params

        pending_params = dict(params or {})
        config_sync.update(pending_params)

        if controller is not None:
            controller.configure(pending_params)

    def config_done_handler():
        config_sync.mark_ready()
        config_ready.set()
        LOGGER.info("Initial PG3x configuration received")

    def stop_handler():
        stop_web_editor()
        stop_bridge()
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

        configuration_help = Path(__file__).resolve().parent / "configdoc.md"
        if configuration_help.is_file():
            cfgdoc = markdown2.markdown_path(str(configuration_help))
            polyglot.setCustomParamsDoc(cfgdoc)

        polyglot.ready()

        if not config_ready.wait(timeout=30):
            raise TimeoutError(
                "Timed out waiting for initial configuration"
            )

        startup = StartupSync(polyglot)

        startup.install_profile()

        controller = Controller(polyglot, startup)
        controller.configure(pending_params)

        startup.add_node(controller)
        controller.start()

        config_bridge = start_bridge(
            Path(__file__).resolve().parent,
            config_sync,
            polyglot,
            restart_callback=restart_plugin,
            states_callback=controller.get_states,
            poll_callback=controller.poll_address,
            add_callback=lambda request: controller.submit_operation(
                controller.add_team_live, config_sync, request
            ).result(),
            rename_callback=lambda request: controller.submit_operation(
                controller.rename_team_live, config_sync, request
            ).result(),
            delete_callback=lambda address: controller.submit_operation(
                controller.remove_team_live, config_sync, address
            ).result(),

        )

        LOGGER.info("Sports Monitor configuration bridge started")

        start_web_editor()
        start_web_watchdog()

        polyglot.runForever()

    except (KeyboardInterrupt, SystemExit):
        pass

    except Exception:
        LOGGER.exception("Unhandled Sports Monitor exception")

    finally:
        stop_web_editor()
        stop_bridge()
        if controller is not None:
            controller.shutdown()

        if controller is not None:
            controller.deletion.close()

        if startup is not None:
            startup.close()
