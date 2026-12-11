from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from loguru import logger

from cfx_examiner.utils.paths import PROJECT_ROOT, VALIDATOR_REGISTRY_PATH

DEFAULT_GITLAB_TARGET_BRANCH = "bot/generated-validators"


@dataclass
class GitLabSyncConfig:
    token: str
    base_url: str
    project_path: str
    target_branch: str


def _load_gitlab_sync_config() -> GitLabSyncConfig | None:
    load_dotenv()

    token = str(
        os.getenv("GIT_TOKEN") or os.getenv("GITLAB_TOKEN") or ""
    ).strip()
    if not token:
        logger.warning("gitlab sync skipped: token not configured")
        return None

    repo_url = str(os.getenv("GITLAB_REPO_URL") or "").strip()
    target_branch = str(
        os.getenv("GITLAB_TARGET_BRANCH") or DEFAULT_GITLAB_TARGET_BRANCH
    ).strip()

    if not repo_url:
        logger.warning("gitlab sync skipped: repository URL is missing")
        return None

    parsed = urlsplit(repo_url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("GITLAB_REPO_URL is invalid.")

    project_path = parsed.path.strip("/")
    if project_path.endswith(".git"):
        project_path = project_path[:-4]
    if not project_path:
        raise ValueError("GITLAB_REPO_URL must include a project path.")

    return GitLabSyncConfig(
        token=token,
        base_url=f"{parsed.scheme}://{parsed.netloc}",
        project_path=project_path,
        target_branch=target_branch or DEFAULT_GITLAB_TARGET_BRANCH,
    )


def _gitlab_request(
    config: GitLabSyncConfig,
    method: str,
    path: str,
    *,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    url = f"{config.base_url}/api/v4{path}"
    if query:
        url = f"{url}?{urlencode(query, doseq=True)}"

    headers = {
        "PRIVATE-TOKEN": config.token,
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")

    request = Request(url=url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(
            f"GitLab API {method} {path} failed: HTTP {exc.code} {detail}"
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"Unable to connect to GitLab: {exc}") from exc

    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return raw.decode("utf-8", errors="ignore")


def _project_id(config: GitLabSyncConfig) -> str:
    return quote(config.project_path, safe="")


def _repo_relative_path(path: Path) -> str:
    return str(path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")


def _file_exists_on_branch(
    config: GitLabSyncConfig,
    *,
    file_path: str,
    branch: str,
) -> bool:
    encoded_project = _project_id(config)
    encoded_file = quote(file_path, safe="")
    try:
        _gitlab_request(
            config,
            "GET",
            f"/projects/{encoded_project}/repository/files/{encoded_file}",
            query={"ref": branch},
        )
        return True
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return False
        raise


def _ensure_branch(config: GitLabSyncConfig) -> None:
    encoded_project = _project_id(config)
    encoded_branch = quote(config.target_branch, safe="")
    try:
        _gitlab_request(
            config,
            "GET",
            f"/projects/{encoded_project}/repository/branches/{encoded_branch}",
        )
        logger.info("gitlab sync branch exists: {}", config.target_branch)
        return
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            raise

    project_info = _gitlab_request(config, "GET", f"/projects/{encoded_project}")
    default_branch = str(project_info.get("default_branch") or "master")
    _gitlab_request(
        config,
        "POST",
        f"/projects/{encoded_project}/repository/branches",
        body={
            "branch": config.target_branch,
            "ref": default_branch,
        },
    )
    logger.info(
        "gitlab sync branch created: {} from {}",
        config.target_branch,
        default_branch,
    )


def sync_generated_validator_to_gitlab(
    *,
    script_path: str | Path,
    rule_id: str,
    event_name: str,
) -> tuple[bool, str]:
    config = _load_gitlab_sync_config()
    if config is None:
        return False, "GitLab sync skipped because its configuration is incomplete."

    logger.info(
        "gitlab sync start: event_name={}, rule_id={}, branch={}, project={}",
        event_name,
        rule_id,
        config.target_branch,
        config.project_path,
    )

    script_file = Path(script_path).resolve()
    registry_file = VALIDATOR_REGISTRY_PATH.resolve()
    if not script_file.exists():
        logger.error("gitlab sync failed: script file missing: {}", script_file)
        return False, "GitLab sync skipped because the script file is missing."
    if not registry_file.exists():
        logger.error("gitlab sync failed: registry file missing: {}", registry_file)
        return False, "GitLab sync skipped because registry.json is missing."

    _ensure_branch(config)

    files_to_sync = [script_file, registry_file]
    actions: list[dict[str, Any]] = []
    for file_path in files_to_sync:
        repo_path = _repo_relative_path(file_path)
        action = (
            "update"
            if _file_exists_on_branch(
                config,
                file_path=repo_path,
                branch=config.target_branch,
            )
            else "create"
        )
        actions.append(
            {
                "action": action,
                "file_path": repo_path,
                "content": file_path.read_text(encoding="utf-8"),
            }
        )

    encoded_project = _project_id(config)
    _gitlab_request(
        config,
        "POST",
        f"/projects/{encoded_project}/repository/commits",
        body={
            "branch": config.target_branch,
            "commit_message": f"chore: sync generated validator {rule_id} for {event_name}",
            "actions": actions,
        },
    )
    logger.info(
        "gitlab sync commit created: branch={}, files={}",
        config.target_branch,
        [action["file_path"] for action in actions],
    )
    return True, f"Synced to GitLab branch {config.target_branch}."
