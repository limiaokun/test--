# B3 Docker Sandbox — 实现计划（开发前 · 审查修订版）

> 基线：`0399299` · 状态：**架构方向认可 · 尚未批准编码**  
> 配套：`B3_ARCHITECTURE_REVIEW.md`（Claim 后 Provision、Attempt、Fencing）

---

## 1. 目标

1. Worker **Claim + Gate 之后**再 Docker provision（create/start）。  
2. Execution : Attempt : Container = 1 : N : N（每 Attempt 一容器）。  
3. Fencing token 防止旧 Worker 覆盖；Lease reclaim 必杀容器。  
4. 平台 `sandbox.mode` 优先；安全失败不降级 local。  
5. 完整身份证据；不重写 B4；不绕过 B1。

---

## 2. 分期边界（B3.0～B3.4）

| 阶段 | 边界 | 交付 | 验收焦点 |
| --- | --- | --- | --- |
| **B3.0** | Provider 抽象与配置 | 扩展 Provider；`platform.sandbox.mode`；平台优先于 BotConfig；Local 路径行为钉扎；Attempt/fencing 数据模型草落（可先表字段） | UT：mode 优先级；Agent 无法改 mode |
| **B3.1** | 真实 Docker 执行链路 | Claim 后 provision；create→start→bind→exec；identity 证据包；去掉强制 local（非 local_only） | Linux+Docker：bound container_id 一致 |
| **B3.2** | 安全与降级策略 | 安全基线强制；`sandbox_user` 校验；`allow_local` 穷尽列表+审计；digest 配置 | inspect 验证 cap/user/network/read-only；非法降级失败 |
| **B3.3** | 生命周期、Attempt 隔离、恢复 | 独立 attempt workspace；重试新容器；teardown/provision 幂等；orphan 扫描；kill 失败阻塞新写入；重启恢复策略 | 见测试计划 Attempt/Lease/Orphan 项 |
| **B3.4** | Linux+Docker 真实验收 | CI job；Windows BLOCKED/NOT_RUN 诚实；回归 B1/B2/B4 | Combined + requires_docker 绿 |

依赖顺序：B3.0 → B3.1 →（B3.2 可与 B3.1 尾部并行，但安全门禁必须在真执行合入前）→ B3.3 → B3.4。

---

## 3. 预计改动文件

| 文件 | 改动 |
| --- | --- |
| `platform/execution_environment.py` | Provider 完整契约 |
| `platform/sandbox_manager.py` | claim 后 create/start；teardown；orphan |
| `platform/execution_runner.py` / `queue.py` | Claim→Gate→provision→bind；禁强制 local |
| `platform/execution_control.py` | reclaim/cancel + fencing + kill 失败路径 |
| `platform/db.py` / `store.py` | Attempt / fencing / teardown_confirmed（按需） |
| `sandbox.py` / `config.py` | 安全基线、mode、user、digest |
| `tests/test_b3_*.py` | 见测试计划 |
| **不改** | B4 状态机语义；B1 Gate 结论语义 |

---

## 4. 成功路径时序（修订）

```text
Gate → Execution+Attempt(PENDING) → enqueue（无容器）
→ claim → Gate → fencing 校验
→ prepare workspace → docker create/start
→ verify_identity → run_agent（绑定该 container_id）
→ 终态 → B4 complete → teardown 幂等
```

---

## 5. 与 Assignment

- Provision 失败：attempt/execution 终态 → B4 complete 映射。  
- 重试：新 Attempt + 新容器；旧 Attempt 须 teardown_confirmed 或 fence 失效。  
- Cancel：cancel_execution → teardown（kill）。

---

## 6. 回滚

- `local_only` / `allow_local`（审计）。  
- 禁止 catch-all 改 local。

---

## 7. 不做

K8s / DinD / gVisor；Agent 提权；自动 Merge/Deploy；Mock 冒充 E2E；改写 B4 CONDITIONAL PASS。

---

## 8. 确认门

本计划与 Architecture / Test / Limitations 审查通过后，方可 **B3.0** 编码。
