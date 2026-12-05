# B3 Docker Sandbox — Known Limitations（最终修订版）

> 基线：`0399299` · 编码后只追加、不删改冒充已解决  
> Docker ≠ 绝对安全隔离

---

## 1. 隔离与宿主

1. 共享内核；非 gVisor/Kata。  
2. Windows/Desktop ≠ Linux CI 证据。  
3. Workspace 绑定挂载 = 容器可写宿主机该目录。  
4. **V1 Agent 主循环在宿主机**：宿主机仍暴露 Worker 进程面；隔离的是**项目工具命令**，不是整个 Python Agent。  
5. AppArmor/SELinux 仅支持时启用。

---

## 2. Runtime 改造未完成前

6. 今日平台路径仍强制 local、无 ToolExecutor fencing——**属现状缺口**，不在「已交付」之列。  
7. 改造完成前不得宣称「项目命令已禁止宿主机 Shell」。

---

## 3. 运维与恢复

8. `require_docker` 硬失败。  
9. Orphan/lease 扫描非实时。  
10. STOP_FAILED 可能需人工清理。  
11. 重启默认偏保守 reclaim，可能打断长任务。  
12. DB↔Queue 非原子：依赖对账，不宣称跨存储事务。

---

## 4. 安全与网络

13. Blocklist 可绕过。  
14. 默认容器 `network=none`；LLM 在宿主机——宿主机出网策略另管。  
15. 禁止长期凭据进容器；逃逸后不保证。  
16. 身份上容器内自证文件**不可单独采信**。

---

## 5. 产品边界

17. B1/B4/B2 CONDITIONAL 条件不消失。  
18. 容器成功 ≠ Apply/Publish。  
19. Validation 线程取消缺口不因 B3 自动关闭。  
20. Mock ≠ DOCKER_PASS。

---

## 6. 一句话

B3 V1：宿主机 Agent/LLM + 经 fencing 的容器工具执行 + Claim 后 provision + 可 inspect 的安全基线——**不是**全进程入容器，也不是军工隔离。
