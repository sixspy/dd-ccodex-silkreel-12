"""锁争用服务：「泡沫挂绪锁」原子获取与释放（silkreel-12）。

既有 mutex.acquire 是「先 SELECT 再 UPSERT」的读改写，并发下存在双成窗口；
本部署为单进程、单 SQLite 连接（app._CONN，check_same_thread=False），
sqlite3 的事务状态挂在连接上，跨线程显式 BEGIN 会互相踩踏。

本服务双层防护：
  - 进程内 threading.Lock 把争锁临界区串行化，杜绝同连接跨线程语句交错双成；
  - SQLite mutex_holders 仍是持久权威（锁名、持有者、代次、TTL 与 won/lost 痕迹落库），
    多进程/多实例再叠加 TTL 与 holder 判定兜底。
落败只记痕迹，不得继续写正式行。
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from backend import store

FOAM_HANG_LOCK_PREFIX = "泡沫挂绪锁"

# 进程内临界区锁：串行化同一连接上的争锁读改写与原子迁入（非重入，整段临界）
_THREAD_LOCK = threading.Lock()


def foam_hang_lock_name(pot_code: str) -> str:
    return f"{FOAM_HANG_LOCK_PREFIX}:{pot_code}"


def _trace(conn, lock_name: str, actor: str, outcome: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
        (lock_name, actor, outcome, now.isoformat()),
    )


def acquire_atomic(
    conn,
    lock_name: str,
    actor: str,
    ttl_seconds: int = 120,
    *,
    reject_if: dict | None = None,
) -> dict:
    """在调用方持有的进程临界区内原子获取锁；争用落败抛 409，禁止双成。

    注意：本函数不自取 thread_lock，调用方须先持有 thread_lock()，
    避免可重入锁提前释放造成临界区破口。

    reject_if: 可选落库级闸门 {"sql": ..., "args": (...)}，命中行即按落败处理
    （只记 lost，不写 won），用于同账号重入同名锁时仍能拒绝同锅重复迁入。
    """
    now = datetime.now(timezone.utc)
    held = store.fetchone(
        conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,)
    )
    blocked = bool(
        held
        and held["holder"] != actor
        and datetime.fromisoformat(held["expires_at"]) > now
    )
    if not blocked and reject_if is not None:
        blocked = store.fetchone(conn, reject_if["sql"], reject_if.get("args", ())) is not None
    if blocked:
        with conn:
            _trace(conn, lock_name, actor, "lost", now)
        raise HTTPException(status_code=409, detail="泡沫挂绪锁被占用，争用落败")

    generation = (int(held["generation"]) + 1) if held else 1
    expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
    with conn:
        # 单语句 UPSERT，持锁人收敛为唯一行
        conn.execute(
            """
            INSERT INTO mutex_holders(lock_name, holder, generation, expires_at)
            VALUES (?,?,?,?)
            ON CONFLICT(lock_name) DO UPDATE SET
              holder=excluded.holder,
              generation=excluded.generation,
              expires_at=excluded.expires_at
            """,
            (lock_name, actor, generation, expires_at),
        )
        _trace(conn, lock_name, actor, "won", now)
    return {
        "lock_name": lock_name,
        "holder": actor,
        "generation": generation,
        "expires_at": expires_at,
    }


def release(conn, lock_name: str, actor: str) -> dict:
    """在调用方持有的进程临界区内释放锁。"""
    with conn:
        conn.execute(
            "DELETE FROM mutex_holders WHERE lock_name=? AND holder=?",
            (lock_name, actor),
        )
    return {"ok": True}


def thread_lock() -> threading.Lock:
    """进程临界区锁：挂绪升正把争锁与原子迁入整段包住。"""
    return _THREAD_LOCK
