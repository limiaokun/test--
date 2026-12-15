# Issue Fix Bot — 代码库调研资料（只读）

调研 / 签收日期：2026-12-05 · 代码版本：0.1.0

| 文档 | 说明 |
| --- | --- |
| [PROJECT_OVERVIEW.md](./PROJECT_OVERVIEW.md) | 完整技术调研报告（第 1～13 节） |
| [PROJECT_STRUCTURE.md](./PROJECT_STRUCTURE.md) | 目录结构与模块职责 |
| [FEATURE_IMPLEMENTATION_MATRIX.md](./FEATURE_IMPLEMENTATION_MATRIX.md) | 功能实现状态矩阵 |
| [ARCHITECTURE_DIAGRAMS.md](./ARCHITECTURE_DIAGRAMS.md) | 架构图、流程图、ER 图 |
| [GAP_ANALYSIS.md](./GAP_ANALYSIS.md) | 与 AI Native 平台目标差距分析 |
| [SOURCE_CODE_VERIFICATION.md](./SOURCE_CODE_VERIFICATION.md) | 五项针对性源码核验（审批/沙箱/Patch/多Agent/Workflow） |
| [P0_VALIDATION_REPORT.md](./P0_VALIDATION_REPORT.md) | P0 Validation Center 复验报告（14/15） |
| [P0_SIGNOFF.md](./P0_SIGNOFF.md) | **P0 CONDITIONAL PASS 签收**（接受轮询替代 SSE） |
| [P0_RELIABILITY_GAPS.md](./P0_RELIABILITY_GAPS.md) | 非协作取消 / 并发幂等实测缺口 |
| [P1_GAP_ANALYSIS.md](./P1_GAP_ANALYSIS.md) | P1 业务链路代码缺口（只读） |
| [P1_E2E_TEST_PLAN.md](./P1_E2E_TEST_PLAN.md) | P1 端到端验证方案（设计稿，未执行） |
| [P1_IMPLEMENTATION_PLAN.md](./P1_IMPLEMENTATION_PLAN.md) | **P1 分阶段实施计划**（只计划，未改码） |
| [P1_DEPENDENCY_GRAPH.md](./P1_DEPENDENCY_GRAPH.md) | P1 Batch 依赖 / 并行与 Mermaid 图 |
| [P1_ACCEPTANCE_MATRIX.md](./P1_ACCEPTANCE_MATRIX.md) | P1 验收矩阵与假成功零容忍清单 |
| [B1_POLICY_IMPLEMENTATION_REPORT.md](./B1_POLICY_IMPLEMENTATION_REPORT.md) | B1 Policy 门禁实现报告（Agent A） |
| [B1_POLICY_TEST_REPORT.md](./B1_POLICY_TEST_REPORT.md) | B1 Policy 门禁测试报告（Agent A） |
| [B1_1_POLICY_FIX_REPORT.md](./B1_1_POLICY_FIX_REPORT.md) | B1.1 旁路修复实现报告 |
| [B1_1_POLICY_TEST_REPORT.md](./B1_1_POLICY_TEST_REPORT.md) | B1.1 旁路修复自测报告 |
| [B1_POLICY_INDEPENDENT_TEST_REPORT.md](./B1_POLICY_INDEPENDENT_TEST_REPORT.md) | B1 独立 QA 续测（retry/claim 已堵） |
| [B1_POLICY_SIGNOFF.md](./B1_POLICY_SIGNOFF.md) | **B1 CONDITIONAL PASS 签收**（允许进入 B2） |
| [B2_STATUS_ANALYSIS.md](./B2_STATUS_ANALYSIS.md) | B2 开发前现状分析 |
| [B2_PATCH_DELIVERY_IMPLEMENTATION.md](./B2_PATCH_DELIVERY_IMPLEMENTATION.md) | B2 / B2.1 Patch/Delivery 实现说明 |
| [B2_1_AGENT_A_HANDOFF.md](./B2_1_AGENT_A_HANDOFF.md) | B2.1 Agent A 交接说明 |
| [b2_independent_qa_report.md](./b2_independent_qa_report.md) | B2 独立 QA：**CONDITIONAL PASS** |
| [b2_1_independent_qa_report.md](./b2_1_independent_qa_report.md) | B2.1 独立 QA：**CONDITIONAL PASS** |
| [B2_FINAL_ACCEPTANCE.md](./B2_FINAL_ACCEPTANCE.md) | **B2 整体 CONDITIONAL PASS 签收归档** |
| [B4_ARCHITECTURE_REVIEW.md](./B4_ARCHITECTURE_REVIEW.md) | B4 Assignment 调度 — 开发前架构梳理（未实现） |
| [b2_test_results.json](./b2_test_results.json) | B2 独立 QA 机器结果 |
| [b2_1_test_results.json](./b2_1_test_results.json) | B2.1 独立 QA 机器结果 |
| [b1_continue_results.json](./b1_continue_results.json) | B1 续测探针 6/6 |
| [p0_reverify_results.json](./p0_reverify_results.json) | P0 复验机器结果 |
| [p0_reliability_probe_results.json](./p0_reliability_probe_results.json) | 可靠性探针结果 |

早期调研结论摘要：执行层为 **单 Agent（mini-swe-agent）**；平台 `orchestrator` 为 **Team Plan 分配**；Docker 隔离在 docker 模式下实现，平台路径默认可走 local。核验另确认：Execute API 可绕过审批、平台执行强制 local、无真实 patch 仍可 path_plan 交付、Workflow 不驱动真实执行。
