# B3 Docker Sandbox — 实现计划（最终修订版）

> 基线：`0399299` · **尚未批准 B3.0 编码**  
> 配套：`B3_ARCHITECTURE_REVIEW.md`

---

## 1. 目标

1. 宿主机 Agent 主循环 + 宿主机 LLM；工具仅经 Tool Executor 进 Attempt 容器。  
2. Claim + Gate 后 provision；`attempt_generation` fencing。  
3. 安全基线在**第一次项目工具命令前**强制（与真执行同批，不后置）。  
4. Attempt 持久化 resolved_mode / kind / fallback_*。  
5. 不重写 B4；不绕过 B1。

---

## 2. 分期（修订边界）

| 阶段 | 边界 | 必须包含 | 验收 |
| --- | --- | --- | --- |
| **B3.0** | Provider 抽象与配置 | mode 优先级；Attempt + `attempt_generation` 模型；resolved_* 字段；Local 等价钉扎；**ToolExecutor 接口草图** | UT：mode/Agent 不能改 mode；generation 单调 |
| **B3.1** | 真实 Docker 执行链路 + **最小安全门禁** | Claim 后 create/start；ToolExecutor 绑定 container；**每次工具校验 generation**；禁止 docker 模式下宿主机项目 Shell；**inspect 安全基线通过后才允许工具**；身份分层证据；去强制 local | Linux+Docker：bound id=inspect；无密钥进容器 |
| **B3.2** | 安全与降级策略加深 | `allow_local` 穷尽+审计；digest 强制选项；user 策略细化；seccomp profile 文档化 | 非法降级失败；审计齐全 |
| **B3.3** | 生命周期 / Attempt / 恢复 | 独立 workspace；STOP_FAILED；reclaim 七步；orphan；重启策略；DB↔Queue 对账 | 测试 R 系列 |
| **B3.4** | Linux+Docker 验收 | CI；Windows NOT_RUN；B1/B2/B4 回归 | DOCKER_PASS 诚实 |

**硬约束：** 不得合并「无安全 inspect 门禁的真工具执行」；B3.1 DoD 含安全基线前移。

---

## 3. Runtime 改造清单（显式）

| 项 | 文件（预计） | 说明 |
| --- | --- | --- |
| ToolExecutor | 新模块或 `sandbox.py` 包装 | 唯一项目命令出口；fence+container 绑定 |
| run_agent 注入 | `agent_runner.py` | docker 模式不用宿主机 Local 跑项目命令 |
| 平台 runner | `execution_runner.py` | Claim→Gate→provision→baseline→run_agent |
| 密钥剥离 | env 构造 | 不向容器传 API Key |
| 终态提交 | store/control | 带 generation 条件更新 |

---

## 4. 成功路径

```text
Gate → Attempt(PENDING, generation=N) → enqueue
→ claim → Gate → CLAIMED → resolve+persist mode identity
→ provision → inspect baseline → ToolExecutor.bind
→ Agent loop (host) + tools (container)
→ terminal (generation) → B4 complete → teardown
```

---

## 5. 确认门

本文与 Architecture / Test / Limitations 批准后，方可 B3.0 编码。
