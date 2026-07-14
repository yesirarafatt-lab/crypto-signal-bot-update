"""
Application entry point — wires DI container, starts bot/API/scheduler.

Supports running as a single all-in-one process (default, convenient for
local development outside Docker) or as a single component via
`--service {api,bot,scheduler}` (used by the per-service Docker containers,
so a crash in one component doesn't take down the others and each can be
scaled/restarted independently).
"""

from __future__ import annotations

import argparse
import asyncio
import signal
from pathlib import Path

import uvicorn

from src.api.app import create_app
from src.config.logger import get_logger, setup_logging
from src.config.settings import get_settings
from src.infrastructure.database.session import dispose_engine
from src.infrastructure.telegram import bot as telegram_bot_module
from src.scheduler import job_scheduler as job_scheduler_module

logger = get_logger(__name__)

_HEARTBEAT_INTERVAL_SECONDS = 20


def _touch_heartbeat(path: str) -> None:
    """Update the mtime of a heartbeat file consumed by the container's
    Docker HEALTHCHECK script (see docker/healthchecks/*.sh)."""
    Path(path).touch()


async def _heartbeat_loop(path: str) -> None:
    """Periodically touch a heartbeat file for as long as the calling task
    is alive, so an external HEALTHCHECK can detect a hung/dead process by
    the file going stale."""
    while True:
        _touch_heartbeat(path)
        await asyncio.sleep(_HEARTBEAT_INTERVAL_SECONDS)


async def _run_api_server() -> None:
    """Run the Dashboard API (FastAPI via uvicorn) until cancelled.

    Used for the all-in-one local dev process. The `api` Docker container
    instead runs Gunicorn directly (see docker/entrypoints/api-entrypoint.sh)
    for production-grade multi-worker serving; this path stays available so
    `python -m src.main --service api` also works without Gunicorn installed.
    """
    settings = get_settings()
    app = create_app()
    config = uvicorn.Config(
        app,
        host="0.0.0.0",  # noqa: S104 - intentional: containerized deployment target.
        port=8000,
        log_config=None,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    logger.info(
        "Starting Dashboard API on 0.0.0.0:8000 (environment=%s).", settings.environment
    )
    await server.serve()


async def _run_telegram_bot() -> None:
    """Run the Telegram bot until cancelled, touching a heartbeat file on
    every polling cycle so the container HEALTHCHECK can detect a hang."""
    builder = getattr(telegram_bot_module, "build_application", None)
    if builder is None:
        logger.warning(
            "src.infrastructure.telegram.bot.build_application() is not implemented "
            "yet; skipping the Telegram bot component."
        )
        return

    application = builder()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop("/tmp/bot_heartbeat"), name="bot-heartbeat"
    )
    async with application:
        await application.start()
        try:
            if application.updater is not None:
                await application.updater.start_polling()
            await asyncio.Event().wait()
        finally:
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            if application.updater is not None and application.updater.running:
                await application.updater.stop()
            await application.stop()


async def _run_scheduler() -> None:
    """Run the APScheduler job scheduler until cancelled, touching a
    heartbeat file periodically so the container HEALTHCHECK can detect a
    hang."""
    factory = getattr(job_scheduler_module, "create_scheduler", None)
    if factory is None:
        logger.warning(
            "src.scheduler.job_scheduler.create_scheduler() is not implemented yet; "
            "skipping the job scheduler component."
        )
        return

    scheduler = factory()
    scheduler.start()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop("/tmp/scheduler_heartbeat"), name="scheduler-heartbeat"
    )
    try:
        await asyncio.Event().wait()
    finally:
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)
        scheduler.shutdown(wait=False)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crypto Signal Bot entry point.")
    parser.add_argument(
        "--service",
        choices=["all", "api", "bot", "scheduler"],
        default="all",
        help=(
            "Which component to run in this process. 'all' (default) runs "
            "the API, Telegram bot, and scheduler concurrently in one "
            "process, for local/dev convenience. The per-service Docker "
            "containers each pass a single component so a crash in one "
            "doesn't take down the others."
        ),
    )
    return parser.parse_args()


async def _main(service: str) -> None:
    """Wire up logging and settings, then run the requested component(s)
    concurrently until a shutdown signal is received."""
    setup_logging()
    settings = get_settings()
    logger.info(
        "Starting %s v%s (environment=%s, service=%s).",
        settings.app_name,
        settings.app_version,
        settings.environment,
        service,
    )

    stop_event = asyncio.Event()

    def _handle_shutdown_signal(*_args: object) -> None:
        logger.info("Shutdown signal received.")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for signal_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, signal_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, _handle_shutdown_signal)
        except NotImplementedError:
            # add_signal_handler is unavailable on some platforms (e.g. Windows);
            # Ctrl+C still raises KeyboardInterrupt there, which asyncio.run
            # propagates and unwinds the tasks below via their `finally` blocks.
            pass

    component_runners = {
        "api": _run_api_server,
        "bot": _run_telegram_bot,
        "scheduler": _run_scheduler,
    }
    if service == "all":
        selected = component_runners.items()
    else:
        selected = [(service, component_runners[service])]

    tasks = [asyncio.create_task(runner(), name=name) for name, runner in selected]

    try:
        await stop_event.wait()
    finally:
        logger.info("Shutting down application components.")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await dispose_engine()
        logger.info("Shutdown complete.")


def main() -> None:
    """Synchronous process entry point, e.g. `python -m src.main` or
    `python -m src.main --service bot`."""
    args = _parse_args()
    asyncio.run(_main(args.service))


if __name__ == "__main__":
    main()
