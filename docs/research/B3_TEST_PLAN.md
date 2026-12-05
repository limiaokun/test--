# B3 Docker Sandbox — 测试计划（收尾修订版）

> 基线：`0399299` · Mock ≠ DOCKER_PASS · Linux+Docker 真实验证

---

## 1. 分层

UT / IT-Mock / IT-Real(Linux+Docker) / E2E / Win(NOT_RUN for isolation)。

---

## 2. 收尾新增用例

| ID | 场景 | 层 | 期望 |
| --- | --- | --- | --- |
| B3-TX-01 | 项目文件读/写经 ToolExecutor | Real | 无宿主机直接 open workspace |
| B3-TX-02 | Shell/测试/构建经容器 | Real | 仅 docker exec |
| B3-TX-03 | Git 经容器或授权平台接口 | Real/UT | 无 Agent 宿主机 git 改树 |
| B3-TX-04 | Agent 无法用宿主机文件 API 绕过 | UT | 无备用 Local 工具 |
| B3-TX-05 | Reclaim 与飞行中工具并发 | Real | exec 失败；无成功 Artifact；generation 失效 |
| B3-TX-06 | 旧 Attempt Artifact 不可 B2 Apply | UT/IT | Apply 拒绝；授权语义不变 |
| B3-TX-07 | STOP_FAILED Artifact 不可交付 | UT | 拒绝 |
| B3-TX-08 | Orphan Scanner × Provision 并发 | Real/Mock | 不误杀持 lease 的 PROVISIONING |
| B3-TX-09 | Outbox 重复投递 | UT | 单 job 幂等 |
| B3-TX-10 | Outbox 崩溃恢复 | UT | pending 重送 |
| B3-TX-11 | STOP_FAILED→Assignment FAILED | UT | B4 字面量不变；failure_reason 区分 |
| B3-TX-12 | baseline 失败禁工具 | Real | 无项目命令成功 |
| B3-TX-13 | ReadonlyRootfs + 白名单挂载 inspect | Real | 断言通过 |

保留既有：fencing、R-01～R-14、B1/B2/B4 回归、Combined、Windows NOT_RUN。

---

## 3. 证据

权威：inspect + DB + bound。  
报告分列 MOCK_PASS / DOCKER_PASS / NOT_RUN。
