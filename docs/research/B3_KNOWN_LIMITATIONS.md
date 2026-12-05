# B3 Docker Sandbox — Known Limitations（开发前 · 审查修订版）

> 基线：`0399299`  
> 性质：实现前钉扎；编码后**只追加不删改冒充已解决**。  
> Docker **≠** 绝对安全隔离。

---

## 1. 隔离强度

1. **共享内核**：非 VM；内核漏洞可突破命名空间。  
2. **Docker Desktop / Windows** ≠ Linux CI 同等证据；正式真隔离以 Linux+Docker 为准。  
3. **无 gVisor / Kata / 强沙箱**。  
4. **绑定挂载**：容器写 workspace = 写宿主机该目录；靠白名单与 Attempt 隔离。  
5. **AppArmor/SELinux**：仅「支持时启用」；发行版/Desktop 无 profile 时记 NOT_APPLICABLE，不得伪称已强制。

---

## 2. 平台与运维

6. **`require_docker` 硬失败**：无 Engine 则平台 Agent Execution 失败（目标）。  
7. **Windows**：真隔离默认 NOT_RUN；`require_docker` 失败可见。  
8. **镜像供应链 / digest**：固定版本与 digest 降低但不消除投毒风险。  
9. **无 K8s / 远程 DinD**。  
10. **Orphan 扫描非实时**：崩溃窗口内可能短暂残留容器，靠 lease + 定时扫描收敛。  
11. **Kill 失败**：进入 STOP_FAILED；可能需人工/运维介入；期间阻塞同 workspace 新写入 Attempt。

---

## 3. 安全与网络

12. **命令 blocklist 可绕过**（护栏非完备证明）。  
13. **默认 `network=none`**：容器内无外网；**V1 LLM 走宿主机 Worker**（密钥不进容器）。若改为 bridge+白名单，攻击面扩大且须审计。  
14. **禁止平台长期凭据进容器**；侧信道/逃逸后的秘密安全不保证。  
15. **非 root 默认**：镜像若强制 root 且未开 `allow_root_user` → 拒绝启动（可能影响第三方镜像可用性）。

---

## 4. Attempt / Lease / 回调

16. **取消最佳努力**：kill 后卷上文件可残留；CANCELLED 不自动擦盘。  
17. **旧回调依赖 fencing**：实现缺陷或绕过条件更新仍可能导致错乱——测试必须覆盖。  
18. **V1 重启策略偏保守**：建议统一 reclaim 未终态 attempt，可能打断长任务。  
19. **Validation 非协作取消**：B3 解决 Agent **容器**可杀；不自动关闭 P0 Validation 线程取消缺口。

---

## 5. 与 B1 / B4 / B2

20. B1 / B4 / B2 既有 CONDITIONAL 条件 **不因 B3 文档消失**。  
21. 容器成功 ≠ Apply/Publish。

---

## 6. 测试诚实性

22. **Mock ≠ DOCKER_PASS**。  
23. **仅 hostname 不足**作为真容器证据。  
24. 本文件开发前发布；新增限制只追加。

---

## 7. 一句话

B3 目标：Claim 后可杀、有 Attempt 隔离与 fencing、默认无网且安全基线可 inspect 的容器执行——**不是**军工隔离，也不是 Windows 与 Linux 等价证明。
