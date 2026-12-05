# B3 Docker Sandbox — Known Limitations（收尾修订版）

> 基线：`0399299` · **只追加、不删除既有限制冒充已解决**  
> Docker ≠ 绝对安全隔离

---

## 1. 隔离与宿主（既有）

1. 共享内核；非 gVisor/Kata。  
2. Windows/Desktop ≠ Linux CI 证据。  
3. Workspace 绑定挂载 = 容器可写该宿主机目录。  
4. **V1 Agent 主循环在宿主机**；隔离的是项目操作，不是整个 Python 进程。  
5. AppArmor/SELinux 仅支持时启用。

---

## 2. Runtime（既有 + 补充）

6. 今日平台强制 local、无全量 ToolExecutor——**现状缺口**。  
7. 改造完成前不得宣称已禁止宿主机项目文件 API。  
8. **补充：** 封死宿主机备用工具依赖对 mini-swe/Agent 插件面的改造；残留后门风险在审计范围内。

---

## 3. 运维与恢复（既有 + 补充）

9. `require_docker` 硬失败。  
10. Orphan/lease 扫描非实时。  
11. STOP_FAILED 可能需人工清理。  
12. 重启偏保守 reclaim，可能打断长任务。  
13. DB↔Queue 非原子：**Outbox 降低但不消除**运维复杂度。  
14. **补充：** Scanner 与 Provision 仍有时间窗；靠 CAS/二次校验收敛而非零窗口。  
15. **补充：** Outbox 多 Worker 投递需租约；V1 可单 dispatcher。

---

## 4. 安全与网络（既有 + 补充）

16. Blocklist 可绕过。  
17. 默认容器 `network=none`；LLM 在宿主机出网。  
18. 禁止长期凭据进容器；逃逸不保证。  
19. 容器内自证文件不可单独采信。  
20. **补充：** ReadonlyRootfs 可能导致部分工具/镜像不兼容（需镜像适配）。  
21. **补充：** 白名单外挂载一律拒绝；只读工具二进制挂载仍扩大只读攻击面。

---

## 5. Artifact / B2（补充）

22. **补充：** 缺 `attempt_generation` 的历史 Artifact 不得进入 Apply（需拒绝或迁移）。  
23. 容器成功 ≠ Apply/Publish；B2 远程 PR 等 CONDITIONAL 条件仍在。

---

## 6. 产品边界（既有）

24. B1/B4/B2 CONDITIONAL 条件不消失。  
25. Validation 线程取消缺口不因 B3 自动关闭。  
26. Mock ≠ DOCKER_PASS。

---

## 7. 一句话

B3 V1：宿主机 Agent/LLM + **全量项目操作**经 fencing ToolExecutor 进容器 + Outbox 入队 + Claim 后 provision + baseline 后才允许工具——不是全进程入容器，也不是军工隔离。
