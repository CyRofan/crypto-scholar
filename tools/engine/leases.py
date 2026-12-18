"""Task deadlines are derived from journal timestamps, never from the replay clock."""
from datetime import datetime, timedelta

from checks import fields, require

ACTIVE = ("planned", "dispatched", "running")
CLOSED = ("failed", "invalid", "expired", "cancelled", "superseded")
DEFAULT_SECONDS = 3600


def expired(task, now):
    deadline = task.get("lease_until")
    return bool(deadline and now and task["status"] in ACTIVE
                and datetime.fromisoformat(now) >= datetime.fromisoformat(deadline))


def start_lease(task, now, seconds):
    require(type(seconds) is int and 1 <= seconds <= 86400, "lease_seconds 须为 1–86400 的整数")
    require(isinstance(now, str), "任务租约缺少事件时间")
    moment = datetime.fromisoformat(now)
    require(moment.utcoffset() is not None, "任务时间必须包含时区")
    task.update(lease_seconds=seconds, lease_until=(moment+timedelta(seconds=seconds)).isoformat())


def renew(s, a, seal, *, contract, now, **kwargs):
    fields(a, "op task_id input_digest", "lease_seconds")
    task = s.get("tasks", {}).get(a["task_id"])
    require(contract >= 11 and task and task["status"] in ACTIVE, "仅活动任务可续租")
    require(task["input_digest"] == a["input_digest"], "任务输入已变")
    require(not expired(task, now), "任务租约已过期，先执行 recover", "E_STATE_LEASE_EXPIRED", field="task_id")
    start_lease(task, now, a.get("lease_seconds", task.get("lease_seconds", DEFAULT_SECONDS)))
