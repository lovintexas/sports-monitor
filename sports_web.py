"""Sports Monitor HTTPS configuration interface."""

import json
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic
from pydantic import BaseModel

from sports_config_bridge import request_bridge
from espn_api import ESPNClient, LEAGUES

BASE = Path(__file__).resolve().parent
IDENTITY_FILE = BASE / "sports_identity.json"
from sports_config import MAX_TEAMS, configured_teams

from contextlib import asynccontextmanager
import asyncio
import signal


@asynccontextmanager
async def web_lifespan(app):
    from sports_auth import ensure_backup_access
    try:
        ensure_backup_access(BASE)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Warning: unable to grant eisy-ui backup access: {exc}")

    original_parent = os.getppid()

    async def monitor_parent():
        # A manually launched editor has no managed parent to monitor.
        if os.environ.get("SPORTS_MANAGED_WEB") != "1":
            return

        while True:
            await asyncio.sleep(2)

            if os.getppid() != original_parent:
                os.kill(os.getpid(), signal.SIGTERM)
                return

    task = asyncio.create_task(monitor_parent())

    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=web_lifespan
)

from urllib.parse import urlsplit
from fastapi.responses import JSONResponse

@app.middleware("http")
async def csrf_protection(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if not origin:
            return JSONResponse(
                {"detail": "Origin header required"}, status_code=403
            )

        try:
            parsed = urlsplit(origin)
            expected = request.headers.get("host", "")
            valid = (
                parsed.scheme == "https"
                and parsed.netloc == expected
                and parsed.path == ""
                and parsed.query == ""
                and parsed.fragment == ""
                and parsed.username is None
                and parsed.password is None
            )
        except ValueError:
            valid = False

        if not valid:
            return JSONResponse(
                {"detail": "Invalid request origin"}, status_code=403
            )

    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


security = HTTPBasic()
lock = threading.Lock()

from fastapi import Request, Response
from sports_auth import read_credentials, check_password
from sports_sessions import (
    create_session, validate_session,
    revoke_session, revoke_all_sessions,
)

SESSION_COOKIE = "sports_session"


def authenticate(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    # Background inventory polling must not extend the session.
    refresh = request.headers.get("X-User-Activity") == "1"

    if not validate_session(token, refresh=refresh):
        raise HTTPException(401, "Login required")


class LoginRequest(BaseModel):
    username: str
    password: str


class InitialSetupRequest(BaseModel):
    password: str
    confirm: str


@app.post("/api/auth/setup")
def setup_admin(data: InitialSetupRequest):
    from sports_auth import create_initial_password

    if data.password != data.confirm:
        raise HTTPException(400, "Passwords do not match")

    try:
        create_initial_password(BASE, data.password)
    except ValueError as ex:
        raise HTTPException(400, str(ex))

    return {"ok": True}


@app.post("/api/auth/login")
def login(data: LoginRequest, response: Response):
    stored = read_credentials(BASE)

    if (
        stored is None
        or not secrets.compare_digest(data.username, "admin")
        or not check_password(data.password, *stored)
    ):
        raise HTTPException(401, "Invalid username or password")

    token = create_session()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    revoke_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return {"ok": True}


@app.post("/api/auth/heartbeat", dependencies=[Depends(authenticate)])
def auth_heartbeat(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not validate_session(token, refresh=True):
        raise HTTPException(401, "Session expired")
    return {"ok": True}


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str


@app.post("/api/auth/change", dependencies=[Depends(authenticate)])
def change_admin_password(data: PasswordChangeRequest):
    from sports_auth import change_password

    if data.new_password != data.confirm_password:
        raise HTTPException(400, "New passwords do not match")

    try:
        change_password(
            BASE,
            data.current_password,
            data.new_password,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))

    revoke_all_sessions()
    return {"ok": True}


class PasswordRecoveryRequest(BaseModel):
    code: str
    new_password: str
    confirm_password: str


RECOVERY_INTERVAL = 5
_recovery_last_attempt = 0.0
_recovery_lock = threading.Lock()


@app.post("/api/auth/recover")
def recover_admin_password(data: PasswordRecoveryRequest):
    global _recovery_last_attempt
    from sports_auth import complete_recovery

    with _recovery_lock:
        now = time.monotonic()
        if now - _recovery_last_attempt < RECOVERY_INTERVAL:
            raise HTTPException(
                429, "Please wait 5 seconds before trying again"
            )
        _recovery_last_attempt = now

    if data.new_password != data.confirm_password:
        raise HTTPException(400, "New passwords do not match")

    try:
        complete_recovery(
            BASE,
            data.code,
            data.new_password,
        )
    except ValueError:
        raise HTTPException(
            400, "Invalid or expired recovery code, or invalid password"
        )

    revoke_all_sessions()
    return {"ok": True}


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {
        "configured": read_credentials(BASE) is not None,
        "authenticated": validate_session(
            request.cookies.get(SESSION_COOKIE)
        ),
    }


@app.get("/", response_class=HTMLResponse)
@app.get("/editor", response_class=HTMLResponse)
def editor_page():
    identity = json.loads(IDENTITY_FILE.read_text())
    profile = str(identity.get("profileNum", ""))

    if not profile.isascii() or not profile.isdigit():
        raise HTTPException(503, "Invalid plugin slot number")

    command = (
        f"sudo -u plugin_{profile} /usr/local/bin/python3 "
        f"/var/eisyui/ns/plugin_{profile}/sports_auth.py reset"
    )

    page = (BASE / "sports_editor.html").read_text(encoding="utf-8")
    return HTMLResponse(
        page.replace("__RECOVERY_COMMAND__", command)
    )


# Sports Monitor API

espn = ESPNClient()


@app.get("/api/leagues", dependencies=[Depends(authenticate)])
def get_leagues():
    return [
        {"id": league, "name": info[1], "sport": info[0]}
        for league, info in LEAGUES.items()
    ]


@app.get("/api/teams/{league}", dependencies=[Depends(authenticate)])
def discover_teams(league: str):
    if league not in LEAGUES:
        raise HTTPException(400, "Unsupported league")

    try:
        return espn.get_teams(league)
    except Exception as exc:
        raise HTTPException(502, f"ESPN request failed: {exc}")


@app.get("/api/config", dependencies=[Depends(authenticate)])
def get_configuration():
    try:
        params = request_bridge(BASE, "read")
    except Exception as exc:
        raise HTTPException(503, str(exc))

    identity = json.loads(IDENTITY_FILE.read_text())
    profile = str(identity.get("profileNum", ""))

    if not profile.isascii() or not profile.isdigit():
        raise HTTPException(503, "Invalid plugin slot number")

    teams = configured_teams(params)

    for team in teams:
        if team.get("valid") and team.get("address"):
            team["iox_address"] = (
                f"n{int(profile):03d}_{team['address']}"
            )

    return {
        "teams": teams,
        "max_teams": MAX_TEAMS,
    }


@app.get("/api/states", dependencies=[Depends(authenticate)])
def get_states():
    try:
        return request_bridge(BASE, "get_states")
    except Exception as exc:
        raise HTTPException(503, str(exc))


class AddTeamRequest(BaseModel):
    league: str
    id: str
    name: str


@app.post("/api/config/add", dependencies=[Depends(authenticate)])
def add_configured_team(data: AddTeamRequest):
    try:
        return request_bridge(
            BASE,
            "add_team",
            params={
                "league": data.league,
                "id": data.id,
                "name": data.name,
            },
            timeout=300,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


class RenameTeamRequest(BaseModel):
    address: str
    name: str


@app.post("/api/config/rename", dependencies=[Depends(authenticate)])
def rename_configured_team(data: RenameTeamRequest):
    try:
        return request_bridge(
            BASE,
            "rename_node",
            params={
                "address": data.address,
                "name": data.name,
            },
            timeout=300,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


class RemoveTeamRequest(BaseModel):
    address: str


@app.post("/api/config/remove", dependencies=[Depends(authenticate)])
def remove_configured_team(data: RemoveTeamRequest):
    try:
        return request_bridge(
            BASE,
            "delete_node",
            address=data.address,
            timeout=300,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


class PollRequest(BaseModel):
    address: str


@app.post("/api/poll", dependencies=[Depends(authenticate)])
def poll_team(data: PollRequest):
    try:
        return request_bridge(
            BASE, "poll_team", address=data.address
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/restart", dependencies=[Depends(authenticate)])
def restart_plugin():
    try:
        return request_bridge(BASE, "restart_ns")
    except Exception as exc:
        raise HTTPException(503, str(exc))


if __name__ == "__main__":
    identity = json.loads(IDENTITY_FILE.read_text())
    profile = str(identity.get("profileNum", ""))

    if not profile.isdigit():
        raise RuntimeError("Invalid PG3x profile number")

    cert = BASE / f"plugin_{profile}.cert"
    key = BASE / f"plugin_{profile}.key"

    if not cert.is_file() or not key.is_file():
        raise RuntimeError(f"HTTPS certificate or key missing for slot {profile}")

    from sports_https_gateway import serve as serve_gateway

    async def run_servers():
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=18770,
            ssl_certfile=str(cert),
            ssl_keyfile=str(key),
            timeout_keep_alive=3,
            timeout_graceful_shutdown=2,
            access_log=False
        )
        server = uvicorn.Server(config)

        uvicorn_task = asyncio.create_task(server.serve())
        gateway_task = None

        try:
            while not server.started:
                if uvicorn_task.done():
                    await uvicorn_task
                    raise RuntimeError("Uvicorn stopped before startup")
                await asyncio.sleep(0.05)

            gateway_task = asyncio.create_task(serve_gateway())

            done, pending = await asyncio.wait(
                (uvicorn_task, gateway_task),
                return_when=asyncio.FIRST_COMPLETED
            )

            for task in done:
                await task

        finally:
            if gateway_task is not None:
                gateway_task.cancel()
                await asyncio.gather(gateway_task, return_exceptions=True)

            server.should_exit = True
            await asyncio.gather(uvicorn_task, return_exceptions=True)

    asyncio.run(run_servers())
