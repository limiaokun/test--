# B3.1a DEF-B31A-02 / OBS-B31A-03 — 独立 QA 报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-06  
> 产品代码修改：**无**  
> 验收 SHA：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 配套：[`B3_1A_DEF02_OBS03_QA_BASELINE.md`](./B3_1A_DEF02_OBS03_QA_BASELINE.md) · [`B3_1A_DEF02_OBS03_QA_MATRIX.json`](./B3_1A_DEF02_OBS03_QA_MATRIX.json)

---

## 最终结论（分项）

| 对象 | 结论 |
| --- | --- |
| **DEF-B31A-01**（Gate 默认可绕过） | **仍确认修复（CONFIRMED）** |
| **DEF-B31A-02**（拒绝无 Audit） | **关闭（CLOSED / CONFIRMED）** |
| **OBS-B31A-03**（locked 内部绕过） | **消除（ELIMINATED / CONFIRMED）** |
| **B3.1a 整体** | **CONDITIONAL PASS**（fencing/Gate/Audit 闭环；真实 Docker 生命周期仍 **NOT_RUN**，不扩大） |

干净 Worktree @ `86164a0`：独立套件 **19 passed**；Agent A DEF02 套件 **14 passed**；任务书回归聚合 **167 passed / 0 failed**；另跑 B3.1a independent **21 passed**。未改产品代码；未启动 B3.1b。

---

## 1. Worktree / 环境

| 项 | 值 |
| --- | --- |
| Worktree | `%TEMP%\b3-1a-def02-qa-86164a0` |
| HEAD | `86164a0d96ee7a4e731bad5d0e0654eeb0288b94` |
| `2d2e185` 祖先 | 是 |
| `dd0d1db` 祖先 | 是 |
| 起始 porcelain | 空 |
| Python / pytest | 3.13.14 / 8.4.2 |

```text
pytest tests/test_def_b31a_02_obs03_independent_qa.py \
       tests/test_def_b31a_02_obs03_apply_gate.py -v --tb=short
# → 33 passed in 83.88s

pytest <B1+B2+B2.1+B4+P0+B3.0+B3.1a+DEF01+DEF02> -v --tb=line
# → 167 passed in 345.53s

pytest tests/test_b3_1a_independent_qa.py -v --tb=line
# → 21 passed in 27.61s
```

---

## 2. DEF-B31A-02（Audit）

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| HTTP Apply 正确拒绝 | **PASSED** | 400 + `artifact_gate_rejected` |
| 公开 `apply_integration_patches` 拒绝 | **PASSED** | `ValueError: artifact_gate_rejected` |
| 两路径持久化 Audit | **PASSED** | Store + 原始 SQLite `audit_logs` |
| action/detail 可识别 Gate 拒绝 | **PASSED** | `integration.apply.denied` + `error_code` |
| 主体 / Tenant / Run / 原因 | **PASSED** | `actor_user_id`, `tenant_id`, `integration_run_id`, `rejection_reason` |
| 无 Patch 正文 / 凭据 | **PASSED** | detail 不含 diff / secret needles |
| 一次拒绝单条 Audit | **PASSED** | `len==1` |
| Audit 失败不伪装成功 | **PASSED** | mock `insert_audit_log` 抛错后仍拒绝且无 APPLIED |

---

## 3. OBS-B31A-03（内部防绕过）

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| HTTP / public / locked 运行时调用 | **PASSED** | 直接调用 `_apply_integration_patches_locked` 拒绝 |
| 无 Workspace 写入 / 无 APPLIED | **PASSED** | fingerprint / patch status |
| 拒绝 + Audit | **PASSED** | 同 DEF-02 |
| 不绕过 B2 Policy | **PASSED** | 合法三元组 + 取消 Decision → policy 拒绝码；非 artifact 旁路成功 |

静态审查仅补充：locked 含 `_enforce_apply_gates`。

---

## 4. 反向矩阵 + 合法 Apply

缺失 execution/attempt/generation、错配、错误/stale generation、RUNNING/FAILED/CANCELLED/TIMED_OUT/STOP_FAILED/RECLAIMING：**全部 PASSED**（文件指纹、PENDING、无成功 Apply Audit、Attempt/Execution 未因拒绝被改写为成功交付）。

合法当前 generation SUCCEEDED：**PASSED**（真实 `feat.txt` Apply）。

---

## 5. DEF-B31A-01 回归

无 Gate 关闭参数；无公开布尔旁路；缺失/错误/旧 generation/非 SUCCEEDED 拒绝；合法 SUCCEEDED 可 Apply；B2 Policy 仍在 Gate 之后强制 — **PASSED**。`test_def_b31a_01_independent_reverify` 本轮 **9 passed**（含原 Audit 项现已绿）。

---

## 6. 分套件回归统计

| 套件 | 结果 |
| --- | --- |
| B1 Policy（independent + gate） | **PASSED**（6+15） |
| B2 | **PASSED**（18+3） |
| B2.1 | **PASSED**（6+7） |
| B4 Assignment | **PASSED**（11+4+5） |
| P0 Validation | **PASSED**（9） |
| B3.0 foundation | **PASSED**（15） |
| B3.1a fencing | **PASSED**（18） |
| DEF-B31A-01 独立/Agent A | **PASSED**（9+8） |
| DEF-B31A-02 / OBS-03 Agent A | **PASSED**（14） |
| DEF-B31A-02 / OBS-03 独立 | **PASSED**（19） |
| **聚合（任务书列表）** | **167 passed / 0 failed** |
| B3.1a independent（额外） | **PASSED**（21） |

聚合无 FAILED → 本轮回归整体 **PASSED**（不得写成「133/1」式误报）。

---

## 7. 未执行 / 禁止扩大

| 项 | 状态 |
| --- | --- |
| 真实 Docker create/start/inspect/exec/kill/remove | **NOT_RUN** |
| DOCKER_PASS | **未给出** |
| B3.1b | **未启动** |

失败 / 阻塞：**无**。

---

## 8. 签收

- DEF-B31A-01：**CONFIRMED**（仍成立）  
- DEF-B31A-02：**CLOSED**  
- OBS-B31A-03：**ELIMINATED**  
- B3.1a 整体：**CONDITIONAL PASS**（无真实 Docker 证据）
