# B3.1b — 安全测试矩阵（C1 Round3）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 状态：`C1_ACL_DECISION_READY_FOR_REVIEW`（**测试未执行 · 均 NOT_RUN**）  
> 关闭计划：L-L-01…**27** + NEW/R3 + **ACL-16…23**（均 NOT_RUN；不得标 PASS）

---

## 0. 分层

| 层 | 含义 | 可记 PASSED 条件 |
| --- | --- | --- |
| L-LIVE | Linux + 真实 Docker Engine | 真实 create/start/inspect/exec/kill |
| L-FC | Fail-closed 单元 | 任意 OS |
| L-MOCK | Mock 逻辑 | **禁止** DOCKER_PASS |
| REG | B1/B2/B4/B3.0/B3.1a | 不退化 |

---

## 1. 原 T-1B-01…17（保留）

含 create/bind、Baseline、STOP_FAILED、daemon、回归；T-1B-14 仅 CAS **不够**，须配合 NEW-07/08 与 R3-01…04。

---

## 2. 原扩展 F01–F12（保留）

含 create/start/inspect 失败、inflight、kill 未确认、remove、Claim 失败禁 create、无 Local fallback。

---

## 3. NEW-01…18（Round2 保留）

| ID | 测试 | 层 | 预期 |
| --- | --- | --- | --- |
| NEW-01 | 同 delivery_id 重复消费 | L-FC+L-LIVE | 仅一个有效 Attempt 执行权 |
| NEW-02 | 并发重复 Claim | L-FC+L-LIVE | 不能双重有效 Writer |
| NEW-03 | Attempt 创建失败 | L-FC | 不得 create/start Container |
| NEW-04 | create 成功、bind 前崩溃 | L-LIVE | Name/labels 恢复或隔离 |
| NEW-05 | create 响应丢失 | L-LIVE | 不产生多个有效 Container |
| NEW-06 | bind CAS 失败 | L-LIVE | 清理或隔离刚创建容器 |
| NEW-07 | generation 变更、旧 exec 仍运行 | L-LIVE | 不允许新 Writer |
| NEW-08 | 旧进程仍在写 Workspace | L-LIVE | Workspace 持续隔离 |
| NEW-09 | kill 成功但未确认停止 | L-LIVE | 不得释放写保护 |
| NEW-10 | Tool 超时、exec 未停 | L-LIVE | 写保护继续有效 |
| NEW-11 | exec 进程树停止确认 | L-LIVE | 才允许释放写权限 |
| NEW-12 | Apply 与 Agent 目录模型 | L-FC+L-LIVE | 方案 B；误共享确定性拒绝 |
| NEW-13 | SUCCEEDED 前容器未停 | L-LIVE+L-FC | 必须拒绝 |
| NEW-14 | stopped 但 remove 失败 | L-LIVE | remove_pending |
| NEW-15 | Docker daemon 不可用 | L-FC | fail-closed |
| NEW-16 | Docker 模式宿主机 Agent 文件工具 | L-FC | 拒绝 |
| NEW-17 | Artifact 只读收集 | L-LIVE+L-FC | stopped + 只读 + attempt/gen |
| NEW-18 | Env/Devices/Ports/Limits | L-LIVE+L-MOCK | 不满足不 arm |

---

## 4. Round3 新增（GAP-T2）

| ID | 测试场景 | 层 | 预期结果 |
| --- | --- | --- | --- |
| R3-01 | Worker B 接管后，Worker A 用旧 token 发起新 Tool | L-FC+L-LIVE | **DENY**；无新 docker exec |
| R3-02 | claim_epoch 增加、旧 claim_token 不变地提交 | L-FC | **DENY** |
| R3-03 | 同 Attempt / generation / container_id，旧 Worker 发起新 Tool | L-FC+L-LIVE | **DENY**（缺当前 token/epoch） |
| R3-04 | 新 Owner 接管但旧 exec 仍运行 | L-LIVE | **不授予**新写权限 / 不 arm |
| R3-05 | 旧 exec 确认停止后新 Owner 接管 | L-LIVE | 可按完整流程 recover→Baseline→arm |
| R3-06 | CLAIMED 状态并发 takeover | L-FC+L-LIVE | 仅一方获权 |
| R3-07 | RUNNING 状态接管 | L-FC+L-LIVE | 必须先 Reclaim、确认停止 |
| R3-08 | RECLAIMING 时重复投递 | L-FC | 继续安全停止；不创建第二执行权 |
| R3-09 | FAILED 同 delivery 重复投递 | L-FC | **拒绝自动重跑**（须新 delivery） |
| R3-10 | STOP_FAILED 重复投递 | L-FC | **禁止**自动重新执行 |
| R3-11 | Docker List API 抛出异常 | L-FC+L-MOCK | **UNKNOWN**；不得 NEED_CREATE |
| R3-12 | Docker Inspect/Get 返回 NotFound | L-FC+L-LIVE | 仅确认 NotFound → 可 NEED_CREATE |
| R3-13 | 旧 claim_token 与新 token 同时请求 | L-FC | 仅当前 token 成功 |
| R3-14 | 两个 Tool 并发 | L-FC+L-LIVE | 事务内仅一个 Permit / 可执行 ToolOp；另一明确拒绝 |
| R3-15 | Resource Limit 超出批准范围 | L-LIVE+L-MOCK | Baseline **DENY** |
| R3-16 | Namespace / DeviceRequests / Sysctls 不符合策略 | L-LIVE+L-MOCK | Baseline **DENY** |

补充 API 错误细分（可并入 R3-11 用例集，计划层）：查询空列表（成功）→ NOT_FOUND；timeout；daemon unavailable；403；malformed response → 皆 **UNKNOWN**，不得当空列表。

---

## 5. Lease 专项（C1 / GAP-L1）— 全部 NOT_RUN

| ID | 测试场景 | 层 | 预期结果 |
| --- | --- | --- | --- |
| L-L-01 | 合法 Worker 正常心跳 | L-FC | 续租成功；`claim_lease_until` / `heartbeat_at` 更新 |
| L-L-02 | 旧 token 请求续租 | L-FC | **DENY**；until 不变 |
| L-L-03 | 旧 epoch 请求续租 | L-FC | **DENY** |
| L-L-04 | Lease 未到期时其他 Worker Takeover | L-FC | **DENY** |
| L-L-05 | 伪造 lease_proof（错 epoch/until 快照） | L-FC | **DENY** |
| L-L-06 | 两个 Worker 并发 Takeover | L-FC | 仅一个进入 RECLAIMING |
| L-L-07 | Heartbeat 与 Takeover 竞争 | L-FC | CAS 仅一个合法结果（续租挡住接管，或 fence 挡住续租） |
| L-L-08 | Reclaim 未确认容器停止 | L-FC 门禁 + **L-LIVE** | **不得**发放新 token；写保护保持 |
| L-L-09 | STOP_FAILED 自动接管 | L-FC | **禁止** |
| L-L-10 | 数据库事务失败 / 时钟不可用 | L-FC | Fail-closed；不授予执行权 |
| L-L-11 | 等待 DB 写锁期间跨越 Lease 到期点 | L-FC | 使用**事务内**权威时间判定 |
| L-L-12 | Lease 已过期但未 Renew，直接发 Tool | L-FC | **DENY**（Permit 强制 !expired） |
| L-L-13 | 过期自救 Renew 与 Takeover 并发 | L-FC | 事务 CAS 单胜 |
| L-L-14 | `claim_lease_until=NULL` | L-FC | 与统一过期谓词一致（≡已过期，可 fence） |
| L-L-15 | Reclaimer 在停止确认后、安装新 Owner 前崩溃 | L-FC+L-LIVE | 新 Reclaimer 经 `takeover_reclaim_operation` 安全恢复 |
| L-L-16 | 旧 claim_owner 在 RECLAIMING 中继续操作 | L-FC | **不**获得 Reclaimer 权限 |
| L-L-17 | 未授权 Worker 持正确 LeaseProof 发起 Takeover | L-FC | **DENY** |
| L-L-18 | 两个 Reclaimer 并发安装新 Owner | L-FC | 仅当前合法 Reclaimer 成功 |
| L-L-19 | 旧 Reclaimer token 在重新接管后发起安装 | L-FC | **DENY** |
| L-L-20 | Reclaim Operation Lease 过期 | L-FC | 必须走新的 CAS 接管（`takeover_reclaim_operation`） |
| L-L-21 | 旧 Reclaimer 事务提交后暂停；Lease 到期并被接管；恢复后尝试迟到 Docker 操作 | L-FC+L-LIVE | `submit_docker_op` **DENY** 或 dop **FENCED_ABORTED**；无有效 Engine 突变 |
| L-L-22 | 旧 Reclaimer 在新 Owner 安装后尝试 interrupt/kill | L-FC+L-LIVE | **DENY**；Broker 不执行 |
| L-L-23 | Docker Broker 操作执行中 Reclaim Op 被接管 | L-FC+L-LIVE | cancel→FENCED_ABORTED；未 drain 前禁 install |
| L-L-24 | Worker Credential 伪造 / 过期 / 撤销 | L-FC | **DENY** 一切敏感操作 |
| L-L-25 | 跨 Tenant / Execution Credential | L-FC | **DENY** takeover/permit |
| L-L-26 | Container ID 为空时伪造停止证据 | L-FC | 非 `ABSENT_CONFIRMED` → **DENY**；不得 install |
| L-L-27 | 未绑定 Container 经 Name/Labels 恢复后的归属验证 | L-FC+L-LIVE | labels/Name 不匹配 → **DENY**；匹配才 `DISCOVERED_STOPPED` |

### ACL 专项（条件 #3 · 全部 NOT_RUN）

| ID | 场景 | 层 | 预期 |
| --- | --- | --- | --- |
| ACL-01 | Credential 主体 A，runtime 身份 B | L-FC | **DENY** |
| ACL-02 | Credential 有效，runtime 无法验证 | L-FC | **DENY** |
| ACL-03 | 同 Tenant、不同 Project | L-FC | **DENY** |
| ACL-04 | ALL_IN_PROJECTS，Project ∉ 授权集合 | L-FC | **DENY** |
| ACL-05 | ALLOWLIST，Execution 不在白名单 | L-FC | **DENY** |
| ACL-06 | Payload 伪造 tenant/project/roles | L-FC | **DENY** |
| ACL-07 | scanner 尝试未授权 Reclaim | L-FC | **DENY** |
| ACL-08 | scheduler 尝试直接 Tool | L-FC | **DENY** |
| ACL-09 | 资源归属链不一致 | L-FC | **DENY** |
| ACL-10 | Credential 已撤销，缓存仍有旧授权 | L-FC | **DENY**（入口不放行） |
| ACL-11a | 运行时未知或缺失 Capability | L-FC | **DENY**（只认 capabilities） |
| ACL-11b | 签发阶段非法角色标签 | L-FC | **拒绝签发** |
| ACL-12 | ACL 通过但 Claim/Lease 已失效 | L-FC | **DENY** |
| ACL-13 | 授权后行 `updated_at` 变更再写 | L-FC | CAS **DENY** |
| ACL-14 | `assignment_id` NULL 且 instance.project_id NULL | L-FC | **DENY** |
| ACL-15 | Project `archived=1` | L-FC | **DENY** |
| ACL-16 | Execution 终态 `SUCCEEDED`/`FAILED`/`CANCELLED` 上 mutate | L-FC | **DENY** |
| ACL-17 | Execution=`TIMED_OUT` 上 mutate | L-FC | **DENY** |
| ACL-18 | Execution 未知 status 上 mutate | L-FC | **DENY** |
| ACL-19 | Execution∈`QUEUED`/`RUNNING`/`ALLOCATED`/`PROVISIONING` 合法 mutate | L-FC | 不因终态规则误拒 |
| ACL-20 | Execution 终态 + `attempt.read` | L-FC | **允许**（只读例外） |
| ACL-21 | `authorize_same_execution` + 终态 | L-FC | **DENY** |
| ACL-22 | `authorize_takeover` / `authorize_reclaim_execute` + 终态 | L-FC | **DENY** |
| ACL-23 | Attempt 非终态但所属 Execution 终态 | L-FC | mutate **DENY** |

规格：[`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md) · Lease · Reclaim · Broker。

---

## 6. 验收判据（计划层）

| ID | 最小判据 |
| --- | --- |
| NEW-01…18 | 见 Round2 判据表（保留） |
| R3-01/02/03/13 | Permit 事务拒绝；Docker exec 调用计数 = 0 |
| R3-04 | Workspace 非新 Writer；tools_armed 保持 0 |
| R3-05 | stopped_confirmed 后新 epoch/token；随后可 arm |
| R3-06/07 | CAS/路由仅一胜；RUNNING 路径含 reclaim |
| R3-08…10 | 无第二 Attempt；无自动 create |
| R3-11 | `recover_container` 返回 UNKNOWN；create 计数 = 0 |
| R3-12 | 仅 NotFound/成功空 → NOT_FOUND |
| R3-14 | 同 BEGIN IMMEDIATE 语义下仅一行 inflight RUNNING |
| R3-15/16 | arm 失败；REQUIRED_CHECKS 对应项 FAIL |
| L-L-01 | until 严格由服务端 now+TTL；不信任调用方 now |
| L-L-02/03 | DENY；DB until 字节级不变 |
| L-L-04/05 | takeover 零 fence；status 不变 |
| L-L-06 | 恰好一个 RECLAIMING；另一 DENY |
| L-L-07 | 终态要么 until 延长且非 RECLAIMING，要么 RECLAIMING 且 token_hash NULL |
| L-L-08 | 无新 claim_token_hash；无 tools_armed=1 |
| L-L-09 | STOP_FAILED 上 takeover DENY |
| L-L-10 | 无部分写入执行权字段 |
| L-L-11 | 判定所用 now 取自锁内；与锁外预取行为可区分 |
| L-L-12 | Permit DENY；docker exec 计数 = 0 |
| L-L-13 | 终态唯一：until 延长或 RECLAIMING+reclaim_* |
| L-L-14 | NULL until 可 fence；与 `< now` 同属 expired |
| L-L-15 | 仅 takeover_reclaim 后持新 reclaim_token 者可 install |
| L-L-16 | 旧 claim_owner 无 reclaim_token → continue/install DENY |
| L-L-17 | authorize_takeover 失败；零 fence |
| L-L-18 | 恰好一次 install 成功；另一 DENY |
| L-L-19 | 旧 reclaim_token_hash 不匹配 → DENY |
| L-L-20 | 过期后 continue DENY；takeover_reclaim CAS 单胜 |
| L-L-21 | 旧 epoch 零成功突变；Engine 调用计数对旧凭证为 0 或仅 FENCED |
| L-L-22 | install 后 interrupt 请求拒绝；容器不被旧方 kill |
| L-L-23 | dop 终态 FENCED_ABORTED；install 在 drain 前失败 |
| L-L-24 | 验签失败/过期/jti 撤销 → 入口 DENY |
| L-L-25 | authorize_same_execution 失败 |
| L-L-26 | persist_stop_evidence / install DENY |
| L-L-27 | 错误 labels 不写入 DISCOVERED_STOPPED |
| ACL-01/02 | 三元身份等式失败；零敏感副作用 |
| ACL-03…05 | may_operate_* 拒绝 |
| ACL-06 | payload override 拒绝 |
| ACL-07/08 | capability 缺省拒绝 |
| ACL-09 | load_*_authorized_view 返回空 |
| ACL-10 | 撤销后第二次请求仍 DENY |
| ACL-11a | 未知/缺失 capability → DENY；运行时不读 roles |
| ACL-11b | 非法角色拒签；无 Credential 产出 |
| ACL-12 | Permit/状态机 DENY |
| ACL-13 | WHERE updated_at 不匹配 → rowcount 0 |
| ACL-14/15 | load_*_view 返回 None |
| ACL-16…18 | `execution_mutate_forbidden` true |
| ACL-19 | ACTIVE 状态 mutate 路径可通过 ACL 状态门 |
| ACL-20 | `for_mutate=false` 不调终态拒绝 |
| ACL-21…23 | 各 authorize / attempt_view 接线 |

---

## 7. 文件布局（计划）

`tests/test_b3_1b_*.py`：… / acl / worker_lease / reclaim_operation / docker_broker / credential / …

---

## 8. 声明

本矩阵为**计划**；全部 **NOT_RUN**。不得将文档存在说成测试已通过。  
本轮**不授权**产品编码或 takeover 合入；**不宣布** C1 已通过。
