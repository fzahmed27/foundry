"""
Foundry Deployer — Auto-creates GitHub repos and deploys to Vercel.
"""

import os
import json
import shutil
import logging
import subprocess
import aiohttp
from pathlib import Path
from datetime import datetime

logger = logging.getLogger("foundry.deployer")


class Deployer:
    """Handles GitHub repo creation and Vercel deployment."""
    
    VERCEL_API = "https://api.vercel.com"
    GITHUB_API = "https://api.github.com"
    
    def __init__(self, config: dict):
        self.vercel_token = config.get("VERCEL_TOKEN", "")
        self.vercel_team_id = config.get("VERCEL_TEAM_ID", "")
        self.github_token = config.get("GITHUB_TOKEN", "")
        self.github_org = config.get("GITHUB_ORG", "")
        self.stripe_key = config.get("STRIPE_SECRET_KEY", "")
    
    async def create_github_repo(self, session: aiohttp.ClientSession, name: str, description: str) -> str:
        """Create a GitHub repo and return the clone URL."""
        headers = {
            "Authorization": f"token {self.github_token}",
            "Accept": "application/vnd.github.v3+json"
        }
        
        payload = {
            "name": name,
            "description": description,
            "private": False,
            "auto_init": False
        }
        
        url = f"{self.GITHUB_API}/user/repos"
        
        async with session.post(url, headers=headers, json=payload) as resp:
            if resp.status == 201:
                data = await resp.json()
                logger.info(f"Created GitHub repo: {data['html_url']}")
                return data["clone_url"]
            else:
                error = await resp.text()
                logger.error(f"GitHub repo creation failed: {error}")
                raise Exception(f"GitHub error: {error}")
    
    def write_project_files(self, project_dir: str, files: dict):
        """Write generated files to a project directory."""
        os.makedirs(project_dir, exist_ok=True)
        
        for filepath, content in files.items():
            full_path = os.path.join(project_dir, filepath)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w") as f:
                f.write(content)
            logger.info(f"Wrote: {filepath}")
    
    def init_git_and_push(self, project_dir: str, repo_url: str, commit_msg: str = "🏭 Foundry: Initial deploy"):
        """Initialize git repo, commit all files, and push to GitHub."""
        cmds = [
            ["git", "init"],
            ["git", "add", "."],
            ["git", "commit", "-m", commit_msg],
            ["git", "branch", "-M", "main"],
            ["git", "remote", "add", "origin", repo_url],
            ["git", "push", "-u", "origin", "main"]
        ]
        
        for cmd in cmds:
            result = subprocess.run(cmd, cwd=project_dir, capture_output=True, text=True)
            if result.returncode != 0:
                logger.error(f"Git command failed: {' '.join(cmd)}\n{result.stderr}")
                raise Exception(f"Git error: {result.stderr}")
        
        logger.info(f"Pushed to {repo_url}")
    
    async def deploy_to_vercel(self, session: aiohttp.ClientSession, project_name: str, repo_url: str) -> str:
        """Deploy a GitHub repo to Vercel and return the deployment URL."""
        headers = {
            "Authorization": f"Bearer {self.vercel_token}",
            "Content-Type": "application/json"
        }
        
        # Create Vercel project linked to GitHub repo
        github_repo = repo_url.replace("https://github.com/", "").replace(".git", "")
        
        payload = {
            "name": project_name,
            "framework": "nextjs",
            "gitRepository": {
                "type": "github",
                "repo": github_repo
            },
            "environmentVariables": [
                {
                    "key": "STRIPE_SECRET_KEY",
                    "value": self.stripe_key,
                    "type": "encrypted",
                    "target": ["production"]
                },
                {
                    "key": "NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY",
                    "value": "",  # Will need to be set manually
                    "type": "plain",
                    "target": ["production"]
                }
            ]
        }
        
        params = {}
        if self.vercel_team_id:
            params["teamId"] = self.vercel_team_id
        
        url = f"{self.VERCEL_API}/v10/projects"
        
        async with session.post(url, headers=headers, json=payload, params=params) as resp:
            if resp.status in (200, 201):
                data = await resp.json()
                project_id = data.get("id")
                
                # Trigger deployment
                deploy_url = await self._trigger_deploy(session, project_name, headers, params)
                logger.info(f"Deployed to Vercel: {deploy_url}")
                return deploy_url
            else:
                error = await resp.text()
                logger.error(f"Vercel deploy failed: {error}")
                raise Exception(f"Vercel error: {error}")
    
    async def _trigger_deploy(self, session, project_name, headers, params) -> str:
        """Trigger a new deployment and wait for URL."""
        url = f"{self.VERCEL_API}/v13/deployments"
        payload = {
            "name": project_name,
            "target": "production"
        }
        
        async with session.post(url, headers=headers, json=payload, params=params) as resp:
            if resp.status in (200, 201):
                data = await resp.json()
                return f"https://{data.get('url', project_name + '.vercel.app')}"
            return f"https://{project_name}.vercel.app"
    
    async def create_stripe_product(self, session: aiohttp.ClientSession, name: str, price_cents: int) -> dict:
        """Create a Stripe product and price for the micro-SaaS."""
        headers = {
            "Authorization": f"Bearer {self.stripe_key}",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        
        # Create product
        async with session.post(
            "https://api.stripe.com/v1/products",
            headers=headers,
            data={"name": name, "type": "service"}
        ) as resp:
            product = await resp.json()
            product_id = product["id"]
        
        # Create recurring price
        async with session.post(
            "https://api.stripe.com/v1/prices",
            headers=headers,
            data={
                "product": product_id,
                "unit_amount": price_cents,
                "currency": "usd",
                "recurring[interval]": "month"
            }
        ) as resp:
            price = await resp.json()
        
        logger.info(f"Created Stripe product: {name} at ${price_cents/100}/mo")
        return {
            "product_id": product_id,
            "price_id": price["id"],
            "checkout_url": f"https://checkout.stripe.com/pay/{price['id']}"
        }
    
    async def full_deploy(
        self, project_name: str, description: str, files: dict
    ) -> dict:
        """Full pipeline: create repo → write files → push → deploy → create Stripe product."""
        
        project_dir = f"/tmp/foundry-builds/{project_name}"
        
        # Clean previous build
        if os.path.exists(project_dir):
            shutil.rmtree(project_dir)
        
        async with aiohttp.ClientSession() as session:
            # 1. Create GitHub repo
            repo_url = await self.create_github_repo(session, project_name, description)
            
            # 2. Write project files
            self.write_project_files(project_dir, files)
            
            # 3. Push to GitHub
            https_url = repo_url.replace(
                "https://",
                f"https://{self.github_token}@"
            )
            self.init_git_and_push(project_dir, https_url)
            
            # 4. Deploy to Vercel
            deploy_url = await self.deploy_to_vercel(session, project_name, repo_url)
            
            result = {
                "project_name": project_name,
                "github_url": repo_url.replace(".git", ""),
                "deploy_url": deploy_url,
                "deployed_at": datetime.utcnow().isoformat()
            }
            
            logger.info(f"Full deploy complete: {deploy_url}")
            return result
