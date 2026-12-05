# B4 Assignment 调度 — Known Limitations

> 日期：2026-12-05 · V1

1. **跨进程 Queue claim**  
   File queue 依赖进程内锁；多进程/多机同时 claim **未**证明安全。Agent 并发额度在 **同一 SQLite DB** 上条件更新可串行化本机多连接，但多机多 DB 文件不在范围。

2. **Assignment ↔ Queue 非跨存储原子**  
   采用 DB 先行 + `dispatch_attempt_id` 幂等入队 + 对账思路；**不宣称**两存储原子一致。enqueue 失败路径会回滚 QUEUED 并释放额度。

3. **无优先级老化（aging）**  
   排序为 `(-priority, created_at, id)`。持续高优先级涌入可使低优先级饥饿；**不得**声称 Priority+FIFO 已解决饥饿。

4. **Docker / B3**  
   `ExecutionEnvironmentProvider` 仅 local 默认实现；不创建/销毁容器。

5. **选人范围**  
   V1 优先校验已绑定 `agent_instance_id`；不做跨租户全局闲置池抢占。

6. **Worker 异常与 lease**  
   lease 过期 reclaim 后 Assignment 可能短暂停在 QUEUED/RUNNING；完整「lease→RETRY_PENDING+释放」对账可后续增强，V1 依赖 complete/cancel/reconcile 路径。

7. **批量 orch complete**  
   仍可作为运维兜底批量终态；正式路径应信赖 execution 完成回调。

8. **不宣称 B4 PASS**  
   本批次交付实现与测试；正式验收以独立 QA 为准。
