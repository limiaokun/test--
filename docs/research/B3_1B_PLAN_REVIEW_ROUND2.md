# B3.1b 实施计划 — 第二轮独立复审报告

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 前次结论：**REJECTED**  
> 本轮对象：修订版 `B3_1B_IMPLEMENTATION_PLAN.md` + Dependency / Inspect Mapping / Host I/O / Test Matrix  
> 状态输入：`PLAN_REVISION_READY_FOR_REVIEW`  
> **本轮：** 未改产品代码 · 未执行真实 Docker · 不自行批准编码

证据类型：`[S]` 基线源码 · `[D]` 修订设计 · `[T]` 已有自动化 · `[P]` 计划测试（未跑） · `[U]` 未验证

---

## 总体意见

**REJECTED — 仍不得进入编码。**

修订版对前次多项缺口做了**实质补强**（非仅加章节）：

| 前次主题 | 修订评价 |
| --- | --- |
| GAP-A ER / `queue_delivery_id` | **大体闭环**（§2 + Dependency Map） |
| GAP-B create/bind Name+labels 恢复 | **大体闭环**（§3）；API 失败≠空列表仍弱 |
| GAP-C 停止确认 ≫ 新 Writer / SUCCEEDED | **时序大体闭环**（§4/§6）；但 **Worker 身份 fencing 未补** |
| GAP-D 方案 B 物理隔离 | **闭环**（§5 + Host I/O） |
| GAP-E 终态排序 | **闭环**（§6） |
| GAP-F Inspect 映射 | **大幅改善**；Namespace/DeviceRequests/Sysctls/限额范围仍缺 |
| GAP-G Host I/O | **大体闭环** |
| GAP-H Tool 超时持锁 | **设计闭环**；原子性表述不足 |
| GAP-T1 测试行 | **计划层补齐**（NEW-01..18）；全部 NOT_RUN |

但对照本轮强制复核 **R1 / R2**，仍存在**未控制 Critical**：

1. **无独立 Worker fencing 身份**（`claim_owner` / claim_epoch / 不可复用 claim_token 未进入 ToolExecutor / `acquire_permit` 同事务校验）。同 `attempt_id`+不可变 `generation`+已恢复的 `container_id` 下，旧 Worker 请求可继续通过执行闸。  
2. **`claim_attempt` 仅 `PENDING→CLAIMED`**（`[S]` `b3/claim.py`），与「崩溃恢复续跑同 Attempt」组合**无法闭环**；状态机未逐态写清原 Worker 续跑 / 新 Worker 接管 / 必须先 Reclaim / 永久禁重启。

文档增加与 GAP 编号勾销**不能**替代上述闭环。详见矩阵 Round2。

---

## R1：Worker 所有权与旧 Worker fencing — **Critical / 阻断**

### 文档与源码

| 项 | 位置 |
| --- | --- |
| generation 同行不可变 | Plan §2.3 `[D]` |
| Reclaim 同 Attempt/generation | Plan §2.4 / §4.2 `[D]` |
| Name/labels 恢复 | Plan §3.2 `[D]` |
| ToolExecutor 校验列表 | Plan §7.1 `[D]`：`attempt_id` / `generation` / `bound_container_id` / `tools_armed` / `RUNNING` |
| 现有 Claim | `[S]` `issue_fix_bot/platform/b3/claim.py`：`claim_owner` 仅在 PENDING CAS 写入 |
| 现有 Permit | `[S]` `permit.acquire_permit`：校验 generation/status/tools_armed/**不**校验 `claim_owner` |

### 逐问判定

| # | 问题 | 判定 |
| --- | --- | --- |
| 1 | Worker A 丢权后，B 能否接管同一 Attempt？ | **设计未定义可执行接管 CAS**。`claim_attempt` 不能接管非 PENDING；§4.2 写「新 generation Attempt」与 §2.6「同 Attempt 崩溃恢复」冲突。 |
| 2 | B 接管后，A 原 request 能否过 ToolExecutor？ | **能（在 A 仍持有匹配 gen+container_id+RUNNING+armed 时）**。§7.1 **无** `claim_owner` / claim_token 检查。 |
| 3 | 同 container_id 恢复/再 start 后，旧 Worker 可否继续发令？ | **可以**，只要 Attempt 仍 RUNNING/armed 且 gen/container 未变。恢复算法重绑同一逻辑身份，不使旧 Worker 凭证失效。 |
| 4 | ToolExecutor 是否检查 claim_owner / claim_epoch / claim_token？ | **否** `[D]` §7.1；`[S]` acquire 亦不查 claim_owner。 |
| 5 | 所有权转移是否在 Permit 同事务校验？ | **否**。无转移算法；Permit 事务不含 owner fencing。 |

### 安全影响

在 **generation 同行不可变** 前提下，仅靠 generation fencing **无法**区分「合法当前 Worker」与「已失权但仍持旧请求上下文的 Worker」。  
停止确认可限制**旧 exec 进程**，但不能阻止失权 Worker 在 Attempt 仍 RUNNING 时发起**新的** `docker exec`（若 tools_armed 仍为 1）。

### 验收测试

矩阵有 NEW-07/08（旧 exec / 写隔离），**无**「失权 Worker 持旧 request 发起新 Tool 必须拒绝」行；无 claim_token 轮换测试。`[P]` 不足。

### 是否阻止编码

**是（Critical）。**

---

## R2：重复投递与恢复状态机 — **Critical / 阻断**

### 文档与源码

| 项 | 位置 |
| --- | --- |
| `ensure_attempt_for_job` | Plan §2.5 `[D]` |
| `claim_attempt` | Plan §2.5 调用；`[S]` 仅 `status='PENDING'` |
| 场景表 | Plan §2.6 `[D]` |
| Attempt 状态图 | Plan §8 `[D]`（过粗） |

### 逐状态核对（设计清晰度）

| 状态 | 原 Worker 续跑 | 新 Worker 接管 | 须先 Reclaim | 同 delivery 永久禁重启 | 计划是否写清 |
| --- | --- | --- | --- | --- | --- |
| PENDING | Claim 竞争 | CAS 一胜 | 否 | 否 | 部分（Claim） |
| CLAIMED | **意图**崩溃续跑 | **未定义** | 未定义 | 否 | **否** — `claim_attempt` 会失败 |
| PROVISIONING | 意图 recover 容器 | **未定义** | 未定义 | 否 | **否** |
| RUNNING | 意图同 Attempt | **未定义** | 与 §4.2「新 gen」冲突 | 否 | **否** |
| RECLAIMING | 禁止新 Tool | 禁止 | 进行中 | 视结果 | 部分 |
| SUCCEEDED | 否 | 否 | — | **是**（默认） | 是（TERMINAL_NON_RETRYABLE） |
| STOP_FAILED | 否 | 否 | — | **是** | 是 |
| CANCELLED | 否 | 否 | — | **是** | 是 |
| FAILED | ? | ? | ? | **未定**（未列入 NON_RETRYABLE） | **否** — `REUSE_OR_SKIP_POLICY` 空 |

### 关键矛盾

```text
§2.5/§2.6：existing CLAIMED/RUNNING → return existing → claim_attempt(...)
[S] claim_attempt: WHERE status='PENDING'  →  对 CLAIMED/RUNNING 恒失败
§2.5：if not claim.ok: FAIL_CLOSED; 不 create

⇒ 「崩溃恢复续跑同 Attempt」在伪代码层自我否定。
```

不得按函数名推断 `claim_attempt` 支持接管 —— **`[S]` 明确不支持**。

失败 Claim 禁 create：Plan 有写，**方向正确**；但因恢复路径误用 Claim，会导致**合法恢复也被 fail-closed**，或实现时绕过 Claim 而再次打开双 Worker。

新 business 轮次：新 delivery_id + 新 Attempt 行 — **清晰**。

### 验收测试

NEW-01/02/03 覆盖投递幂等与 Claim 失败禁 create；**缺** CLAIMED/RUNNING 恢复 / 接管 CAS / FAILED 再投递策略行。

### 是否阻止编码

**是（Critical）。**

---

## R3：真实 Docker exec 生命周期 — **High（与 R1 联动可升 Critical）**

### 文档

Plan §4.3 / §7.1；Test NEW-09/10/11。

### 判定

| 项 | 结论 |
| --- | --- |
| 成功返回前确认 exec 结束 | **设计要求有** `[D]` |
| 超时/取消后确认进程树停止再释锁 | **有**；kill ACK 不足 — **正确** |
| 旧 Worker 继续写入 | 旧 **exec** 由持锁+确认停止缓解；旧 Worker **新 exec** 见 R1 — **未控** |
| 写保护在真实停止后才释放 | **有**（相对前版实质关闭 GAP-D2/H1） |
| `count_inflight`+`acquire`+`insert` 原子 | §7.1 顺序伪代码，**未**写明单 `BEGIN IMMEDIATE`；现 `acquire_permit` `[S]` 已含 insert tool_op，但 inflight 计数是否同事务 **未定** |
| Worker 崩溃 → Container 级中断 | §4.2 升级 reclaim/kill 容器 — **方向正确** |
| 无法确认单独 exec 时是否停整容器 | **有**（升级 §4.2）— **合格** |

### 验收 / 阻断

有计划测试 `[P]`。单独不构成新的独立 Critical，但 **在 R1 未关闭前不得认为旧 Writer 风险已消除**。  
**条件性阻断：** 须补原子事务说明；R1 关闭前整体仍阻断编码。

---

## R4：Container 恢复算法 — **High**

### 文档

Plan §3.2 `recover_container`。

### 逐态

| 情况 | 计划行为 | 判定 |
| --- | --- | --- |
| 无容器且 API 正常 | NEED_CREATE | OK |
| **无容器但 API 查询失败** | **未与空列表区分**；易误走 NEED_CREATE | **缺口 High/Critical 边缘** |
| created / running / exited / dead | 绑定后决定 start/inspect | 过粗但可接受；须编码细化为状态表 |
| NotFound | 并入 candidates==0 | 须与 API error 分离 |
| 多候选 | UNSAFE / STOP_FAILED | OK |
| labels 不匹配 | stop+remove 或 isolate | OK |
| Name 匹配但 Attempt 归属不匹配 | 见 labels mismatch | OK |

「不得在 API 不可用时把未知当 NotFound」—— **修订版未满足**。§6.2 有 daemon fail-closed，但未链入 `recover_container` 错误语义。

### 验收 / 阻断

NEW-04/05/15 部分覆盖；**缺**「list/get 抛错 ≠ 零容器」专用行。  
**High：应阻断编码直至算法写明 API error → UNSAFE/fail-closed。**

---

## R5：Baseline 完整性 — **High**

### 文档

`B3_1B_DOCKER_INSPECT_MAPPING.md`；对照 Plan 要求与审查清单。

| 属性 | 映射表 | 判定 |
| --- | --- | --- |
| Namespace 限制 | **缺** | 未闭环 |
| DeviceRequests | **缺**（仅 Devices 空） | 未闭环 |
| Sysctls | **缺** | 未闭环 |
| Resource Limits **批准数值范围** | 仅「有限且 >0」 | **不足** |
| no-new-privileges 精确启用 | 「存在该 opt」 | **弱**（未排除 `=false` 等） |
| Seccomp | 禁 unconfined | **弱**（未要求批准 profile） |
| Image digest | 有 | OK |
| Env 白名单 | 有 | OK |
| Mount 白名单 | 有 | OK |
| RestartPolicy | 有 | OK |

缺失关键属性或无法证明 → DENY：原则有；但上表缺项意味着这些向量**尚未进入必检**。

### 验收 / 阻断

NEW-18 覆盖 Env/Devices/Ports/Limits 意图，**未**点名 Namespace/DeviceRequests/Sysctls/范围。  
**High：编码前必须补齐或显式记入 Known Limitations 并 DENY 默认（禁止静默忽略）。** 单独未必升 Critical，但与 R1/R2 叠加时不得 APPROVED。

---

## R6：物理 Workspace 与 Artifact — **CLOSED（条件保留）**

### 文档

Plan §5 方案 B；`B3_1B_HOST_IO_BOUNDARY.md`。

| 要求 | 判定 |
| --- | --- |
| Agent vs Integration 物理目录不重叠 | **是**（沿用现状 path） |
| 规范化 / symlink 不绕过 | Host I/O §3 realpath 落 sandbox 根 — **是** |
| Artifact 仅容器确认停止后 | §3 / §5.3 — **是** |
| 收集期无其他 Writer | 只读世代锁 / 无活跃 Writer — **是**（设计） |
| Artifact↔attempt/generation/hash | **是** |
| 与 B2 Apply / Gate 兼容 | 冻结文件 → Gate → integration 树 — **是** |

`integ/{run_id}` 与现 `workspace_coord` 接线写「编码时对齐」—— **Medium 跟踪项**，不升 Critical。

测试 NEW-12/17 `[P]` 匹配。

---

## 前次 GAP-A…H 勾销结论（实质 vs 纸面）

| GAP | Round2 | 说明 |
| --- | --- | --- |
| A1 | **大体关闭** | ER + UNIQUE(delivery) 成文 |
| A2 | **未关闭** | 恢复/接管状态机与 claim 能力矛盾 |
| A3 | **关闭（设计）** | Claim 失败禁 create |
| A4 | **关闭** | `exec/{execution_id}` + path 公式 |
| B1 | **大体关闭** | Name/labels 算法；完整 Scanner 仍可后置 |
| B2 | **关闭（设计）** | CAS 失败 stop+remove |
| B3 | **部分** | recover 意图有；API 失败语义弱 |
| C1–C3 | **部分** | 进程停止时序好；Worker 身份 fencing 无 |
| D1–D2 | **关闭** | 方案 B + 超时持锁 |
| E1–E3 | **关闭** | confirmed stop ≫ SUCCEEDED |
| F* | **部分** | 映射表大幅进步；R5 残留 |
| G* | **关闭（设计）** | Host I/O 边界 |
| H* | **大体关闭** | 缺 inflight 原子性一笔 |
| T1 | **计划关闭** | NEW 行在；未执行 |

---

## 对 Agent A 的可执行退回清单（Round2）

1. **Worker fencing：** 引入不可复用 `claim_token` 或单调 `claim_epoch`，或强制 ToolExecutor/`acquire_permit` 在**同一 BEGIN IMMEDIATE** 校验 `claim_owner==请求方`；失权/接管时轮换 token；补 L-FC/L-LIVE 测试「旧 Worker 新 Tool 必拒」。  
2. **恢复状态机专节：** 对 PENDING…CANCELLED 逐态表；区分 resume vs takeover vs reclaim-first vs permanent ban；**禁止**对非 PENDING 调用今日 `claim_attempt` 冒充接管。  
3. **实现 `resume_attempt` / `takeover_attempt` CAS**（或等价），并与 Permit 同事务所有者校验对齐。  
4. **`recover_container`：** API error / timeout → UNSAFE（不得 NEED_CREATE）；与 NotFound 分离；补测试。  
5. **Inspect 映射补：** Namespace、DeviceRequests、Sysctls、限额批准范围、no-new-privileges 精确真值、Seccomp 批准 profile（或显式 Limitations + 默认 DENY）。  
6. **ToolExecutor：** `inflight` 计数与 acquire/insert 同事务；写入测试矩阵。

---

## 范围控制

未要求证明 B4 跨进程 claim、完整 Orphan Scanner、Windows Live、脏盘自动回滚 — **合格**。  
不得用非目标回避 R1/R2 — **本轮修订仍未消除该回避空间（崩溃恢复借用 Claim 名称）**。
