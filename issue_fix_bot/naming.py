def branch_for_issue(issue_number: int) -> str:
    return f"bot/issue-{issue_number}"


def branch_for_ci(sha: str) -> str:
    short = sha.strip().lower()[:7]
    if not short:
        raise ValueError("sha is required for CI fix branches")
    return f"bot/ci-{short}"


def resolve_branch_name(*, issue_number: int, branch_name: str | None = None) -> str:
    return branch_name or branch_for_issue(issue_number)
