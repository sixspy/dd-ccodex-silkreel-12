"""silkreel-12 争用失败测：泡沫挂绪锁双成须红（日志联抄争「泡沫挂绪锁双成」）。

同一只索绪锅的两个升正请求并发抢「泡沫挂绪锁:<锅>」：
只许一成一败，正式挂绪台账至多 +1；双成即红。
另置并发双请求脚本 scripts/race_sr_f12_foam.py 做进程级复现。
"""
from __future__ import annotations

import threading

import pytest

from backend import store

POT_CODE = "索绪锅-丑班-04"
LOCK_NAME = f"泡沫挂绪锁:{POT_CODE}"


@pytest.fixture()
def two_shadow_hangs_under_high_foam(client, auth):
    """泡沫达标状态下，同锅两条影子挂绪请求，等待并发升正争用。"""
    client.post(
        "/api/reeling/foam",
        headers=auth,
        json={"pot_code": POT_CODE, "foam_mm": 50.0, "shift_code": "丑班", "note": "达标"},
    ).raise_for_status()
    ids = []
    for code in ("绪头-竞-01", "绪头-竞-02"):
        r = client.post(
            "/api/reeling/hangs",
            headers=auth,
            json={"pot_code": POT_CODE, "thread_head_code": code, "shift_code": "丑班", "note": ""},
        )
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])
    return ids


def test_concurrent_promote_lock_never_double_wins(client, auth, two_shadow_hangs_under_high_foam):
    """双请求并发升正：泡沫挂绪锁不得双成，正式区只许增一行。"""
    results: list[dict] = []
    barrier = threading.Barrier(2)

    def worker(shadow_id: int):
        barrier.wait()
        r = client.post(f"/api/reeling/hangs/{shadow_id}/promote", headers=auth)
        results.append({"status": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text})

    threads = [threading.Thread(target=worker, args=(sid,)) for sid in two_shadow_hangs_under_high_foam]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    statuses = sorted(r["status"] for r in results)
    assert statuses == [200, 409], f"泡沫挂绪锁双成：{results}"

    conn = store.open_db()
    formal_n = conn.execute("SELECT COUNT(*) AS n FROM reel_formal_hangs").fetchone()["n"]
    shadow_n = conn.execute("SELECT COUNT(*) AS n FROM reel_shadow_hangs").fetchone()["n"]
    assert formal_n == 1
    assert shadow_n == 1

    wins = store.fetchall(
        conn,
        "SELECT outcome, COUNT(*) AS n FROM mutex_traces WHERE lock_name=? GROUP BY outcome",
        (LOCK_NAME,),
    )
    tally = {r["outcome"]: r["n"] for r in wins}
    assert tally.get("won") == 1
    assert tally.get("lost") == 1
    holders = store.fetchall(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (LOCK_NAME,))
    assert len(holders) <= 1
    conn.close()


def test_lock_name_is_exactly_foam_hang_lock(client, auth, two_shadow_hangs_under_high_foam):
    """互斥名锚定「泡沫挂绪锁」，不得换名借邻题锁。"""
    sid = two_shadow_hangs_under_high_foam[0]
    client.post(f"/api/reeling/hangs/{sid}/promote", headers=auth).raise_for_status()
    conn = store.open_db()
    names = {
        r["lock_name"]
        for r in store.fetchall(conn, "SELECT DISTINCT lock_name FROM mutex_traces")
    }
    conn.close()
    assert LOCK_NAME in names
    assert any(n.startswith("泡沫挂绪锁") for n in names)
