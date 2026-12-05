# B3 Docker Sandbox — 测试计划（开发前）

> 基线：`0399299` · **确认前不编码**  
> 原则：Mock ≠ 真实 Docker；Windows 无 Docker 证据不得标 PASSED。

---

## 1. 分层策略

| 层 | 环境 | 用途 |
| --- | --- | --- |
| UT | 任意 OS，无 Docker | mode 解析、禁静默降级、Provider 契约、错误码 |
| IT-Mock | 任意 OS | 伪造 docker CLI（fixture subprocess）；状态机与调用顺序 |
| IT-Real | **Linux + Docker**（或显式 Desktop Linux 引擎） | create/start/exec/kill；hostname 证据 |
| E2E | Linux CI | Gate → enqueue → 容器内 collect → Assignment 终态 |
| Win | Windows 10 | UT +「require_docker → 失败」；真实隔离 **BLOCKED/NOT_RUN** |

标记建议：`pytest.mark.requires_docker`；CI job 无 Docker 时 skip 并记 **NOT_RUN**，禁止改写成 PASSED。

---

## 2. 用例矩阵（计划）

| ID | 场景 | 层 | 期望 |
| --- | --- | --- | --- |
| B3-UT-01 | `local_only` 不调用 docker | UT | 无 docker 子进程 |
| B3-UT-02 | `require_docker` + 无 docker | UT | `docker_unavailable`；不跑 local agent |
| B3-UT-03 | `allow_local` 降级 | UT | local 执行 + **审计** |
| B3-UT-04 | 强制 local 覆盖已移除（非 local_only） | UT | config.sandbox 可到 docker |
| B3-IT-01 | create→start→exec echo hostname | Real | artifact 含容器 hostname ≠ 宿主机 |
| B3-IT-02 | 每 Execution 不同 container_id | Real | 两行 sandbox 不同 id/name |
| B3-IT-03 | cap/network/memory 参数出现在 inspect | Real/Mock | 与 hardening 一致 |
| B3-IT-04 | cancel → 容器不存在或 Exited | Real | kill 后无继续写文件 |
| B3-IT-05 | timeout/lease → TIMED_OUT + kill | Real | execution TIMED_OUT |
| B3-IT-06 | 禁止 docker.sock 挂载 | UT/IT | run_args 无 sock；命令策略仍拦 |
| B3-POL-01 | 无 Decision / 撤销后不可入队或 claim 拒绝 | UT/IT | B1 语义不变 |
| B3-B4-01 | 容器失败 → Assignment FAILED/RETRY | IT | complete 回调 |
| B3-B4-02 | 成功 → SUCCEEDED + 下游 tick | IT | 不改 B4 状态字面量 |
| B3-E2E-01 | P1-E2E-007 类：平台路径容器证据 | Real | DoD 证据文件 |
| B3-WIN-01 | Windows require_docker | UT | 失败码；**非**假隔离 PASSED |
| B3-WIN-02 | Desktop 真实跑通 | 可选 | 文档冒烟；正式签收仍以 Linux CI |

回归（每次 B3 PR）：

- B1 独立 / gate（含 B11）  
- B4 独立 QA  
- B2 / B2.1 独立  
- Combined 列表（与 B4 QA 相同）

---

## 3. 证据要求（真实 Docker）

至少一份 artifact（例：`sandbox-identity.json`）：

```json
{
  "sandbox_mode": "docker",
  "container_id": "...",
  "hostname": "...",
  "pid1": "...",
  "workspace_in_container": "/workspace"
}
```

宿主机 hostname / 无容器时不得伪造该文件为 PASSED。

---

## 4. CI 建议

| Job | 内容 |
| --- | --- |
| `test-unit` | 全平台 UT + 回归（无 requires_docker） |
| `test-docker-sandbox` | Linux runner + Docker；跑 `requires_docker` |
| Windows CI（若有） | UT only；docker 隔离用例 NOT_RUN |

---

## 5. 反模式（禁止）

- 用 Mock CLI 绿代替 E2E PASSED。  
- Windows 无容器时声称「真隔离已验收」。  
- 为过测试捕获 ImportError/Docker 错误后静默 local。  
- 放宽 B1 断言或跳过 B11。

---

## 6. 与 Known Limitations 的关系

凡本计划标 BLOCKED/NOT_RUN 的项，必须写入 `B3_KNOWN_LIMITATIONS.md`，不得在实现文档中宣称已解决。
