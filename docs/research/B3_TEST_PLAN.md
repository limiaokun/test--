# B3 Docker Sandbox — 测试计划（开发前 · 审查修订版）

> 基线：`0399299` · **批准编码前不实施**  
> 原则：Mock ≠ 真实 Docker；Windows 无 Docker 证据不得标 PASSED。

---

## 1. 分层策略

| 层 | 环境 | 用途 | 可否标隔离 PASSED |
| --- | --- | --- | --- |
| UT | 任意 OS | mode 优先级、fencing、禁非法降级、Provider 契约 | 否（非隔离） |
| IT-Mock | 任意 OS | CLI fixture；调用顺序、幂等、异常分支 | **否**（不得冒充真隔离） |
| IT-Real | **Linux + Docker** | create/start/kill/inspect/身份包 | 是 |
| E2E | Linux CI | Gate→claim→容器执行→Assignment | 是 |
| Win | Windows 10 | UT + require_docker 失败 | 真隔离 **NOT_RUN/BLOCKED** |

`pytest.mark.requires_docker`：无 Docker 的 job 记 **NOT_RUN**，禁止改 PASSED。

---

## 2. 基础矩阵（保留并扩展）

| ID | 场景 | 层 | 期望 |
| --- | --- | --- | --- |
| B3-UT-01 | `local_only` 不调 docker | UT | 无 docker 进程 |
| B3-UT-02 | `require_docker` + 无 engine | UT | `docker_unavailable`；不 local |
| B3-UT-03 | `allow_local` 仅允许列表内降级 + 审计 | UT | 审计存在；列表外失败 |
| B3-UT-04 | 平台 mode > BotConfig/Agent | UT | Agent 改 mode 无效 |
| B3-UT-05 | 安全失败不降级 | UT | start/seccomp/user 失败 ≠ local |
| B3-IT-SEC | inspect：cap-drop、非 root、network、read-only、无 sock | Real | 与基线一致 |
| B3-POL-01 | 撤销后 claim 拒绝且无容器 | Real/UT | B1；无 ifb 容器 |
| B3-B4-01/02 | 失败/成功映射 Assignment | IT | 状态机字面量不变 |
| B3-WIN-01 | Windows require_docker | UT | 失败码 |
| B3-E2E-01 | 平台路径真容器 | Real | 完整身份包 |

回归：B1（含 B11）、B4 独立、B2/B2.1、Combined。

---

## 3. 审查要求新增的真实 / 行为用例

| ID | 场景 | 层 | 期望 |
| --- | --- | --- | --- |
| B3-R-01 | 重复 Provision | Real | 同一 attempt **不**产生多个 Running 容器 |
| B3-R-02 | enqueue 失败 | UT/Mock | **无**运行中容器遗留 |
| B3-R-03 | Decision 撤销 | Real/IT | 不能 start Agent；无容器或未 start |
| B3-R-04 | Attempt1 失败后 Attempt2 | Real | **新** container_id；旧已 teardown |
| B3-R-05 | 旧 Worker 回调 | UT/IT | fencing 拒绝；不能覆盖新 Attempt 终态 |
| B3-R-06 | Lease reclaim | Real | 旧容器 kill/rm；execution TIMED_OUT |
| B3-R-07 | Docker kill 失败 | Mock/Real | **禁止**新写入 Attempt 同 workspace；STOP_FAILED |
| B3-R-08 | 服务重启 | Real | 识别孤儿 ifb 容器并清理/回收 |
| B3-R-09 | 安全参数 inspect | Real | 见安全基线表 |
| B3-R-10 | 命令绑定 Container ID | Real | `bound_executor_container_id` == 记录 == inspect |
| B3-R-11 | create 成功 start 失败 | Real | 容器被 rm；attempt 失败码 |
| B3-R-12 | Worker 崩溃 + lease | Real | reclaim 清理容器 |
| B3-R-13 | 镜像缺失 | Real | FAILED；require 不降级 |
| B3-R-14 | 身份包完整性 | Real | 含 execution/attempt/fencing/inspect/in-container 文件 |

---

## 4. Mock vs 真实 Docker

| 断言类型 | Mock 允许 | 真实 Docker 必须 |
| --- | --- | --- |
| 调用顺序、幂等、fencing 分支 | ✅ | 可选复验 |
| 「命令在容器内执行」 | ❌ 不得 PASSED | ✅ |
| inspect 安全参数 | 弱（字符串） | ✅ 真 inspect |
| orphan / kill | 部分 | ✅ |
| E2E / DoD 隔离 | ❌ | ✅ Linux CI |

报告中必须分列：**MOCK_PASS** vs **DOCKER_PASS** / **NOT_RUN**。

---

## 5. 身份证据（验收最低集）

`sandbox-identity.json`（或等价）须同时满足：

- DB attempt 行与文件字段一致  
- `docker inspect` 当时 Running（或终态收集时记录的快照）  
- `bound_executor_container_id` 一致  
- 容器内 identity 文件可读且 token 匹配  

仅 hostname 不同 → **不足**，不得标 PASSED。

---

## 6. CI

| Job | 内容 |
| --- | --- |
| `test-unit` | UT + 回归 + Mock IT |
| `test-docker-sandbox` | Linux + Docker：§3 真实项 |
| Windows | UT；requires_docker → NOT_RUN |

---

## 7. 反模式

- Mock 冒充 E2E/隔离 PASSED  
- Windows 假隔离  
- 非法降级 local 过测试  
- 弱化 B1/B11  
- 无 fencing 的重试复用旧容器
