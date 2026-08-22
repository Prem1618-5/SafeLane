import httpx
import base64
import logging

logger = logging.getLogger('safelane.platform')

WORKFLOW_TEMPLATE = """
name: SafeLane PR Gate
on:
  pull_request:
    types: [opened, synchronize, reopened]

jobs:
  safelane_analysis:
    runs-on: ubuntu-latest
    steps:
      - name: Trigger SafeLane Orchestrator
        uses: actions/github-script@v7
        env:
          SAFELANE_ORCHESTRATOR_URL: {orchestrator_url}
          SAFELANE_WEBHOOK_SECRET: ${{ secrets.SAFELANE_WEBHOOK_SECRET }}
        with:
          script: |
            const crypto = require('crypto');
            const body = JSON.stringify(context.payload);
            const signature = 'sha256=' + crypto
              .createHmac('sha256', process.env.SAFELANE_WEBHOOK_SECRET)
              .update(body)
              .digest('hex');
            const response = await fetch(
              `${process.env.SAFELANE_ORCHESTRATOR_URL}/webhook/pr`,
              {
                method: 'POST',
                headers: {
                  'content-type': 'application/json',
                  'x-github-event': 'pull_request',
                  'x-hub-signature-256': signature,
                },
                body,
              },
            );
            if (!response.ok) {
              core.setFailed(`SafeLane returned HTTP ${response.status}: ${await response.text()}`);
            }
"""

async def validate_token(token: str) -> dict:
    async with httpx.AsyncClient() as client:
        response = await client.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github.v3+json"
            }
        )
        if response.status_code != 200:
            raise ValueError("Invalid GitHub token")
        return response.json()

async def commit_workflow_file(owner: str, repo: str, token: str, orchestrator_url: str):
    workflow_content = WORKFLOW_TEMPLATE.replace("{orchestrator_url}", orchestrator_url)
    
    async with httpx.AsyncClient() as client:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github.v3+json"
        }
        
        # Check if file exists to get sha
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/.github/workflows/safelane-gate.yml"
        
        get_resp = await client.get(url, headers=headers)
        
        data = {
            "message": "Add SafeLane PR Gate workflow",
            "content": base64.b64encode(workflow_content.encode()).decode()
        }
        
        if get_resp.status_code == 200:
            data["sha"] = get_resp.json()["sha"]
            
        put_resp = await client.put(url, headers=headers, json=data)
        if put_resp.status_code not in (200, 201):
            raise Exception(f"Failed to commit workflow: {put_resp.text}")
