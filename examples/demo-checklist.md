# V1 演示勾选清单

对照规划文档的最小端到端场景，按环境勾选。不必一次做完全部 Agent/双沙箱项。

## 共用准备

- [ ] 无真实密钥进入 git  
- [ ] `doctor` / `/health` 正常（平台路径）  
- [ ] 模型 Key 可用（`.env` 或控制台）  

## A. Actions `@bot fix this`

- [ ] 目标仓已放 Bot 配置（可用 `examples/bot-config/`）  
- [ ] Secrets 含模型 Key  
- [ ] Issue + `@bot fix this` → prepare/agent/publish 成功  
- [ ] 出现 Draft PR，未自动合并  

## B. 平台绑仓与引导

- [ ] OAuth 登录；首个账号为管理员  
- [ ] 安装 GitHub App 并绑定仓库  
- [ ] Context 扫描并确认  
- [ ] 创建低风险 Requirement / Plan  

## C. 编排与工作流

- [ ] Orchestration 至少 1 个 Agent assignment  
- [ ] 工作流「从编排生成」成功  
- [ ] `start` / `advance` 可推进步骤  
- [ ]（可选）高风险 Plan 出现 approval 节点 / 等待审批  

## D. 质量与交付

- [ ] Integrations 跑质量检查（或 SKIPPED）  
- [ ] Delivery dry-run 成功  
- [ ]（可选）真实 Draft PR publish  

## E. Skills / 成本 / 审计

- [ ] 粘贴 `examples/skills/hello-review.md` 并 publish + grant  
- [ ] 审计日志可见 login / skill / delivery 等动作  
- [ ] 成本页或 usage 有记录（跑过付费任务后）  

## 失败时

- `journalctl -u issue-fix-bot -n 100` 或 Compose `logs`  
- `.issue-fix-bot/logs/issue-fix-bot.log`  
- `/api/setup/status`、`db status`  
