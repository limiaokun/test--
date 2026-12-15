# Issue Fix Bot — 与目标「AI Native 软件开发管理平台」差距分析

> 对比基准：**当前仓库已实现代码** vs 用户所述目标规划。  
> 不把文档/路线图当成已实现。

## 1. 目标能力对照

| 目标能力 | 当前状态 | 判定依据 | 扩展方式 |
| --- | --- | --- | --- |
| 统一需求中心（GitHub Issue + 平台创建） | **部分具备** | 平台 `requirements` 完整；Issue→需求自动同步未看到完整双向同步服务 | 在现有表上增加 Issue importer/webhook 映射即可 |
| 项目上下文扫描与确认 | **已具备雏形** | `context_scan.py` + contexts API + Context 页 | 加深扫描器与知识编辑 UX；架构可保留 |
| AI 开发计划（分析/拆解/风险） | **部分具备** | `development_plans`/`plan_tasks` + `policy.evaluate_plan_risk`；拆解多为 API 结构化写入，非强 LLM 自动规划器 | 可在创建 plan 时接 LLM，不必换架构 |
| 决策中心（高风险审批） | **部分具备** | `decisions` + policy REQUIRE_APPROVAL；workflow `approval` 节点 | 打通「审批通过才 start orchestration」的强制闸门 |
| Agent Registry | **已具备** | templates/versions/instances API + UI | 保留 |
| 自主 Orchestrator（自建实例、协作、排序） | **部分具备 / 名实需澄清** | `orchestrator.py` 做 **Team Plan + 并行组**；执行仍是队列里的**单 Agent 作业** | 若要真·多 Agent 协作需新运行时协议；现有可演进为调度器 |
| Workflow Engine | **已具备** | `workflow_manager` 校验/持久化/推进 | 加强与 execution/delivery 的自动步进 |
| 独立 Docker 沙箱/工作空间 | **部分具备** | docker hardening 代码存在；默认常 `local`；Compose 不挂 socket | 独立 Sandbox Manager 主机 + 强制 docker 模式 |
| 集成管理（patch 收集/冲突） | **已具备** | `integration_manager` PENDING/APPLIED/REJECTED、路径冲突 | 真实 multi-patch merge 可加强 |
| 质量管理 | **已具备** | `quality_manager` + agent 内测试 | 可加更多检查器（lint/SAST）作插件 |
| 交付管理 Draft PR | **已具备** | `publisher` / `delivery_publisher` draft | 保留；合并策略继续人工 |
| Skills / Tools 扩展 | **部分具备** | Skills Markdown 生命周期有；Agent「工具」主要是 mini-swe shell 工具，非开放 Tool Registry | Tool Registry 需扩展；Skills 可继续增强注入 |
| 监控 / 成本 / 审计 / 自托管 | **已具备** | overview、usage、audit、deploy 文档与脚本 | 商业计费/多区域未做 |

## 2. 架构匹配度结论

### 最值得保留

1. **双路径设计**：Actions CLI 流水线 ↔ 平台 Runtime Adapter 复用同一 `prepare/agent/publish` 语义。  
2. **SQLite 平台模型已覆盖目标域实体**（requirements→plans→orchestration→sandbox→integration→delivery→workflow→skills）。  
3. **安全基线**：路径策略、webhook HMAC、密钥加密、draft-only PR、成本硬停。  
4. **验收与部署资产**：`accept_*`、`pack_release`、Compose/systemd。

### 需要架构调整的点（非推倒重来）

| 问题 | 建议 |
| --- | --- |
| 「Orchestrator」易被误解为多 Agent 运行时 | 文档与实现分层：Scheduler（现有）vs Collaboration Runtime（若需要再立） |
| 沙箱默认 local | 产品策略：开发机 local / 生产强制 docker 或远程 sandbox 服务 |
| Workflow 与 Orchestration 双轨 | 明确主控：或以 workflow 驱动 orch，或 orch 完成后生成 workflow；避免两套真相 |
| 平台 path_plan 无真实 diff 也能 delivery | 演示友好，但产品上应区分「验证路径」与「真修复交付」 |

### 不必更换的技术栈

- Python 3.11+ / PyGithub / pydantic / mini-swe-agent / LiteLLM：与目标匹配。  
- React SPA：控制台足够。  
- SQLite V1：实体已齐；若多租户大规模再评估 Postgres（非当前必需）。  
- Redis：仅队列扩展，已可选。

## 3. 优先解决问题（按杠杆）

1. **生产执行隔离策略落地**：何时必须 docker、如何运维 Sandbox 节点。  
2. **编排→执行→集成→交付的自动推进**：减少手工点 collect/apply/deliver。  
3. **审批闸门强制化**：高风险 plan 未批准不可 start。  
4. **Issue↔Requirement 同步**：补齐统一需求中心。  
5. **澄清并测试「真 patch」交付路径**：避免 path_plan 与真实修复混淆。

## 4. 是否需要重构？

- **不需要整体重写。**  
- **建议局部演进：**  
  - Runtime：保持单 Agent job，增强观测与取消/超时（已有 EXE-025 基础）。  
  - 若做多 Agent 协作：新增协作层，不要破坏现有 CLI 契约。  
  - 数据模型：已超额覆盖 V1 目标，优先填业务闭环而非加表。

## 5. 推荐下一阶段顺序

```text
P0  文档/语义澄清（Orchestrator/单Agent/双路径）+ 生产沙箱策略
P1  审批强制闸门 + workflow/orch 主控统一
P2  Issue↔需求同步 + 真修复交付门禁（必须有 patch artifact）
P3  自动推进集成/质量/delivery
P4  （可选）远程 Docker Sandbox 服务、Tool Registry、Postgres
```

## 6. 「已经实现 / 正在实现 / 计划实现」

| 分类 | 内容 |
| --- | --- |
| 已经实现 | Actions fix/explain/review/ci_fix；Draft PR；队列；平台登录绑仓；需求/计划/决策/Agent Registry；Team Orchestration；Integration/Quality/Delivery；Workflow/Skills；成本审计监控；备份发布验收 |
| 正在实现 | **无**（仓库无进行中半成品功能开关；V1.0.0 已打 release） |
| 计划实现（仅文档/路线图，代码未完成） | 商业计费；强制每任务独立强隔离集群；真·多 Agent 协商运行时；完整 Issue 双向同步产品化 |

**证据提醒：** `docs/PRODUCT_GAP.md`「下一批候选项」已写可靠性加深项落地，新产品需另立项——与代码现状一致。
