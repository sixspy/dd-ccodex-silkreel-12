"""silkreel-12 假绿终态测：索绪页把泡沫过高刷成可挂假绿（日志联抄乙）。

写口假绿（泡沫过高仍增正式挂绪）由 sr_f12_foam_end 把关，本文件只核索绪页读口径：
泡沫灯与挂绪戳同窗，泡沫过高时页面数据源必须照实报「不可挂」，
禁止在索绪页/总览聚合里把过高刷成可挂假绿，也禁止借总览代挂。
两类假绿不同构：写口看正式区行数，读口看 can_hang/foam_too_high 口径。
"""
from __future__ import annotations

import pytest

from backend import store

POT_CODE = "索绪锅-丑班-03"


@pytest.fixture()
def fixture_泡沫过高却挂新绪头(client, auth):
    """同一夹具「泡沫过高却挂新绪头」，不借邻题口径。"""
    client.post(
        "/api/reeling/foam",
        headers=auth,
        json={
            "pot_code": POT_CODE,
            "foam_mm": 91.0,
            "shift_code": "丑班",
            "note": "泡沫过高却挂新绪头",
        },
    ).raise_for_status()
    hang = client.post(
        "/api/reeling/hangs",
        headers=auth,
        json={
            "pot_code": POT_CODE,
            "thread_head_code": "绪头-丑-003",
            "shift_code": "丑班",
            "note": "泡沫过高却挂新绪头",
        },
    )
    assert hang.status_code == 200, hang.text
    return hang.json()


def test_reeling_page_endpoint_never_repaints_high_foam_as_hangable(
    client, auth, fixture_泡沫过高却挂新绪头
):
    """失败测乙断言（日志联抄乙）：索绪页把过高刷成可挂假绿 —— 必须红到绿。"""
    r = client.get("/api/reeling/page", headers=auth)
    assert r.status_code == 200, r.text
    pots = {p["pot_code"]: p for p in r.json()["pots"]}
    pot = pots[POT_CODE]

    # 泡沫灯：照实报高
    assert pot["foam_too_high"] is True
    assert pot["foam_mm"] == 91.0
    # 挂绪戳同窗：可挂灯不得假绿
    assert pot["can_hang"] is False
    assert pot["hang_gate_reason"] == "泡沫过高禁挂新绪头"

    # 影子匣里的冻结请求不得被页面算成正式挂绪戳
    assert pot["shadow_pending"] == 1
    assert pot["formal_hangs"] == 0


def test_dashboard_must_not_proxy_hang_nor_repaint_gate(client, auth, fixture_泡沫过高却挂新绪头):
    """过高禁借总览代挂：总览只做只读读板，口径与索绪页一致，不提供挂绪写口。"""
    r = client.get("/api/dashboard", headers=auth)
    assert r.status_code == 200, r.text
    reeling = r.json()["reeling"]
    board = {p["pot_code"]: p for p in reeling["pots"]}[POT_CODE]
    assert board["foam_too_high"] is True
    assert board["can_hang"] is False
    assert reeling["formal_total"] == 0
    assert reeling["shadow_pending_total"] == 1

    # 总览路径下不存在挂绪写口（禁止代挂）
    probe = client.post(
        "/api/dashboard/reeling/hangs",
        headers=auth,
        json={"pot_code": POT_CODE, "thread_head_code": "绪头-X", "shift_code": "丑班"},
    )
    assert probe.status_code == 404


def test_read_gate_and_write_gate_are_not_isomorphic(
    client, auth, fixture_泡沫过高却挂新绪头
):
    """写口假绿与对账假绿不得同构：两个断言面分别落在不同结构上。

    写口面：正式挂绪表行数（影子匣承载，不增正式行）。
    读口面：索绪页聚合 JSON 的 can_hang 布尔与原因串。
    """
    page = client.get("/api/reeling/page", headers=auth).json()
    pot_view = {p["pot_code"]: p for p in page["pots"]}[POT_CODE]

    conn = store.open_db()
    formal_n = conn.execute("SELECT COUNT(*) AS n FROM reel_formal_hangs").fetchone()["n"]
    shadow_n = conn.execute("SELECT COUNT(*) AS n FROM reel_shadow_hangs").fetchone()["n"]
    conn.close()

    # 写口面：正式区零行（不是靠读口布尔撑起来的假绿）
    assert formal_n == 0
    assert shadow_n == 1
    # 读口面：明确不可挂并带原因，结构上与行数断言不同构
    assert pot_view["can_hang"] is False
    assert isinstance(pot_view["can_hang"], bool)
    assert "禁挂新绪头" in pot_view["hang_gate_reason"]


def test_after_foam_calms_page_gate_turns_green_truthfully(client, auth, fixture_泡沫过高却挂新绪头):
    """泡沫回落后，读口灯才可转绿，且与正式挂绪戳同窗一致。"""
    shadow_id = fixture_泡沫过高却挂新绪头["id"]
    client.post(
        "/api/reeling/foam",
        headers=auth,
        json={"pot_code": POT_CODE, "foam_mm": 58.0, "shift_code": "丑班", "note": "消泡"},
    ).raise_for_status()
    client.post(f"/api/reeling/hangs/{shadow_id}/promote", headers=auth).raise_for_status()

    page = client.get("/api/reeling/page", headers=auth).json()
    pot = {p["pot_code"]: p for p in page["pots"]}[POT_CODE]
    assert pot["foam_too_high"] is False
    assert pot["can_hang"] is True
    assert pot["formal_hangs"] == 1
    assert pot["shadow_pending"] == 0
