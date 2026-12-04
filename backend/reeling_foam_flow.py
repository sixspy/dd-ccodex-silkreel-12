"""索绪泡沫服务：索绪锅泡沫簿与泡沫达标闸口径（silkreel-12）。

职责边界：
  - 只写 reel_foam_log（丑班只核本锅泡沫簿）；
  - 提供 foam_too_high / can_hang 的唯一读口径，索绪页与总览同源；
  - 不持有挂绪写口（挂绪写口在 reeling_hang_flow 的影子匣），
    禁止在本服务把过高刷成可挂假绿。
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store

# 泡沫层高限（mm）：超过即泡沫过高，禁挂新绪头
FOAM_LIMIT_MM = 80.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_too_high(foam_mm: float, limit_mm: float = FOAM_LIMIT_MM) -> bool:
    """达标闸唯一判定：高于阈值即过高，不接受邻题口径。"""
    return float(foam_mm) > float(limit_mm)


def record_foam(
    conn,
    *,
    pot_code: str,
    foam_mm: float,
    shift_code: str,
    note: str,
    actor: str,
) -> dict:
    """登记本锅泡沫簿一条读数（泡沫灯）。"""
    if foam_mm < 0:
        raise ValueError("泡沫层高不可为负")
    too_high = is_too_high(foam_mm)
    cur = conn.execute(
        """INSERT INTO reel_foam_log(
             pot_code, foam_mm, foam_limit_mm, foam_too_high,
             shift_code, operator, note, recorded_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            pot_code,
            float(foam_mm),
            FOAM_LIMIT_MM,
            1 if too_high else 0,
            shift_code,
            actor,
            note,
            _now(),
        ),
    )
    fid = cur.lastrowid
    store.write_journal(
        conn,
        actor,
        "reeling.foam",
        f"pot:{pot_code}",
        {
            "foam_id": fid,
            "foam_mm": float(foam_mm),
            "foam_too_high": too_high,
            "shift_code": shift_code,
        },
    )
    conn.commit()
    row = latest_foam(conn, pot_code)
    # 对外口径统一布尔，杜绝把 0/1 当灯色
    row["foam_too_high"] = bool(row["foam_too_high"])
    row["can_hang"] = not row["foam_too_high"]
    row["hang_gate_reason"] = (
        "泡沫过高禁挂新绪头" if row["foam_too_high"] else "泡沫达标可挂"
    )
    return row


def latest_foam(conn, pot_code: str) -> dict | None:
    return store.fetchone(
        conn,
        "SELECT * FROM reel_foam_log WHERE pot_code=? ORDER BY id DESC LIMIT 1",
        (pot_code,),
    )


def gate_for(conn, pot_code: str) -> dict:
    """某锅的泡沫达标闸口径：索绪页泡沫灯与挂绪戳同窗共用。"""
    row = latest_foam(conn, pot_code)
    if not row:
        return {
            "pot_code": pot_code,
            "foam_mm": None,
            "foam_limit_mm": FOAM_LIMIT_MM,
            "foam_too_high": False,
            "can_hang": False,
            "hang_gate_reason": "本锅泡沫簿无读数，禁挂新绪头",
            "recorded_at": None,
        }
    too_high = bool(row["foam_too_high"])
    return {
        "pot_code": pot_code,
        "foam_mm": row["foam_mm"],
        "foam_limit_mm": row["foam_limit_mm"],
        "foam_too_high": too_high,
        # 读口照实报：过高即不可挂，禁止假绿
        "can_hang": not too_high,
        "hang_gate_reason": "泡沫过高禁挂新绪头" if too_high else "泡沫达标可挂",
        "recorded_at": row["recorded_at"],
    }

def list_pot_codes(conn) -> list[str]:
    rows = store.fetchall(
        conn,
        "SELECT DISTINCT pot_code FROM reel_foam_log ORDER BY pot_code",
    )
    return [r["pot_code"] for r in rows]


def foam_board(conn) -> dict:
    pots = [gate_for(conn, code) for code in list_pot_codes(conn)]
    return {
        "foam_limit_mm": FOAM_LIMIT_MM,
        "high_pots": sum(1 for p in pots if p["foam_too_high"]),
        "pots": pots,
    }
