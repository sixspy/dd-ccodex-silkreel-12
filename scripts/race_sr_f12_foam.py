#!/usr/bin/env python3
"""并发双请求脚本 race_sr_f12_foam：进程级复现「泡沫挂绪锁」争用。

用法（在仓库根目录）：
    python scripts/race_sr_f12_foam.py

脚本自起一个隔离 uvicorn（临时 SQLite，不触碰 data/silkreel.db 与登录栈部署），
对同一只索绪锅的两条影子挂绪请求并发升正，断言：
  - 两个请求一成一败（409），禁止泡沫挂绪锁双成；
  - 正式挂绪台账恰好 +1，影子挂绪匣保留 1 条冻结。
退出码 0 表示互斥成立，非 0 表示复现到双成事故。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POT_CODE = "索绪锅-丑班-race"
LOCK_NAME = f"泡沫挂绪锁:{POT_CODE}"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _req(method: str, url: str, token: str | None = None, payload: dict | None = None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


def main() -> int:
    tmpdir = tempfile.mkdtemp(prefix="race_sr_f12_")
    db_path = Path(tmpdir) / "race_silkreel.db"
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, SILKREEL_DB=str(db_path), PYTHONPATH=str(ROOT))

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(60):
            try:
                status, _ = _req("GET", f"{base}/api/health")
                if status == 200:
                    break
            except OSError:
                time.sleep(0.25)
        else:
            out = server.stdout.read() if server.stdout else ""
            print("服务未就绪：\n" + out, file=sys.stderr)
            return 2

        status, body = _req(
            "POST",
            f"{base}/api/login",
            payload={"login_name": "reeler", "password": "silk-demo"},
        )
        assert status == 200, body
        token = body["token"]

        _req(
            "POST",
            f"{base}/api/reeling/foam",
            token,
            {"pot_code": POT_CODE, "foam_mm": 52.0, "shift_code": "丑班", "note": "race 达标"},
        )
        shadow_ids = []
        for code in ("绪头-race-01", "绪头-race-02"):
            status, body = _req(
                "POST",
                f"{base}/api/reeling/hangs",
                token,
                {"pot_code": POT_CODE, "thread_head_code": code, "shift_code": "丑班", "note": ""},
            )
            assert status == 200, body
            shadow_ids.append(body["id"])

        barrier = threading.Barrier(2)
        outcomes: list[tuple[int, dict]] = []

        def promote(shadow_id: int) -> None:
            barrier.wait()
            outcomes.append(
                _req("POST", f"{base}/api/reeling/hangs/{shadow_id}/promote", token)
            )

        threads = [threading.Thread(target=promote, args=(sid,)) for sid in shadow_ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        statuses = sorted(code for code, _ in outcomes)
        print(f"升正争用结果：{statuses}（明细 {outcomes}）")

        import sqlite3

        conn = sqlite3.connect(db_path)
        formal_n = conn.execute("SELECT COUNT(*) FROM reel_formal_hangs").fetchone()[0]
        shadow_n = conn.execute("SELECT COUNT(*) FROM reel_shadow_hangs").fetchone()[0]
        traces = conn.execute(
            "SELECT outcome, COUNT(*) FROM mutex_traces WHERE lock_name=? GROUP BY outcome",
            (LOCK_NAME,),
        ).fetchall()
        conn.close()
        print(f"正式区行数={formal_n} 影子匣行数={shadow_n} 锁痕迹={dict(traces)}")

        ok = statuses == [200, 409] and formal_n == 1 and shadow_n == 1 and dict(traces).get("won") == 1
        if ok:
            print("PASS：泡沫挂绪锁一成一败，无双成。")
            return 0
        print("FAIL：复现泡沫挂绪锁双成（或落库边界不符）。", file=sys.stderr)
        return 1
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
