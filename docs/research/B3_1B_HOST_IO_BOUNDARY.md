# B3.1b — 宿主机项目 I/O 边界

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 状态：`PLAN_REVISION_READY_FOR_REVIEW`  
> 关闭：GAP-H1 / NEW-16 / NEW-17  
> 原则：Docker 模式 **禁止静默 Local fallback**；Agent 项目 I/O 仅经 Docker ToolExecutor

---

## 1. 分类图例

| 标签 | 含义 |
| --- | --- |
| **DOCKER_TOOL** | 允许：经 DockerToolExecutor 在容器内执行 |
| **HOST_PLATFORM** | 允许：宿主机平台管理路径（Apply / Gate / Delivery 编排） |
| **HOST_AGENT_IO_DENY** | 禁止：宿主机 Agent 对项目树读写/搜索/执行 |
| **ARTIFACT_RO** | 有条件：容器 confirmed stopped 后只读收集 |

---

## 2. 入口逐项

| 入口 | 当前风险点（基线） | Docker 模式归类 | 切断方式（设计） |
| --- | --- | --- | --- |
| Agent Context 构建 | 可能扫宿主机 repo | **HOST_AGENT_IO_DENY**（对项目源码树） | Context 仅用已注入元数据 / 容器内只读视图；禁宿主机 walk 项目 |
| Shell / 命令执行 | Local shell | **DOCKER_TOOL** | ToolRouter 仅路由 Docker；LocalShell 未 arm 即拒 |
| 文件读取 | 宿主机 open | **DOCKER_TOOL** | 同上 |
| 文件写入 | 宿主机 write | **DOCKER_TOOL** | 同上；写保护绑定 Attempt |
| 文件列表 | listdir | **DOCKER_TOOL** | 同上 |
| 文件搜索 | grep/glob 宿主机 | **DOCKER_TOOL** | 同上 |
| Git | 宿主机 git | **DOCKER_TOOL**（容器内）或 **HOST_PLATFORM**（Integration Apply 专用） | Agent 路径禁止宿主机 git；Apply 用 integration workspace |
| 测试 | 宿主机 pytest 等 | **DOCKER_TOOL** | 容器内 |
| 构建 | 宿主机 build | **DOCKER_TOOL** | 容器内 |
| Artifact 收集与索引 | 扫 workspace | **ARTIFACT_RO** | 见 §3 |
| mini-swe 工具封装 | 可能直连本地 FS | **HOST_AGENT_IO_DENY** / **DOCKER_TOOL** | 封装层强制 executor=docker；本地适配器禁用 |
| Agent 内部文件 API | 任意 path | **HOST_AGENT_IO_DENY** | 路径校验 + 模式开关；Docker 模式拒绝 host path |

---

## 3. 平台宿主机 Artifact 收集（ARTIFACT_RO）

| 要求 | 规则 |
| --- | --- |
| 开始前状态 | Attempt `stopped_confirmed=1`；`tools_armed=0`；无 inflight tool |
| Container | **必须** confirmed stopped；daemon 不可用 → 收集拒绝 |
| 访问对象 | 仅 Agent sandbox 规范目录 `…/sandboxes/{execution_id}/workspace`（方案 B） |
| 权限 | **只读**；禁止写、禁止 chmod 放宽 |
| 符号链接 | 拒绝跟随越界；realpath 必须落在 sandbox 根下 |
| 与新 Attempt / Apply 并发 | 收集期间持有只读世代锁或要求无活跃 Writer；Apply 目标为 **integration** 目录，不得与收集写冲突 |
| 绑定 | 产物清单记录 `attempt_id` + `attempt_generation` + content hash；Gate 校验一致 |
| 冻结 | Agent 容器停止确认前，**禁止**把变化中目录当最终 Patch |

---

## 4. Local fallback

| 场景 | 行为 |
| --- | --- |
| `execution_mode=docker` 且 Docker 不可用 | **失败**；不得切 Local |
| ToolExecutor 工厂找不到 Docker | **失败** |
| 测试未标记 LIVE | 不启动真实容器；不假装隔离通过 |

---

## 5. 验收（计划，未执行）

- NEW-16：Docker 模式调用宿主机 Agent 文件工具 → 拒绝  
- NEW-17：Artifact 收集违反 stopped/只读/越界 → 拒绝  
- T-1B-16：daemon 不可用 fail-closed  
