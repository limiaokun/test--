"""B4/B3 boundary: resolve where an Assignment executes.

B3.0: Provider abstraction + fail-closed Docker placeholder.
Real Docker lifecycle is B3.1b+. Default remains local.
"""

from __future__ import annotations

from issue_fix_bot.platform.b3.provider import (
    DockerEnvironmentNotReady,
    DockerPlaceholderProvider,
    ExecutionEnvironment,
    ExecutionEnvironmentConfig,
    ExecutionEnvironmentMode,
    ExecutionEnvironmentProvider,
    LocalExecutionEnvironmentProvider,
    build_execution_environment_provider,
    resolve_execution_environment_mode,
)

DEFAULT_EXECUTION_ENVIRONMENT_PROVIDER: ExecutionEnvironmentProvider = (
    LocalExecutionEnvironmentProvider()
)

__all__ = [
    "DEFAULT_EXECUTION_ENVIRONMENT_PROVIDER",
    "DockerEnvironmentNotReady",
    "DockerPlaceholderProvider",
    "ExecutionEnvironment",
    "ExecutionEnvironmentConfig",
    "ExecutionEnvironmentMode",
    "ExecutionEnvironmentProvider",
    "LocalExecutionEnvironmentProvider",
    "build_execution_environment_provider",
    "resolve_execution_environment_mode",
]
