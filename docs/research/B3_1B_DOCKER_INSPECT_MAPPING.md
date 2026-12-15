# B3.1b — Docker Inspect → Baseline 字段映射（Round3）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 状态：`PLAN_REVISION_READY_FOR_REVIEW`  
> 关闭：GAP-F1 / F2 / **F4** / NEW-18 / R3-15/16  
> 原则：**缺失、未知、无法解析 = DENY**；Mock JSON ≠ DOCKER_PASS  
> 本轮**不**修改冻结版 Known Limitations；无法可靠证明的属性 → **V1 禁止 + DENY**（待日后 Limitations 条目由产品流程收录）

校验类型：

| 类型 | 含义 |
| --- | --- |
| EXIST | 字段必须存在且可解析 |
| EQ | 必须等于安全真值 |
| RANGE | 必须落在批准策略闭区间 / 集合内 |
| ABSENT | 必须缺失或空 |

字段名以 Docker Engine API 常见形状为准；SDK 差异可映射，但**不得**因缺字段默认通过。

---

## 1. 核心安全属性

| 安全属性 | 创建配置 | Inspect 字段 | 校验类型 | 校验条件 | 缺失/未知 |
| --- | --- | --- | --- | --- | --- |
| 非 root | `User` 非空非 root | `Config.User` | EQ | 解析 UID ≠ 0；禁空 | **DENY** |
| Cap Drop ALL | `CapDrop=["ALL"]`，`CapAdd=[]` | `HostConfig.CapDrop`/`CapAdd` | EQ | Drop 含 ALL；Add 空 | **DENY** |
| no-new-privileges | SecurityOpt 启用 | `HostConfig.SecurityOpt` | EQ | 存在 `no-new-privileges` 或 `no-new-privileges=true`；**拒绝** `=false` / 缺失 | **DENY** |
| 非 Privileged | `Privileged=false` | `HostConfig.Privileged` | EQ | `false` | **DENY** |
| 无 Docker Socket | 不挂载 | `Mounts` / `Binds` | ABSENT | 无 `docker.sock` | **DENY** |
| Readonly Rootfs | `true` | `HostConfig.ReadonlyRootfs` | EQ | `true` | **DENY** |
| Workspace mounts | 白名单 | `Mounts` | RANGE | ⊆ 批准 mount 集 | **DENY** |
| 受限 tmpfs | 固定键+选项 | `HostConfig.Tmpfs` | RANGE | 键 ⊆ 允许；含 noexec,nosuid | **DENY** |
| Seccomp **批准 profile** | 固定 profile | `HostConfig.SecurityOpt` | RANGE | 等于批准 `seccomp=<approved>` **或** 平台默认 profile 指纹；**拒绝** unconfined；**拒绝**「仅非 unconfined」宽松通过 | **DENY** |
| 镜像 digest | `repo@sha256:…` | `Config.Image` / `RepoDigests` | RANGE | ∈ 批准 digest 集 | **DENY** |
| Network none | `none` | `HostConfig.NetworkMode` | EQ | `none` | **DENY** |
| Env 白名单 | 仅允许键 | `Config.Env` | RANGE | 键 ⊆ 白名单；无 SECRET/TOKEN/API_KEY | **DENY** |
| 无端口发布 | 空 | `PortBindings` / `Ports` | ABSENT | 皆空 | **DENY** |
| 无 Devices | 空 | `HostConfig.Devices` | ABSENT | 空 | **DENY** |
| DeviceRequests | 空 / 不传 | `HostConfig.DeviceRequests` | ABSENT | `null` 或 `[]`；任何 GPU/CDI 请求 **DENY** | **DENY** |
| Sysctls | 空 / 不传 | `HostConfig.Sysctls` | ABSENT | `null` 或 `{}`；V1 **禁止**自定义 sysctl | **DENY** |
| RestartPolicy | `no` | `HostConfig.RestartPolicy.Name` | EQ | `no` | **DENY** |
| 固定 ENTRYPOINT/CMD | 平台 boot | `Config.Entrypoint`/`Cmd` | EQ | 等于平台常量 | **DENY** |

---

## 2. Namespace（GAP-F4）

| 属性 | 创建配置（V1） | Inspect | 校验 | 条件 | 缺失 |
| --- | --- | --- | --- | --- | --- |
| PID namespace | `PidMode=""`（容器私有，非 host） | `HostConfig.PidMode` | EQ/ABSENT | **禁止** `host`；空或默认私有 | host→**DENY**；字段不可解析→**DENY** |
| IPC namespace | `IpcMode="private"` 或默认非 host | `HostConfig.IpcMode` | RANGE | ∈ {`private`,`shareable`,``}；**禁止** `host` 与任意 `container:…` | **DENY** |
| UTS namespace | 非 host | `HostConfig.UTSMode` | EQ/ABSENT | **禁止** `host` | **DENY** |
| Userns | 默认；V1 不要求 host userns | `HostConfig.UsernsMode` | RANGE | 空或批准值；**禁止**意外特权映射若可检测 | 不可靠时：**DENY 非空未知** |
| Cgroupns | `CgroupnsMode=private`（若引擎支持） | `HostConfig.CgroupnsMode` | EQ | 支持则必须 `private`；引擎无字段 → 记 OPTIONAL 但不放宽其他 DENY | 支持却缺失→**DENY** |

V1 决定：**禁止** host pid/ipc/uts；禁止与其他容器共享 IPC。无法可靠 inspect → **DENY**（不静默跳过）。

---

## 3. 资源上限 — 批准范围（非仅 `>0`）

平台配置（编码时常量 / 策略文件；下表为 **B3.1b V1 默认批准闭区间**，可按部署收紧，**不可放宽越过上界而不改计划**）：

| 资源 | 创建字段 | Inspect | RANGE（V1 默认） | 缺失/越界 |
| --- | --- | --- | --- | --- |
| CPU | `NanoCpus` | `HostConfig.NanoCpus` | `1e8 … 4e9`（0.1–4 CPU）；**或** 等价 `CpuQuota/CpuPeriod` 换算落入同区间 | **DENY** |
| Memory | `Memory` | `HostConfig.Memory` | `64MiB … 4GiB`（字节） | **DENY** |
| PIDs | `PidsLimit` | `HostConfig.PidsLimit` | `64 … 4096` | **DENY**（含 ≤0 / null） |

**禁止**把「有限且 >0」当作已合理。  
超额、缺字段、0、无限制（0 常表示 unlimited）→ **DENY**。

---

## 4. AppArmor / SELinux

| 属性 | 条件 | 校验 | 处理 |
| --- | --- | --- | --- |
| AppArmor | 宿主支持 | `AppArmorProfile` ∈ 批准集 | 支持却不符 → **DENY**；不支持 → OPTIONAL（不放宽其他项） |
| SELinux | 宿主支持 | SecurityOpt 含批准 `label=…` | 同上 |

---

## 5. 无法可靠证明时的 V1 策略

| 情况 | 行为 |
| --- | --- |
| Inspect 缺字段 / null / 类型错误 | **DENY** arm |
| 引擎版本无 DeviceRequests 字段 | 视为 ABSENT 通过**仅当**创建路径保证未设置；若无法证明 → **DENY** |
| Seccomp 无法读出具体 profile 名 | **DENY**（不得「非 unconfined 即可」） |
| no-new-privileges 仅模糊子串匹配 | **DENY**（须精确启用真值） |

待产品收录的验证边界（**本轮不改冻结 Limitations 正文**）：host userns 深度证明、部分 SecurityOpt 解析差异 —— 计划层已默认 DENY。

---

## 6. 绑定校验（防旧容器复用）

- `container_id` == `bound_container_id`  
- labels `b3.attempt_id` / `b3.generation` == Attempt  
- `baseline_*` 持久化后不可被他代复用  

不匹配 → **DENY arm**。
