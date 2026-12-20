"""REL-021/022: first-boot readiness, env validation, admin bootstrap gates."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from issue_fix_bot.platform.config import PlatformSettings
from issue_fix_bot.platform.store import PlatformStore

DEV_SESSION_SECRET = "dev-insecure-session-secret"
PLACEHOLDER_SESSION_SECRET = "REPLACE_WITH_LONG_RANDOM_STRING"


@dataclass(frozen=True)
class CheckItem:
    id: str
    ok: bool
    level: str  # error | warning | info
    message: str
    hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SetupStatus:
    ready: bool
    bootstrap_needed: bool
    bootstrap_open: bool
    admin_initialized: bool
    allow_signups: bool
    bootstrap_admin_logins: list[str]
    checks: list[CheckItem]
    user_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "bootstrap_needed": self.bootstrap_needed,
            "bootstrap_open": self.bootstrap_open,
            "admin_initialized": self.admin_initialized,
            "allow_signups": self.allow_signups,
            "bootstrap_admin_logins": self.bootstrap_admin_logins,
            "user_count": self.user_count,
            "checks": [c.to_dict() for c in self.checks],
        }


class BootstrapDenied(PermissionError):
    """Raised when OAuth login is not allowed for bootstrap / signup policy."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _truthy(raw: str | None, default: bool = True) -> bool:
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def parse_bootstrap_admin_logins(env: dict[str, str] | None = None) -> list[str]:
    source = os.environ if env is None else env
    raw = (source.get("ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS") or "").strip()
    if not raw:
        return []
    return [part.strip().lstrip("@").lower() for part in raw.split(",") if part.strip()]


def allow_signups(env: dict[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    return _truthy(source.get("ISSUE_FIX_BOT_ALLOW_SIGNUPS"), default=True)


def _is_local_public_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".local")


def _check_redis(env: dict[str, str]) -> CheckItem:
    url = (env.get("ISSUE_FIX_BOT_REDIS_URL") or "").strip()
    if not url:
        return CheckItem(
            id="redis",
            ok=True,
            level="info",
            message="未配置 Redis（文件队列仍可用）",
            hint="Compose / 多 worker 时设置 ISSUE_FIX_BOT_REDIS_URL",
        )
    try:
        import redis  # type: ignore
    except ImportError:
        return CheckItem(
            id="redis",
            ok=False,
            level="warning",
            message="已配置 REDIS_URL 但未安装 redis 包",
            hint="uv sync / pip install redis",
        )
    try:
        client = redis.Redis.from_url(url, socket_connect_timeout=1.5, socket_timeout=1.5)
        client.ping()
        return CheckItem(id="redis", ok=True, level="info", message="Redis 可达")
    except Exception as exc:  # noqa: BLE001
        return CheckItem(
            id="redis",
            ok=False,
            level="warning",
            message=f"Redis 不可达：{exc}",
            hint="检查 ISSUE_FIX_BOT_REDIS_URL 与 redis 服务",
        )


def collect_setup_status(
    *,
    settings: PlatformSettings,
    store: PlatformStore | None = None,
    env: dict[str, str] | None = None,
    repo_root: Path | None = None,
    check_redis: bool = True,
) -> SetupStatus:
    source = dict(os.environ if env is None else env)
    checks: list[CheckItem] = []

    # --- platform enabled ---
    if not settings.enabled:
        checks.append(
            CheckItem(
                id="platform",
                ok=False,
                level="error",
                message="平台未启用",
                hint="设置 ISSUE_FIX_BOT_PLATFORM_ENABLED=1",
            )
        )
    else:
        checks.append(CheckItem(id="platform", ok=True, level="info", message="平台已启用"))

    # --- session secret (REL-022) ---
    secret = settings.session_secret
    insecure = secret in {DEV_SESSION_SECRET, PLACEHOLDER_SESSION_SECRET} or len(secret) < 16
    local = _is_local_public_url(settings.public_base_url)
    if insecure and not local:
        checks.append(
            CheckItem(
                id="session_secret",
                ok=False,
                level="error",
                message="生产环境仍使用默认/占位 SESSION_SECRET",
                hint="设置足够长的 ISSUE_FIX_BOT_SESSION_SECRET 随机串",
            )
        )
    elif insecure:
        checks.append(
            CheckItem(
                id="session_secret",
                ok=False,
                level="warning",
                message="SESSION_SECRET 为开发默认值",
                hint="部署前务必替换 ISSUE_FIX_BOT_SESSION_SECRET",
            )
        )
    else:
        checks.append(
            CheckItem(id="session_secret", ok=True, level="info", message="SESSION_SECRET 已配置")
        )

    # --- public base url ---
    if not settings.public_base_url:
        checks.append(
            CheckItem(
                id="public_base_url",
                ok=False,
                level="error",
                message="缺少 PUBLIC_BASE_URL",
                hint="设置 ISSUE_FIX_BOT_PUBLIC_BASE_URL",
            )
        )
    else:
        checks.append(
            CheckItem(
                id="public_base_url",
                ok=True,
                level="info",
                message=f"PUBLIC_BASE_URL={settings.public_base_url}",
            )
        )

    # --- oauth ---
    if settings.oauth_configured:
        checks.append(CheckItem(id="oauth", ok=True, level="info", message="GitHub OAuth 已配置"))
    else:
        checks.append(
            CheckItem(
                id="oauth",
                ok=False,
                level="error",
                message="未配置 GitHub OAuth",
                hint="设置 ISSUE_FIX_BOT_OAUTH_CLIENT_ID / SECRET",
            )
        )

    # --- database ---
    db_path = settings.db_path
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if store is not None:
            with store.db.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            checks.append(
                CheckItem(
                    id="database",
                    ok=True,
                    level="info",
                    message=f"SQLite 可写：{db_path}",
                )
            )
        else:
            checks.append(
                CheckItem(
                    id="database",
                    ok=True,
                    level="info",
                    message=f"数据库路径：{db_path}",
                )
            )
    except Exception as exc:  # noqa: BLE001
        checks.append(
            CheckItem(
                id="database",
                ok=False,
                level="error",
                message=f"数据库不可用：{exc}",
                hint="检查 ISSUE_FIX_BOT_PLATFORM_DB 目录权限",
            )
        )

    # --- github app (optional) ---
    app_id = settings.github_app_id
    key_file = (source.get("ISSUE_FIX_BOT_APP_PRIVATE_KEY_FILE") or "").strip()
    if app_id and key_file and Path(key_file).is_file():
        checks.append(
            CheckItem(id="github_app", ok=True, level="info", message="GitHub App 凭证已就绪")
        )
    elif app_id or key_file:
        checks.append(
            CheckItem(
                id="github_app",
                ok=False,
                level="warning",
                message="GitHub App 配置不完整",
                hint="同时设置 APP_ID 与 PRIVATE_KEY_FILE",
            )
        )
    else:
        checks.append(
            CheckItem(
                id="github_app",
                ok=True,
                level="info",
                message="未配置 GitHub App（可后续在引导中安装）",
            )
        )

    # --- model key (optional warning) ---
    has_model = bool(
        (source.get("DEEPSEEK_API_KEY") or "").strip()
        or (source.get("OPENAI_API_KEY") or "").strip()
        or (source.get("ANTHROPIC_API_KEY") or "").strip()
    )
    if has_model:
        checks.append(CheckItem(id="model", ok=True, level="info", message="检测到模型 API Key"))
    else:
        checks.append(
            CheckItem(
                id="model",
                ok=True,
                level="warning",
                message="未检测到模型 API Key",
                hint="设置 DEEPSEEK_API_KEY 或在控制台「设置」写入",
            )
        )

    # --- env example files present (REL-022) ---
    root = repo_root
    if root is None and store is not None:
        root = Path(settings.db_path).resolve().parent.parent
    if root is not None:
        examples = [
            root / "deploy" / "env.production.example",
            root / "deploy" / "compose.env.example",
        ]
        missing = [str(p.relative_to(root)) for p in examples if not p.is_file()]
        if missing:
            checks.append(
                CheckItem(
                    id="env_examples",
                    ok=False,
                    level="warning",
                    message=f"缺少示例配置：{', '.join(missing)}",
                )
            )
        else:
            checks.append(
                CheckItem(id="env_examples", ok=True, level="info", message="环境变量示例文件齐全")
            )

    if check_redis:
        checks.append(_check_redis(source))

    # --- logging (REL-025) ---
    log_file = (source.get("ISSUE_FIX_BOT_LOG_FILE") or "").strip()
    if not log_file and repo_root is not None:
        log_file = str(Path(repo_root).resolve() / ".issue-fix-bot" / "logs" / "issue-fix-bot.log")
    if log_file:
        parent = Path(log_file).parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            checks.append(
                CheckItem(
                    id="logging",
                    ok=True,
                    level="info",
                    message=f"日志目录可写：{parent}",
                )
            )
        except OSError as exc:
            checks.append(
                CheckItem(
                    id="logging",
                    ok=False,
                    level="warning",
                    message=f"日志目录不可写：{exc}",
                    hint="检查 ISSUE_FIX_BOT_LOG_FILE 路径权限",
                )
            )
    else:
        checks.append(
            CheckItem(
                id="logging",
                ok=True,
                level="info",
                message="日志输出到 stderr（未指定 LOG_FILE）",
            )
        )

    # --- schema migrations (REL-024) ---
    try:
        from issue_fix_bot.platform.migrate import migration_status

        mig = migration_status(settings.db_path)
        if mig.up_to_date:
            checks.append(
                CheckItem(
                    id="schema",
                    ok=True,
                    level="info",
                    message=f"数据库迁移已是最新（{mig.current or mig.head}）",
                )
            )
        else:
            checks.append(
                CheckItem(
                    id="schema",
                    ok=False,
                    level="warning",
                    message=f"待执行迁移：{', '.join(mig.pending)}",
                    hint="运行 issue-fix-bot db migrate --repo-root .",
                )
            )
    except Exception as exc:  # noqa: BLE001
        checks.append(
            CheckItem(
                id="schema",
                ok=False,
                level="warning",
                message=f"无法读取迁移状态：{exc}",
            )
        )

    user_count = 0
    if store is not None:
        user_count = store.count_users()
    admin_initialized = user_count > 0
    bootstrap_needed = not admin_initialized
    logins = parse_bootstrap_admin_logins(source)
    signups = allow_signups(source)

    if bootstrap_needed:
        if logins:
            checks.append(
                CheckItem(
                    id="admin_bootstrap",
                    ok=True,
                    level="info",
                    message=f"等待首个管理员登录（允许：{', '.join(logins)}）",
                    hint="使用名单内 GitHub 账号完成首次 OAuth",
                )
            )
        else:
            checks.append(
                CheckItem(
                    id="admin_bootstrap",
                    ok=True,
                    level="info",
                    message="等待首个 GitHub 登录成为管理员（owner）",
                    hint="可选设置 ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS 限制首个账号",
                )
            )
    else:
        checks.append(
            CheckItem(
                id="admin_bootstrap",
                ok=True,
                level="info",
                message=f"管理员已初始化（用户数={user_count}）",
            )
        )
        if not signups:
            checks.append(
                CheckItem(
                    id="signups",
                    ok=True,
                    level="info",
                    message="新用户注册已关闭（ALLOW_SIGNUPS=0）",
                )
            )

    ready = all(c.ok or c.level != "error" for c in checks)
    return SetupStatus(
        ready=ready,
        bootstrap_needed=bootstrap_needed,
        bootstrap_open=bootstrap_needed,
        admin_initialized=admin_initialized,
        allow_signups=signups,
        bootstrap_admin_logins=logins,
        checks=checks,
        user_count=user_count,
    )


def assert_oauth_login_allowed(
    store: PlatformStore,
    *,
    github_login: str,
    github_id: int,
    env: dict[str, str] | None = None,
) -> None:
    """Gate first-boot admin and subsequent signups (REL-021)."""
    source = dict(os.environ if env is None else env)
    existing = store.get_user_by_github_id(github_id)
    if existing is not None:
        return

    user_count = store.count_users()
    login = github_login.strip().lstrip("@").lower()
    allowed = parse_bootstrap_admin_logins(source)

    if user_count == 0:
        if allowed and login not in allowed:
            raise BootstrapDenied(
                "bootstrap_admin_required",
                f"首次启动仅允许管理员登录：{', '.join(allowed)}",
            )
        return

    if not allow_signups(source):
        raise BootstrapDenied(
            "signups_disabled",
            "管理员已初始化且 ISSUE_FIX_BOT_ALLOW_SIGNUPS=0，拒绝新用户",
        )


def format_doctor_report(status: SetupStatus) -> str:
    lines = [
        f"ready={'yes' if status.ready else 'no'}",
        f"admin_initialized={'yes' if status.admin_initialized else 'no'}",
        f"bootstrap_needed={'yes' if status.bootstrap_needed else 'no'}",
        f"user_count={status.user_count}",
        f"allow_signups={'yes' if status.allow_signups else 'no'}",
        "",
        "checks:",
    ]
    for item in status.checks:
        mark = "OK" if item.ok else item.level.upper()
        line = f"  [{mark}] {item.id}: {item.message}"
        if item.hint and not item.ok:
            line += f"  ({item.hint})"
        lines.append(line)
    return "\n".join(lines) + "\n"
