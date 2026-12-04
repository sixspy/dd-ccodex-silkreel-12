"""端到端冒烟：登录 → 泡沫过高 → 影子匣冻结 → 升正被拒 → 消泡 → 原子升正 → 总览只读 → 五页面可达。"""
import json
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:13401"


def req(method, path, token=None, payload=None):
    # 路径中的中文锅号须做百分号编码
    path = urllib.parse.quote(path, safe="/")
    data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=8) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


# 等待服务就绪
for _ in range(40):
    try:
        if urllib.request.urlopen(BASE + "/api/health", timeout=2).status == 200:
            break
    except OSError:
        import time
        time.sleep(0.25)


status, body = req("POST", "/api/login", payload={"login_name": "reeler", "password": "silk-demo"})
assert status == 200, body
tok = body["token"]
print("1. 登录核销 OK，角色", body["user"]["role_code"])

status, body = req("POST", "/api/reeling/foam", tok,
                   {"pot_code": "索绪锅-丑班-S", "foam_mm": 95.0, "shift_code": "丑班", "note": "夹具泡沫过高却挂新绪头"})
assert status == 200 and body["foam_too_high"] is True, body
print("2. 泡沫过高登记 OK，灯照实报高 can_hang =", body["can_hang"])

status, body = req("GET", "/api/reeling/pots/索绪锅-丑班-S/foam", tok)
assert body["can_hang"] is False and body["hang_gate_reason"] == "泡沫过高禁挂新绪头"
print("3. 索绪页读口无假绿：", body["hang_gate_reason"])

status, body = req("POST", "/api/reeling/hangs", tok,
                   {"pot_code": "索绪锅-丑班-S", "thread_head_code": "绪头-S-1", "shift_code": "丑班", "note": ""})
assert status == 200 and body["status"] == "影子冻结" and body["promoted"] == 0, body
sid = body["id"]
print("4. 高泡沫挂绪进影子匣冻结，shadow_id =", sid)

status, body = req("POST", f"/api/reeling/hangs/{sid}/promote", tok)
assert status == 400 and "泡沫" in body["detail"], body
print("5. 未齐套升正被拒（400）：", body["detail"])

status, body = req("POST", "/api/reeling/foam", tok,
                   {"pot_code": "索绪锅-丑班-S", "foam_mm": 60.0, "shift_code": "丑班", "note": "消泡"})
assert body["foam_too_high"] is False
status, formal = req("POST", f"/api/reeling/hangs/{sid}/promote", tok)
assert status == 200 and formal["source_shadow_id"] == sid, formal
print("6. 齐套后原子迁入正式区，formal_id =", formal["id"], "锁代次", formal["lock_generation"])

status, board = req("GET", "/api/reeling/hangs", tok)
assert board["formal_total"] == 1 and board["shadow_pending_total"] == 0, board
print("7. 落库边界：正式区 1 行、影子匣 0 行")

status, dash = req("GET", "/api/dashboard", tok)
assert dash["reeling"]["formal_total"] == 1
status, _ = req("POST", "/api/dashboard/reeling/hangs", tok, {"pot_code": "x"})
assert status == 404
print("8. 总览只读读板一致，且无代挂写口（404）")

for page in ("login", "index", "reeling", "hang", "cook"):
    with urllib.request.urlopen(f"{BASE}/{page}.html", timeout=8) as r:
        assert r.status == 200
print("9. 五页面（登录/总览/索绪/挂绪/煮茧）全部 200 可达")
print("ALL SMOKE CHECKS PASSED")
