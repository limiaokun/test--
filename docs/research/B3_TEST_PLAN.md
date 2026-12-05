# B3 Docker Sandbox — 测试计划（最终修订版）

> 基线：`0399299` · Mock ≠ 真实 Docker · **批准前不编码**

---

## 1. 分层

| 层 | 用途 | 可标 DOCKER_PASS |
| --- | --- | --- |
| UT | mode、generation、状态机、禁宿主机命令策略 | 否 |
| IT-Mock | 顺序/幂等/fencing/reclaim 步骤 | 否 |
| IT-Real / E2E | Linux+Docker | 是 |
| Win | UT；真隔离 NOT_RUN | 否 |

---

## 2. Runtime / 边界用例

| ID | 场景 | 期望 |
| --- | --- | --- |
| B3-RT-01 | docker 模式项目命令不走宿主机 Shell | 无宿主机 cwd 副作用；仅 docker exec |
| B3-RT-02 | 每次工具调用带错 generation | 拒绝执行 |
| B3-RT-03 | ToolExecutor 绑错 container_id | 拒绝 |
| B3-RT-04 | 容器 env 无 API Key | inspect/config 断言 |
| B3-RT-05 | 安全 baseline 未过禁止工具 | 无 exec 成功 |
| B3-RT-06 | LLM 调用在宿主机 | 网络/进程证据或 mock 边界 |

---

## 3. 状态 / 孤儿 / Reclaim

| ID | 场景 | 期望 |
| --- | --- | --- |
| B3-ST-01 | enqueue 失败 | 无容器；Attempt 失败态 |
| B3-ST-02 | Claim Gate 拒绝 | 无容器；job failed |
| B3-ST-03 | DB↔Queue 孤儿 job/attempt | 对账修复 |
| B3-R-01 | 重复 provision | 单 Running 容器 |
| B3-R-04 | Attempt2 新容器 | 新 id；旧 teardown |
| B3-R-05 | 旧 Worker 终态 | generation 拒绝 |
| B3-R-06 | Reclaim 七步顺序 | fence→kill→inspect→teardown_confirmed→B4→job |
| B3-R-07 | Kill 失败 → STOP_FAILED | 无 Artifact 交付；禁新写入 |
| B3-R-08 | 重启孤儿容器 | 清理 |
| B3-R-10 | bound==DB==inspect | 一致 |
| B3-ID-01 | 仅容器内自写 ID | **不足**；不得单独 PASSED |

另保留：mode 降级穷尽、B1/B4/B2 回归、Combined、Windows NOT_RUN。

---

## 4. 身份证据

权威：Engine inspect + DB + bound_container_id。  
辅助：容器内文件。  
报告分列 MOCK_PASS / DOCKER_PASS / NOT_RUN。

---

## 5. 反模式

- 无 baseline 就跑真工具  
- Mock 冒充隔离  
- 弱化 B1  
- 同 Attempt 中途 Docker↔Local
