"""silkreel-12 主链路终态测：索绪锅泡沫过高禁挂新绪头（乙路径·影子挂绪匣）。

指纹「丑班索绪锅泡沫过高却挂新绪头」，夹具「泡沫过高却挂新绪头」。
写路径只许一路：挂绪请求先进影子挂绪匣，泡沫达标后持「泡沫挂绪锁」原子迁入正式区；
禁止泡沫达标闸与正式写行的同事务直写（甲路径）并用。
落库边界可断言：影子匣行数与正式挂绪台账行数分别计数。
"""
from __future__ import annotations

import os

import pytest

from backend import store

FOAM_LIMIT_MM = 80.0
POT_CODE = "索绪锅-丑班-01"
SHADOW_SQL = "SELECT COUNT(*) AS n FROM reel_shadow_hangs"
FORMAL_SQL = "SELECT COUNT(*) AS n FROM reel_formal_hangs"


def _conn():
    return store.open_db()


@pytest.fixture()
def fixture_泡沫过高却挂新绪头(client, auth):
    """夹具「泡沫过高却挂新绪头」：丑班本锅泡沫簿先落一条超限读数，再请求挂新绪头。"""
    foam = client.post(
        "/api/reeling/foam",
        headers=auth,
        json={
            "pot_code": POT_CODE,
            "foam_mm": 96.5,
            "shift_code": "丑班",
            "note": "泡沫过高却挂新绪头",
        },
    )
    assert foam.status_code == 200, foam.text
    hang = client.post(
        "/api/reeling/hangs",
        headers=auth,
        json={
            "pot_code": POT_CODE,
            "thread_head_code": "绪头-丑-001",
            "shift_code": "丑班",
            "note": "泡沫过高却挂新绪头",
        },
    )
    assert hang.status_code == 200, hang.text
    return {"foam": foam.json(), "hang": hang.json()}


def test_foam_gate_reports_high_truthfully(client, auth, fixture_泡沫过高却挂新绪头):
    """索绪页口径：泡沫灯必须照实报高，禁止把过高刷成可挂假绿。"""
    r = client.get(f"/api/reeling/pots/{POT_CODE}/foam", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pot_code"] == POT_CODE
    assert body["foam_mm"] == 96.5
    assert body["foam_too_high"] is True
    assert body["foam_limit_mm"] == FOAM_LIMIT_MM
    assert body["can_hang"] is False


def test_high_foam_hang_lands_in_shadow_box_not_formal_ledger(
    client, auth, fixture_泡沫过高却挂新绪头
):
    """失败测甲断言（日志联抄甲）：泡沫过高仍增正式挂绪 —— 必须红到绿。

    乙路径下泡沫过高的挂绪请求只许进影子挂绪匣，正式挂绪栏冻结不增行。
    """
    conn = _conn()
    assert conn.execute(FORMAL_SQL).fetchone()["n"] == 0
    shadow_n = conn.execute(SHADOW_SQL).fetchone()["n"]
    assert shadow_n == 1
    row = store.fetchone(conn, "SELECT * FROM reel_shadow_hangs LIMIT 1")
    assert row["pot_code"] == POT_CODE
    assert row["thread_head_code"] == "绪头-丑-001"
    assert row["status"] == "影子冻结"
    assert row["promoted"] == 0
    conn.close()


def test_shadow_request_frozen_while_foam_still_high(client, auth, fixture_泡沫过高却挂新绪头):
    """未齐套（泡沫仍过高）申请升正：事务失败，正式区依旧零行，影子匣保留冻结。"""
    shadow_id = fixture_泡沫过高却挂新绪头["hang"]["id"]
    blocked = client.post(f"/api/reeling/hangs/{shadow_id}/promote", headers=auth)
    assert blocked.status_code == 400
    assert "泡沫" in blocked.json()["detail"]
    conn = _conn()
    assert conn.execute(FORMAL_SQL).fetchone()["n"] == 0
    assert conn.execute(SHADOW_SQL).fetchone()["n"] == 1
    conn.close()


def test_promote_is_atomic_after_foam_returns_to_limit(client, auth, fixture_泡沫过高却挂新绪头):
    """齐套（泡沫回落达标）后持泡沫挂绪锁原子迁入：正式区 +1、影子匣 -1，同笔原子。"""
    shadow_id = fixture_泡沫过高却挂新绪头["hang"]["id"]
    calmed = client.post(
        "/api/reeling/foam",
        headers=auth,
        json={"pot_code": POT_CODE, "foam_mm": 62.0, "shift_code": "丑班", "note": "消泡达标"},
    )
    assert calmed.status_code == 200, calmed.text
    assert calmed.json()["foam_too_high"] is False

    promoted = client.post(f"/api/reeling/hangs/{shadow_id}/promote", headers=auth)
    assert promoted.status_code == 200, promoted.text
    formal = promoted.json()
    assert formal["pot_code"] == POT_CODE
    assert formal["thread_head_code"] == "绪头-丑-001"
    assert formal["source_shadow_id"] == shadow_id

    conn = _conn()
    assert conn.execute(FORMAL_SQL).fetchone()["n"] == 1
    assert conn.execute(SHADOW_SQL).fetchone()["n"] == 0
    ledger = store.fetchone(conn, "SELECT * FROM reel_formal_hangs LIMIT 1")
    assert ledger["thread_head_code"] == "绪头-丑-001"
    assert ledger["pot_code"] == POT_CODE
    conn.close()


def test_normal_foam_hang_uses_the_same_single_shadow_then_promote_path(client, auth):
    """写路径只能定一路：泡沫达标也不得绕过影子匣直写正式区（禁止甲乙两路并用）。"""
    client.post(
        "/api/reeling/foam",
        headers=auth,
        json={"pot_code": "索绪锅-丑班-02", "foam_mm": 55.0, "shift_code": "丑班", "note": "达标"},
    ).raise_for_status()
    hang = client.post(
        "/api/reeling/hangs",
        headers=auth,
        json={
            "pot_code": "索绪锅-丑班-02",
            "thread_head_code": "绪头-丑-002",
            "shift_code": "丑班",
            "note": "达标挂绪",
        },
    )
    assert hang.status_code == 200, hang.text
    # 达标请求同样先进影子匣（待升正），不直写正式区
    assert hang.json()["promoted"] == 0
    assert hang.json()["status"] == "待升正"
    conn = _conn()
    assert conn.execute(SHADOW_SQL).fetchone()["n"] == 1
    assert conn.execute(FORMAL_SQL).fetchone()["n"] == 0
    conn.close()

    # 唯一升正口：持泡沫挂绪锁原子迁入
    promoted = client.post(f"/api/reeling/hangs/{hang.json()['id']}/promote", headers=auth)
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["source_shadow_id"] == hang.json()["id"]
    conn = _conn()
    # 全库只有一条正式行，且影子匣无残留：唯一写口是影子匣→原子迁入
    assert conn.execute(FORMAL_SQL).fetchone()["n"] == 1
    assert conn.execute(SHADOW_SQL).fetchone()["n"] == 0
    conn.close()


def test_promotion_writes_journal_and_mutex_trace(client, auth, fixture_泡沫过高却挂新绪头):
    """锁争用留痕：升正须经过「泡沫挂绪锁」，痕迹与流水账可核。"""
    shadow_id = fixture_泡沫过高却挂新绪头["hang"]["id"]
    client.post(
        "/api/reeling/foam",
        headers=auth,
        json={"pot_code": POT_CODE, "foam_mm": 60.0, "shift_code": "丑班", "note": "达标"},
    ).raise_for_status()
    client.post(f"/api/reeling/hangs/{shadow_id}/promote", headers=auth).raise_for_status()

    conn = _conn()
    traces = store.fetchall(
        conn,
        "SELECT lock_name, outcome FROM mutex_traces WHERE lock_name LIKE '泡沫挂绪锁%'",
    )
    assert any(t["outcome"] == "won" for t in traces)
    journals = store.fetchall(conn, "SELECT verb FROM event_journal")
    verbs = {j["verb"] for j in journals}
    assert "reeling.foam" in verbs
    assert "reeling.hang_shadow" in verbs
    assert "reeling.hang_promote" in verbs
    conn.close()
