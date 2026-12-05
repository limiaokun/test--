# Workflow 使用指南（REL-035）

Workflow 把一次 **Orchestration（编排）** 落成可启停的步骤图：Agent →（可选审批）→ Quality → Delivery → End。V1 以线性图为主，从编排一键生成。

## 概念

| 对象 | 说明 |
| --- | --- |
| WorkflowDefinition / Version | 校验后的 schema（nodes + edges） |
| WorkflowRun | 一次运行实例与状态 |
| WorkflowStep | 图中每个 node 的步骤状态 |

### 节点类型（`kind`）

| kind | 作用 |
| --- | --- |
| `agent` | 对应编排里的 assignment / role / instance |
| `approval` | 高风险计划时的人工闸门 |
| `quality` | 质量检查（对接 QLT / `test_command`） |
| `delivery` | Draft PR / 交付 |
| `end` | 结束 |

### Run 状态与动作

| 动作 | 典型转移 |
| --- | --- |
| `start` | CREATED → RUNNING |
| `pause` | RUNNING / WAITING_APPROVAL → PAUSED |
| `resume` | PAUSED / WAITING_APPROVAL → RUNNING |
| `cancel` | 进行中 → CANCELLED |
| `advance` | 推进当前步骤（完成当前 node，激活后继） |

## 推荐用法（控制台）

1. 先完成：需求 → Context → Plan → **Orchestration**（团队分配）  
2. 打开 **工作流** 页  
3. 选择编排 → **从编排生成**  
4. `start` → 按步骤 `advance`（或在等待审批时处理后再 `resume`/`advance`）  
5. 需要时可 `pause` / `cancel`  

生成规则摘要：

- 每个 assignment → 一个 `agent` 节点  
- 计划为高风险 / 待审批时，图首插入 `approval`  
- 末尾固定：`quality` → `delivery` → `end`  

## Schema 示例

```json
{
  "nodes": [
    {"id": "agent_1", "kind": "agent", "role": "coder", "assignment_id": "..."},
    {"id": "quality_1", "kind": "quality", "label": "Quality gate"},
    {"id": "delivery_1", "kind": "delivery", "label": "Draft PR delivery"},
    {"id": "end_1", "kind": "end", "label": "Done"}
  ],
  "edges": [
    {"from": "agent_1", "to": "quality_1"},
    {"from": "quality_1", "to": "delivery_1"},
    {"from": "delivery_1", "to": "end_1"}
  ]
}
```

`agent` 节点必须带 `assignment_id`、`role` 或 `agent_instance_id` 之一。

## API 速查

```http
POST /api/workflows/from-orchestration
     {"orchestration_run_id","name?"}

GET  /api/workflows
GET  /api/workflows/:id

POST /api/workflows/:id/start
POST /api/workflows/:id/pause
POST /api/workflows/:id/resume
POST /api/workflows/:id/cancel
POST /api/workflows/:id/advance
```

## 与交付 / 质量的关系

- **Quality**：集成工作区上跑配置的 `test_command`；发布 Draft PR 前可要求最近质量结果通过（见 Integrations「质量检查」）  
- **Delivery**：`POST /api/deliveries/:id/publish`（可 dry-run）；真实 PR 需 GitHub App / token  

Workflow 的 `advance` 推进的是**工作流步骤状态**；具体 Agent 执行、质量跑测、发 PR 仍走各自 Manager / API。把 Workflow 当成编排仪表盘与闸门，而不是唯一执行引擎。

## 相关代码

- `issue_fix_bot/platform/workflow_manager.py`  
- 控制台：`frontend/src/pages/Workflows.tsx`  
- 测试：`tests/test_platform_workflows.py`  
