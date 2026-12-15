# B3.1b — ACL 决策表复核决定（C1 条件 #3 · Agent B）

> 日期：2026-12-06  
> 轮次：最后一轮独立复核（B.1/B.2/B.3 修订后再审）  
> 基线 HEAD：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> ACL SHA256：`5AAAB40AB8C11CFC76FE2786BE8177FEBD79DA21EDE548D230E4154C5F0B9EC0`  
> 配套报告：[`B3_1B_ACL_REVIEW_REPORT_FINAL.md`](./B3_1B_ACL_REVIEW_REPORT_FINAL.md)

---

## 最终结论

# **CONDITIONAL**

| 项 | 决定 |
| --- | --- |
| ACL 设计方向 | **基本认可**（非 REJECTED） |
| B.1 | **关闭（设计）** |
| B.2 | **未关** — Execution 状态枚举/授权接线 |
| B.3 | **关闭（设计）** |
| **C1 条件 #3** | **不关闭**（保持开放） |
| C1 总体 | **`C1_CONDITIONAL`** |
| Broker / Credential 编码 | **不启动** |
| takeover / Reclaim 安装合入 | **不允许** |
| 产品代码 / Migration | **0**（本轮未改） |
| Docker Live / 测试 | 未执行 / **NOT_RUN** |

**不是** APPROVED（不足以关闭 #3）。  
**不是** REJECTED（B.1/B.3 已关；无需推翻 Capability/三元身份模型）。

---

## 关闭 #3 最低门槛

1. 钉死与 `@86164a0` store 对齐的 Execution 状态允许/拒绝集（含 `TIMED_OUT`；处理无依据的 `STOPPED`）。  
2. 将终态拒绝统一接入 mutate 类 `may_operate_*_view` / `authorize_*`（只读例外按 ACL §3.2）。  
3. 再交 Agent B 复核。

---

## 冻结

| 项 | 值 |
| --- | --- |
| 复核角色 | Agent B |
| 条件 #3 | **OPEN · CONDITIONAL** |
| 建议关闭 #3 | **否** |
| 阶段二 Broker/Credential | **未授权** |
| 附注 | 工作区存在对 `B3_KNOWN_LIMITATIONS.md` 的未提交修改；非本决定授权 |
