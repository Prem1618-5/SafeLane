"""
SafeLane CLI & GitHub Actions Runner

Executes the SafeLane Change Assurance Fabric directly inside CI/CD pipelines
(like GitHub Actions) without needing an external webhook server.
"""

import os
import sys
import json
import asyncio
import logging
import httpx
from datetime import datetime, timezone

from safelane.contracts import PRPayload, RepoContext, VerdictReport
from safelane.fabric.controller import orchestrate
from safelane.fabric.publisher import render_comment

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("safelane.cli")


async def run_github_actions():
    """Entrypoint when running inside a GitHub Actions workflow."""
    event_path = os.getenv("GITHUB_EVENT_PATH")
    gh_token = os.getenv("GITHUB_TOKEN")
    step_summary_file = os.getenv("GITHUB_STEP_SUMMARY")
    
    if not event_path or not os.path.exists(event_path):
        logger.error("GITHUB_EVENT_PATH not found or invalid.")
        sys.exit(1)

    with open(event_path, "r", encoding="utf-8") as f:
        event_data = json.load(f)

    # Check if this is a PR event
    pr_data = event_data.get("pull_request")
    repo_data = event_data.get("repository", {})
    repo_full_name = repo_data.get("full_name", os.getenv("GITHUB_REPOSITORY", "unknown/repo"))

    if not pr_data:
        logger.info("Not a pull_request event (e.g. push event). Running smoke analysis on latest commit.")
        head_commit = event_data.get("head_commit", {})
        payload = PRPayload(
            pr_number=0,
            repo=repo_full_name,
            changed_files=head_commit.get("modified", []) + head_commit.get("added", []),
            diff="",
            timestamp=datetime.now(timezone.utc),
            head_sha=event_data.get("after", head_commit.get("id", "HEAD")),
            skip_autofix=True,
        )
        report = await orchestrate(payload, RepoContext(owner=repo_full_name.split("/")[0], repo=repo_full_name.split("/")[1] if "/" in repo_full_name else repo_full_name, gh_token=gh_token))
        _write_summary(step_summary_file, report)
        return

    pr_number = pr_data.get("number")
    head_sha = pr_data.get("head", {}).get("sha", "")
    diff_url = pr_data.get("diff_url")
    
    logger.info(f"Analyzing PR #{pr_number} on {repo_full_name} (commit {head_sha[:7] if head_sha else 'HEAD'})")

    # Fetch PR diff and changed files from GitHub API
    diff_text = ""
    changed_files = []
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Fetch changed files
        try:
            files_resp = await client.get(
                f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}/files",
                headers=headers,
            )
            if files_resp.status_code == 200:
                files_json = files_resp.json()
                changed_files = [item.get("filename") for item in files_json if item.get("filename")]
                logger.info(f"Found {len(changed_files)} changed files: {changed_files}")
        except Exception as e:
            logger.warning(f"Could not fetch changed files list: {e}")

        # 2. Fetch diff
        try:
            diff_headers = headers.copy()
            diff_headers["Accept"] = "application/vnd.github.v3.diff"
            diff_resp = await client.get(
                f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}",
                headers=diff_headers,
            )
            if diff_resp.status_code == 200:
                diff_text = diff_resp.text
                logger.info(f"Fetched diff ({len(diff_text)} chars)")
        except Exception as e:
            logger.warning(f"Could not fetch diff: {e}")

    # Build PRPayload
    owner, _, repo_name = repo_full_name.partition("/")
    repo_context = RepoContext(
        owner=owner,
        repo=repo_name,
        gh_token=gh_token,
    )

    payload = PRPayload(
        pr_number=pr_number,
        repo=repo_full_name,
        changed_files=changed_files,
        diff=diff_text,
        timestamp=datetime.now(timezone.utc),
        head_sha=head_sha,
        skip_autofix=False,
    )

    # Run the Change Assurance Fabric
    report: VerdictReport = await orchestrate(payload, repo_context)

    # Render Markdown Report
    comment_body = render_comment(report)

    # 1. Write to GitHub Actions Job Summary (visible in Actions tab)
    _write_summary(step_summary_file, report)

    # 2. Post comment to GitHub PR
    if gh_token and pr_number > 0:
        await _post_pr_comment(repo_full_name, pr_number, comment_body, gh_token)

    # 3. Print report to console
    print("\n" + "=" * 60)
    print(f"SAFELANE VERDICT: {report.decision.upper()} (Score: {report.confidence_score}/100)")
    print("=" * 60)
    print(comment_body)
    print("=" * 60 + "\n")

    # 4. Fail the workflow step if BLOCKED
    if report.decision == "blocked":
        logger.error(f"SafeLane PR Gate: Deployment confidence score ({report.confidence_score}/100) is BLOCKED.")
        sys.exit(1)
    else:
        logger.info(f"SafeLane PR Gate: GREENLIGHT ({report.confidence_score}/100). Safe to deploy.")
        sys.exit(0)


def _write_summary(summary_path: str | None, report: VerdictReport):
    if not summary_path:
        return
    try:
        content = render_comment(report)
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(content + "\n")
    except Exception as e:
        logger.warning(f"Could not write to GITHUB_STEP_SUMMARY: {e}")


async def _post_pr_comment(repo: str, pr_number: int, body: str, token: str):
    url = f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments"
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            resp = await client.post(url, headers=headers, json={"body": body})
            if resp.status_code in (200, 201):
                logger.info(f"Successfully posted SafeLane report comment on PR #{pr_number}")
            else:
                logger.warning(f"GitHub API comment error: HTTP {resp.status_code}: {resp.text}")
        except Exception as e:
            logger.warning(f"Failed to post comment to PR: {e}")


if __name__ == "__main__":
    asyncio.run(run_github_actions())
