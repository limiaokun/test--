# B3 Docker Sandbox — 实现计划（收尾修订版）

> 基线：`0399299` · **尚未批准 B3.0** · 见 `B3_ARCHITECTURE_DECISIONS.md`

---

## 1. 目标

1. Docker 模式下**全部**项目读/写/Shell/测试/构建/Git（或授权平台 Git 接口）经 ToolExecutor→容器；无宿主机 Workspace 备用工具。  
2. Outbox 入队；Claim 后 provision；`attempt_generation` fencing + 杀容器 + CAS。  
3. Artifact 绑定 generation；B2 Apply 校验成功 Attempt。  
4. 安全 baseline inspect 通过前禁止工具。  
5. Orphan Scanner CAS+二次校验。  
6. 不改 B4 状态字面量；STOP_FAILED→Assignment FAILED。

---

## 2. 分期

| 阶段 | 内容 |
| --- | --- |
| **B3.0** | Provider/配置；Attempt+generation+resolved_*；Outbox 表与投递草落；ToolExecutor 接口；拆除 docker 模式宿主机备用工具的设计落地（可先接口+UT） |
| **B3.1** | Claim 后 Docker 链路；**安全 baseline 门禁**；全量项目操作进容器；身份分层；禁密钥进容器 |
| **B3.2** | allow_local 穷尽+审计；digest；user 策略加深 |
| **B3.3** | Reclaim 七步；STOP_FAILED；Scanner 并发；Artifact 绑定+Apply 校验接线；重启恢复 |
| **B3.4** | Linux+Docker CI；Windows NOT_RUN；B1/B2/B4 回归 |

硬约束：无「无 baseline 的真工具执行」合并。

---

## 3. 预计文件

`execution_environment.py`、`sandbox_manager.py`、ToolExecutor 新模块、`agent_runner.py`、`execution_runner.py`、`queue.py`、`execution_control.py`、`db/store`（attempt/outbox/artifact 列）、B2 apply 校验钩子（仅 Attempt 有效性，不改授权语义）、`tests/test_b3_*`。

---

## 4. 确认门

Decisions + 四份文档批准后，方可 B3.0。
