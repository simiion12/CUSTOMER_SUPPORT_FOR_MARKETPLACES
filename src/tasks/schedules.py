from __future__ import annotations

from collections.abc import Callable
from typing import TypedDict

from arq import cron
from arq.cron import CronJob

from src.core.config import settings
from src.tasks.jobs import dispatch_emitter


class ScheduleConfig(TypedDict, total=False):
    fn: Callable
    enabled: bool
    hour: int | set[int]
    minute: int | set[int]
    second: int | set[int]
    day: int | set[int]
    weekday: int | str | set
    month: int | set[int]
    run_at_startup: bool
    timeout: int | float | None
    max_tries: int
    unique: bool
    environment_overrides: dict[str, ScheduleConfig]


SCHEDULES: list[ScheduleConfig] = [
    {
        "fn": dispatch_emitter,
        "hour": 9,
        "minute": 30,
        "unique": True,
        "enabled": True,
        "environment_overrides": {"development": {"enabled": False}, "staging": {"enabled": False}},
    },
]


def _resolve(schedule: dict) -> CronJob | None:
    config = {**schedule}
    overrides = config.pop("environment_overrides", {})
    config.update(overrides.get(settings.environment, {}))

    if not config.pop("enabled", True):
        return None

    fn = config.pop("fn")
    return cron(fn, **config)


CRON_JOBS: list[CronJob] = list(filter(None, map(_resolve, SCHEDULES)))
