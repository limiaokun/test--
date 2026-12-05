# 安全政策（REL-036）

## 支持范围

本项目为自托管软件。安全修复优先针对当前 `main` / 最新发布版本。

## 报告漏洞

**请勿**在公开 GitHub Issue / Discussion 中披露未修复漏洞或粘贴密钥。

请发邮件至：**3148375996@qq.com**（主题：`Issue Fix Bot Security`），尽量包含：

1. 影响组件（console / worker / sandbox / webhook / Actions 等）  
2. 复现步骤或 PoC（可脱敏）  
3. 影响面（凭证泄露、沙箱逃逸、越权、注入等）  
4. 你的联系方式与是否希望致谢  

我们会尽量在合理时间内确认与回复；修复发布前请保持保密。

## 安全边界（用户须知）

- Issue / PR / CI 日志均视为**不可信输入**  
- Agent 默认不应获得 GitHub 写令牌；发布走独立 publish 路径  
- Compose **默认不挂载** Docker Socket；自行挂载即接受宿主机风险（见 `deploy/COMPOSE.md`）  
- 生产请用反向代理终止 TLS，勿对公网暴露 8788 / Redis  
- 轮换泄露的 `SESSION_SECRET`、OAuth Secret、App Private Key、模型 Key  

更多设计意图见 [docs/SECURITY_RELIABILITY_PLAN.md](./docs/SECURITY_RELIABILITY_PLAN.md)（目标方案，不代表全部已落地）。
