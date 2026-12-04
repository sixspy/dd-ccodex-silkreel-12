"""挂绪台账服务：影子挂绪匣 → 正式挂绪台账的乙路径唯一写口（silkreel-12）。

写路径只能定一路（择乙，禁与甲并用）：
  1. 任何挂新绪头请求一律先写 reel_shadow_hangs（影子匣），正式区冻结不增行；
     泡沫过高时影子条目标记「影子冻结」，达标时为「待升正」，二者同匣不同态。
  2. 升正前复校本锅泡沫簿（丑班只核本锅泡沫簿）：未齐套则失败，正式区不增行。
  3. 齐套后持「泡沫挂绪锁:<锅>」在单个数据库事务内原子完成：
     插入 reel_formal_hangs + 影子条迁出，同成同败。
正式挂绪表不接受任何绕过影子匣的直写（即不实现甲路径直写口）。
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import reeling_foam_flow, reeling_lock_flow, store
from backend.policy import PolicyError


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_shadow(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM reel_shadow_hangs ORDER BY id DESC")


def list_formal(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM reel_formal_hangs ORDER BY id DESC")


def get_shadow(conn, shadow_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM reel_shadow_hangs WHERE id=?", (shadow_id,))


def request_hang(
    conn,
    *,
    pot_code: str,
    thread_head_code: str,
    shift_code: str,
    note: str,
    actor: str,
) -> dict:
    """挂绪请求统一进影子匣：唯一写口，不直写正式区，升正须另行显式触发。"""
    gate = reeling_foam_flow.gate_for(conn, pot_code)
    if gate["foam_mm"] is None:
        raise PolicyError("本锅泡沫簿无读数，禁止挂新绪头")
    frozen = bool(gate["foam_too_high"])
    status = "影子冻结" if frozen else "待升正"
    now = _now()
    try:
        cur = conn.execute(
            """INSERT INTO reel_shadow_hangs(
                 pot_code, thread_head_code, shift_code, operator,
                 note, status, promoted, created_at)
               VALUES (?,?,?,?,?,?,0,?)""",
            (pot_code, thread_head_code, shift_code, actor, note, status, now),
        )
    except Exception as exc:  # UNIQUE(pot_code, thread_head_code)
        conn.rollback()
        raise PolicyError(f"同锅绪头号重复或非法：{exc}") from exc
    shadow_id = cur.lastrowid
    store.write_journal(
        conn,
        actor,
        "reeling.hang_shadow",
        f"shadow_hang:{shadow_id}",
        {
            "pot_code": pot_code,
            "thread_head_code": thread_head_code,
            "foam_too_high": frozen,
            "status": status,
        },
    )
    conn.commit()
    # 无论泡沫高低，请求都只落在影子匣；正式区零增行，等待显式原子升正
    return get_shadow(conn, shadow_id)


def promote(conn, shadow_id: int, actor: str) -> dict:
    """齐套后持泡沫挂绪锁，把影子条原子迁入正式挂绪台账（单事务）。"""
    shadow = get_shadow(conn, shadow_id)
    if not shadow:
        raise LookupError("影子挂绪请求不存在")
    if shadow["promoted"]:
        raise PolicyError("该影子挂绪已升正，禁止重复迁入")

    gate = reeling_foam_flow.gate_for(conn, shadow["pot_code"])
    if gate["foam_mm"] is None:
        raise PolicyError("本锅泡沫簿无读数，禁止升正挂绪")
    if gate["foam_too_high"]:
        # 未齐套：事务失败，正式区不增行，影子条保持冻结
        raise PolicyError("索绪锅泡沫过高禁挂新绪头，影子挂绪冻结不得升正")

    lock_name = reeling_lock_flow.foam_hang_lock_name(shadow["pot_code"])
    # 争锁、复查、原子迁入在同一进程临界区内：落败者在写 won 前即收 409，杜绝双成。
    with reeling_lock_flow.thread_lock():
        # 落库级闸门随争锁一并判定：同锅已有正式挂绪则按落败处理（只记 lost）
        lock = reeling_lock_flow.acquire_atomic(
            conn,
            lock_name,
            actor,
            reject_if={
                "sql": "SELECT id FROM reel_formal_hangs WHERE pot_code=? LIMIT 1",
                "args": (shadow["pot_code"],),
            },
        )
        # 迁入事务：正式行插入与影子迁出同成同败（显式收口）
        try:
            conn.execute("BEGIN")
            # 持锁复查：影子条若已被前一个持锁人迁走，失败不增正式行
            if not get_shadow(conn, shadow_id):
                raise PolicyError("影子挂绪请求已被处理或不存在")
            promoted_at = _now()
            cur = conn.execute(
                """INSERT INTO reel_formal_hangs(
                     pot_code, thread_head_code, shift_code, operator,
                     source_shadow_id, lock_generation, note, promoted_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    shadow["pot_code"],
                    shadow["thread_head_code"],
                    shadow["shift_code"],
                    actor,
                    shadow_id,
                    lock["generation"],
                    shadow["note"],
                    promoted_at,
                ),
            )
            formal_id = cur.lastrowid
            conn.execute(
                "UPDATE reel_shadow_hangs SET promoted=1, formal_hang_id=?, status='已升正' WHERE id=?",
                (formal_id, shadow_id),
            )
            # 迁入后影子匣不再保留该条（冻结不动 → 原子迁出）
            conn.execute("DELETE FROM reel_shadow_hangs WHERE id=?", (shadow_id,))
            store.write_journal(
                conn,
                actor,
                "reeling.hang_promote",
                f"formal_hang:{formal_id}",
                {
                    "source_shadow_id": shadow_id,
                    "pot_code": shadow["pot_code"],
                    "thread_head_code": shadow["thread_head_code"],
                    "lock_name": lock_name,
                    "lock_generation": lock["generation"],
                },
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return store.fetchone(
        conn, "SELECT * FROM reel_formal_hangs WHERE id=?", (formal_id,)
    )


def pot_hang_counts(conn, pot_code: str) -> dict:
    formal_n = store.fetchone(
        conn,
        "SELECT COUNT(*) AS n FROM reel_formal_hangs WHERE pot_code=?",
        (pot_code,),
    )["n"]
    shadow_n = store.fetchone(
        conn,
        "SELECT COUNT(*) AS n FROM reel_shadow_hangs WHERE pot_code=?",
        (pot_code,),
    )["n"]
    return {"formal_hangs": formal_n, "shadow_pending": shadow_n}


def hang_board(conn) -> dict:
    formal = list_formal(conn)
    shadow = list_shadow(conn)
    return {
        "formal_total": len(formal),
        "shadow_pending_total": len(shadow),
        "formal_rows": formal[:60],
        "shadow_rows": shadow[:60],
    }
