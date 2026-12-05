# Agent / Skill 开发指南（REL-034）

Skill 是给 Agent **模板**挂载的 Markdown 指令包（带 frontmatter）。平台会扫描危险内容，发布后经 **授权（grant）** 才能被模板加载。

> Tool / Runtime 仍走现有 Agent shell 与路径策略；本页只覆盖 **Skill 内容与授权**，不新增任意宿主工具。

## 概念

| 对象 | 说明 |
| --- | --- |
| Skill | 租户内一条技能（slug / name / 启停） |
| SkillVersion | 内容版本；`PUBLISHED` 才可被解析加载 |
| SkillGrant | 授权给某 Agent Template；`template_id` 为空表示租户级 |
| LoadedSkill | 模板执行前 `resolve` 出的已发布版本 |

内置示例（首次访问会写入）：`patch-hygiene`（coder）、`pr-review-checklist`（reviewer）、`test-focus`（tester）。

## Markdown 格式

```markdown
---
name: my-skill
description: One-line purpose
version: 1
---

# My Skill

- Do X
- Avoid Y
```

规则：

- 顶部 YAML frontmatter 可选，但推荐有 `name` / `description`  
- 正文是给模型看的说明，**不是**可执行脚本  
- 体积建议远小于 200KB  

## 安全扫描（发布前）

`scan_skill_content` 会拒绝例如：

- 疑似密钥 / token 字面量  
- `ignore previous instructions` 类注入话术  
- 危险 shell 模式（如带密钥的 curl、`rm -rf /`）  

扫描失败 → 无法 publish；控制台会显示 `scan_notes`。

## 控制台用法

1. 登录 → 侧边 **Skills**  
2. 新建：填 slug、名称、正文；可选直接 publish  
3. 对已有 Skill：**Publish** 新版本 / Enable / Disable  
4. **Grant**：选择 Agent Template（或租户级）  
5. 在「模板可加载 Skills」处输入 template id，确认 resolve 结果  

## API 速查

需已登录 Session。

```http
GET  /api/skills
POST /api/skills
     {"slug","name","description?","content","publish?"}

POST /api/skills/:id/publish   {"content"}
POST /api/skills/:id/enable
POST /api/skills/:id/disable
POST /api/skills/:id/grant     {"template_id?"}   # 空=租户级
POST /api/skills/:id/revoke    {"template_id?"}

GET  /api/agents/templates/:id/skills   # 已授权且已发布
```

## 开发建议

- 一个 Skill 只做一件事；按 role 拆（coder / reviewer / tester）  
- 写清「不要做什么」（禁改 `.env`、不批准合并等）  
- 与仓库 `allowed_paths` / 质量门控互补，不要指望 Skill  alone 防越权  
- 改内容请发新版本并 publish，避免静默改已发布正文  

## 相关代码

- `issue_fix_bot/platform/skill_manager.py`  
- 控制台：`frontend/src/pages/Skills.tsx`  
- 测试：`tests/test_platform_skills.py`  
