# B3 Docker Sandbox — Known Limitations（开发前草案）

> 基线：`0399299`  
> 性质：实现前即钉扎的边界；**编码后不得偷偷删改以冒充已解决**。  
> Docker 容器 **不等于** 绝对安全隔离。

---

## 1. 隔离强度

1. **共享内核**：容器非 VM；恶意或内核漏洞可突破命名空间边界。  
2. **Docker Desktop / Windows**：开发便利 ≠ 与 Linux CI 同等隔离证据；正式真隔离签收以 Linux+Docker 为准。  
3. **无 gVisor / Kata / 强沙箱**：本批不做嵌套运行时。  
4. **卷挂载**：workspace 绑定挂载意味着容器写穿即写宿主机该目录；依赖路径最小化与策略，而非「容器魔法」。

---

## 2. 平台与运维

5. **`require_docker` 硬失败**：无 Docker 的环境无法跑平台 Agent Execution（目标行为）；需运维文档与 `allow_local`/`local_only` 应急。  
6. **Windows 平台路径今日强制 local**：B3 若要求 Docker，Windows 开发机需 Desktop 或接受失败；不得把 local 跑通当作 Docker DoD。  
7. **镜像供应链**：默认 `issue-fix-bot-sandbox:ci` 需构建/拉取流程；镜像投毒不在本批解决。  
8. **无 Kubernetes / 远程 DinD**：单机 Docker Engine 范围。

---

## 3. 安全策略残留

9. **命令 blocklist 可绕过**：正则策略是护栏不是完备安全证明。  
10. **Agent 不可自提权**：产品禁止 privileged/sock；若配置被人工改坏，不在「Agent 自提升」范围内但仍是运维风险。  
11. **网络 none 默认**：需要外网的模型/工具须显式改 network 并承担数据外泄面。  
12. **秘密**：最小化 env；不保证容器逃逸后秘密安全。

---

## 4. 生命周期与取消

13. **取消的最佳努力**：kill 容器后，已写出的文件仍可能留在挂载卷；「状态 CANCELLED」不自动擦除磁盘证据。  
14. **成功路径清理策略可配置**：默认建议 rm 容器；保留 workspace 可能占盘。  
15. **与 Validation 线程取消**：B3 解决的是 **Agent Execution 容器可杀**；不自动宣称 P0 Validation 非协作取消已彻底解决（可另挂 B6）。

---

## 5. 与 B1 / B4 / B2

16. **B1 Gate 残留条件**：不因 B3 消失（CLI independent 等见 B1 归档）。  
17. **B4 条件**：跨进程 file-queue、无 aging、Assignment 无一等 repository 字段等 **不变**。  
18. **B2**：容器成功 ≠ Apply/Publish；Draft PR 远程条件仍在。

---

## 6. 测试诚实性

19. **Mock Docker ≠ 真实隔离 PASSED**。  
20. **Windows 真隔离用例默认 NOT_RUN/BLOCKED**（无 Linux CI 证据时）。  
21. **本文件在开发前发布**：实现阶段新增限制只能追加，不得把未测项改写成已验收。

---

## 7. 一句话

B3 目标是「平台 Agent 在可杀、有配额、默认无网的容器中执行，且失败可见」——**不是**「多租户军工级隔离」或「Windows 与 Linux 等价证明」。
