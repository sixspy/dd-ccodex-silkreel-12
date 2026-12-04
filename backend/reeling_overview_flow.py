"""工序总览服务：索绪锅泡沫灯与挂绪戳同窗读板（silkreel-12）。

只读聚合，口径与索绪页同源（reeling_foam_flow.gate_for）：
  - 泡沫过高照实报 can_hang=False，禁止在聚合层刷假绿；
  - 不承载任何挂绪写口，禁止借总览代挂；
  - 挂绪戳分影子冻结数与正式挂绪数两栏，账实分离可断言。
"""
from __future__ import annotations

from backend import reeling_foam_flow, reeling_hang_flow, store


def pot_view(conn, pot_code: str) -> dict:
    gate = reeling_foam_flow.gate_for(conn, pot_code)
    counts = reeling_hang_flow.pot_hang_counts(conn, pot_code)
    return {
        "pot_code": pot_code,
        "foam_mm": gate["foam_mm"],
        "foam_limit_mm": gate["foam_limit_mm"],
        "foam_too_high": gate["foam_too_high"],
        "can_hang": gate["can_hang"],
        "hang_gate_reason": gate["hang_gate_reason"],
        "recorded_at": gate["recorded_at"],
        "shadow_pending": counts["shadow_pending"],
        "formal_hangs": counts["formal_hangs"],
    }


def reeling_page(conn) -> dict:
    """索绪页数据源：所有出现过的锅（泡沫簿或挂绪匣/台账中的并集）。"""
    codes = set(reeling_foam_flow.list_pot_codes(conn))
    for table in ("reel_shadow_hangs", "reel_formal_hangs"):
        rows = store.fetchall(conn, f"SELECT DISTINCT pot_code FROM {table}")
        codes.update(r["pot_code"] for r in rows)
    pots = [pot_view(conn, code) for code in sorted(codes)]
    return {
        "foam_limit_mm": reeling_foam_flow.FOAM_LIMIT_MM,
        "pots": pots,
    }


def reeling_dashboard_block(conn) -> dict:
    """总览看板块：只读，不含写口。"""
    page = reeling_page(conn)
    return {
        "foam_limit_mm": page["foam_limit_mm"],
        "pots": page["pots"],
        "formal_total": sum(p["formal_hangs"] for p in page["pots"]),
        "shadow_pending_total": sum(p["shadow_pending"] for p in page["pots"]),
    }
