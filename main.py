"""Decky backend: the transport adapter between the frontend and the `hotseat` core.

Every method runs the blocking core call in a worker thread, so a large save copy never stalls
Decky's event loop, and turns a `HotseatError` into `{"error": name, "message": ...}` (AGENTS.md →
Errors are values). Anything else is logged with its traceback and reported as UnexpectedError.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import decky

from hotseat.engine import Engine
from hotseat.errors import GameRunningError, HotseatError

# How long to wait after Steam reports the game closed for its last processes (wineserver,
# launchers) to exit before the end-of-session backup.
SESSION_END_WAIT_SECONDS = 90
SESSION_END_POLL_SECONDS = 2

Result = dict[str, Any]


class _DeckyLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        decky.logger.log(record.levelno, self.format(record))


def _wire_logging() -> None:
    logger = logging.getLogger("hotseat")
    if not any(isinstance(handler, _DeckyLogHandler) for handler in logger.handlers):
        logger.addHandler(_DeckyLogHandler())
    logger.setLevel(logging.INFO)


class Plugin:
    engine: Engine

    async def _call(self, operation: Callable[..., Result], *args: Any) -> Result:
        try:
            return await asyncio.to_thread(operation, *args)
        except HotseatError as error:
            decky.logger.info("%s: %s", error.name, error)
            return {"error": error.name, "message": str(error)}
        except Exception as error:  # noqa: BLE001 -- the frontend must get a value, never a stack
            decky.logger.exception("unexpected failure in %s", getattr(operation, "__name__", operation))
            return {"error": "UnexpectedError", "message": str(error)}

    # --- profiles and settings -------------------------------------------------------------

    async def get_overview(self) -> Result:
        return await self._call(self.engine.overview)

    async def add_profile(self, name: str) -> Result:
        return await self._call(self.engine.add_profile, name)

    async def rename_profile(self, profile_id: str, name: str) -> Result:
        return await self._call(self.engine.rename_profile, profile_id, name)

    async def remove_profile(self, profile_id: str) -> Result:
        return await self._call(self.engine.remove_profile, profile_id)

    async def set_active_profile(self, profile_id: str) -> Result:
        return await self._call(self.engine.set_active_profile, profile_id)

    async def set_agent(self, agent: str) -> Result:
        return await self._call(self.engine.set_agent, agent)

    # --- the session cycle -----------------------------------------------------------------

    async def prepare_launch(self, app_id: str, profile_id: str) -> Result:
        return await self._call(self.engine.prepare_launch, str(app_id), profile_id)

    async def session_ended(self, app_id: str) -> Result:
        app_id = str(app_id)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SESSION_END_WAIT_SECONDS
        while await asyncio.to_thread(self.engine.is_running, app_id):
            if loop.time() > deadline:
                error = GameRunningError("The game's processes didn't exit; skipped the end-of-session backup.")
                return {"error": error.name, "message": str(error)}
            await asyncio.sleep(SESSION_END_POLL_SECONDS)
        return await self._call(self.engine.session_ended, app_id)

    async def snapshot_now(self, app_id: str) -> Result:
        return await self._call(self.engine.snapshot_now, str(app_id))

    # --- games and discovery ---------------------------------------------------------------

    async def track_game(self, app_id: str, name: str) -> Result:
        return await self._call(self.engine.track_game, str(app_id), name)

    async def discover(self, app_id: str, source: str) -> Result:
        return await self._call(self.engine.discover, str(app_id), source)

    async def confirm_roots(self, app_id: str, paths: list[str], owner: str) -> Result:
        return await self._call(self.engine.confirm_roots, str(app_id), list(paths), owner)

    async def widen_candidate(self, app_id: str, path: str) -> Result:
        return await self._call(self.engine.widen_candidate, str(app_id), path)

    async def dismiss_candidate(self, app_id: str, path: str) -> Result:
        return await self._call(self.engine.dismiss_candidate, str(app_id), path)

    async def unmanage(self, app_id: str) -> Result:
        return await self._call(self.engine.unmanage, str(app_id))

    async def history(self, app_id: str, profile_id: str) -> Result:
        return await self._call(self.engine.history, str(app_id), profile_id)

    async def restore(self, app_id: str, profile_id: str, commit: str) -> Result:
        return await self._call(self.engine.restore, str(app_id), profile_id, commit)

    # --- lifecycle -------------------------------------------------------------------------

    async def _main(self) -> None:
        _wire_logging()
        self.engine = Engine(home=Path(decky.DECKY_USER_HOME))
        decky.logger.info("Hotseat ready; data in %s", self.engine.data_dir)

    async def _unload(self) -> None:
        decky.logger.info("Hotseat unloading")

    async def _uninstall(self) -> None:
        # Deliberately keeps ~/.local/share/hotseat: it holds every profile's saves (invariant S1).
        decky.logger.info("Hotseat uninstalled; the vault in %s was kept", self.engine.data_dir)
