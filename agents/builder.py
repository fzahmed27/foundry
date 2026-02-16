"""
BUILDER AGENT — Code Generation, Deployment & Launch
Takes validated specs from Analyst, generates code, deploys, and creates launch copy.
"""

import os
import json
import logging
import asyncio
import re
from datetime import datetime
from pathlib import Path

from openai import OpenAI

from utils.deployer import Deployer

logger = logging.getLogger("foundry.builder")


class BuilderAgent:
    """Builds, deploys, and launches micro-SaaS products autonomously."""
    
    def __init__(self, config: dict):
        self.config = config
        self.client = OpenAI(api_key=config.get("OPENAI_API_KEY", os.environ.get("OPENAI_API_KEY")))
        self.model = config.get("OPENAI_MODEL", "gpt-4o-mini")
        self.deployer = Deployer(config)
        self.auto_deploy = config.get("BUILDER_AUTO_DEPLOY", "false").lower() == "true"
        
        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        with open(prompts_path) as f:
            self.prompts = json.load(f)
        
        self.data_dir = Path(__file__).parent.parent / "data"
        self.data_dir.mkdir(exist_ok=True)
        self.builds_dir = Path(__file__).parent.parent / "builds"
        self.builds_dir.mkdir(exist_ok=True)
    
    async def run(self, opportunity: dict = None) -> dict:
        """Full Builder pipeline: spec → generate → deploy → launch copy."""
        logger.info("🔨 Builder Agent starting...")
        
        # Load top opportunity if not provided
        if opportunity is None:
            opportunity = self._get_top_opportunity()
        
        if not opportunity:
            logger.warning("No BUILD opportunities available")
            return {"status": "no_opportunities"}
        
        pain_title = opportunity.get("pain_title", opportunity.get("name", "Unknown"))
        logger.info(f"Building: {pain_title}")
        
        # Step 1: Generate project name
        project_name = self._slugify(pain_title)
        logger.info(f"Project name: {project_name}")
        
        # Step 2: Generate code
        logger.info("Step 1: Generating code...")
        files = await self._generate_code(opportunity)
        
        if not files:
            logger.error("Code generation failed")
            return {"status": "generation_failed", "opportunity": pain_title}
        
        logger.info(f"Generated {len(files)} files")
        
        # Step 3: Save locally
        local_dir = self.builds_dir / project_name
        self._save_build(local_dir, files)
        
        # Step 4: Generate launch copy
        logger.info("Step 2: Generating launch copy...")
        launch_copy = await self._generate_launch_copy(opportunity, project_name)
        
        # Step 5: Deploy (if auto-deploy enabled)
        deploy_result = None
        if self.auto_deploy:
            logger.info("Step 3: Deploying...")
            try:
                deploy_result = await self.deployer.full_deploy(
                    project_name=project_name,
                    description=opportunity.get("pain_description", pain_title),
                    files=files
                )
            except Exception as e:
                logger.error(f"Deployment failed: {e}")
                deploy_result = {"error": str(e)}
        else:
            logger.info("Auto-deploy disabled. Build saved locally.")
            deploy_result = {"status": "local_only", "path": str(local_dir)}
        
        # Step 6: Save product record
        product = {
            "name": pain_title,
            "project_name": project_name,
            "opportunity": opportunity,
            "files_count": len(files),
            "local_path": str(local_dir),
            "deploy_result": deploy_result,
            "launch_copy": launch_copy,
            "built_at": datetime.utcnow().isoformat(),
            "status": "deployed" if self.auto_deploy and not deploy_result.get("error") else "built",
            "revenue": {
                "mrr": 0,
                "subscribers": 0,
                "total_revenue": 0
            }
        }
        
        self._save_product(product)
        
        logger.info(f"🔨 Builder complete: {project_name}")
        return product
    
    async def _generate_code(self, opportunity: dict) -> dict:
        """Use Claude to generate the entire micro-SaaS codebase."""
        prompt_config = self.prompts["builder_generate"]
        
        # Build a rich spec from the opportunity
        spec = self._build_spec(opportunity)
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=8192,
                messages=[
                    {"role": "system", "content": prompt_config["system"]},
                    {
                        "role": "user",
                        "content": prompt_config["user"].format(
                            spec=json.dumps(spec, indent=2)
                        ),
                    },
                ],
            )

            response_text = response.choices[0].message.content
            files = self._extract_files(response_text)
            
            if not files:
                logger.warning("No files extracted from Claude response, trying structured extraction")
                files = self._extract_files_from_codeblocks(response_text)
            
            # Always ensure critical files exist
            files = self._ensure_critical_files(files, spec)
            
            input_tokens = response.usage.prompt_tokens
            output_tokens = response.usage.completion_tokens
            cost = (input_tokens * 0.15 + output_tokens * 0.60) / 1_000_000
            logger.info(f"Code generation cost: ${cost:.4f}")
            
            return files
            
        except Exception as e:
            logger.error(f"Code generation error: {e}")
            return {}
    
    async def _generate_launch_copy(self, opportunity: dict, project_name: str) -> dict:
        """Generate launch copy for multiple platforms."""
        prompt_config = self.prompts["launch_copy"]
        
        product_info = {
            "name": opportunity.get("pain_title", ""),
            "description": opportunity.get("pain_description", ""),
            "angle": opportunity.get("our_angle", ""),
            "pricing": opportunity.get("build_spec", {}).get("pricing", ""),
            "url": f"https://{project_name}.vercel.app",
            "target_audience": opportunity.get("build_spec", {}).get("target_first_10_customers", "")
        }
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=4096,
                messages=[
                    {"role": "system", "content": prompt_config["system"]},
                    {
                        "role": "user",
                        "content": prompt_config["user"].format(
                            product=json.dumps(product_info, indent=2)
                        ),
                    },
                ],
            )

            response_text = response.choices[0].message.content
            copy = self._extract_json_from_text(response_text)
            
            if copy:
                # Save launch copy separately
                copy_path = self.data_dir / "launch_copy" / f"{project_name}.json"
                copy_path.parent.mkdir(exist_ok=True)
                with open(copy_path, "w") as f:
                    json.dump(copy, f, indent=2)
            
            return copy or {}
            
        except Exception as e:
            logger.error(f"Launch copy generation error: {e}")
            return {}
    
    def _build_spec(self, opportunity: dict) -> dict:
        """Build a comprehensive spec from the opportunity data."""
        build_spec = opportunity.get("build_spec", {})
        
        return {
            "product_name": opportunity.get("pain_title", "Unnamed Tool"),
            "problem": opportunity.get("pain_description", opportunity.get("our_angle", "")),
            "solution": opportunity.get("our_angle", ""),
            "core_feature": build_spec.get("core_feature", ""),
            "target_user": build_spec.get("target_first_10_customers", ""),
            "pricing": build_spec.get("pricing", "$19/month"),
            "tech_stack": build_spec.get("tech_stack", "Next.js 14, Tailwind CSS, Stripe"),
            "existing_solutions_and_gaps": opportunity.get("why_they_suck", ""),
            "landing_page_headline": build_spec.get("landing_page_headline", ""),
            "revenue_model": opportunity.get("revenue_model", "subscription")
        }
    
    def _extract_files(self, text: str) -> dict:
        """Extract file dictionary from Claude's JSON response."""
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                # Check if all values are strings (file contents)
                if all(isinstance(v, str) for v in data.values()):
                    return data
        except:
            pass
        
        # Try extracting JSON from code block
        json_match = re.search(r'```(?:json)?\s*(\{.*\})\s*```', text, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(1))
                if isinstance(data, dict):
                    return data
            except:
                pass
        
        return {}
    
    def _extract_files_from_codeblocks(self, text: str) -> dict:
        """Fallback: extract files from markdown code blocks with filenames."""
        files = {}
        
        # Pattern: ```language filename\ncontent\n```
        # or: ### filename\n```language\ncontent\n```
        patterns = [
            r'###?\s*`?([^\n`]+\.\w+)`?\s*\n```\w*\n(.*?)```',
            r'```\w*\s*//\s*([^\n]+\.\w+)\n(.*?)```',
            r'(?:File|filename|path):\s*`?([^\n`]+\.\w+)`?\s*\n```\w*\n(.*?)```',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, text, re.DOTALL)
            for filepath, content in matches:
                filepath = filepath.strip().strip('`').strip('"').strip("'")
                files[filepath] = content.strip()
        
        return files
    
    def _ensure_critical_files(self, files: dict, spec: dict) -> dict:
        """Ensure critical config files exist."""
        product_name = spec.get("product_name", "micro-saas")
        
        if "package.json" not in files:
            files["package.json"] = json.dumps({
                "name": self._slugify(product_name),
                "version": "1.0.0",
                "private": True,
                "scripts": {
                    "dev": "next dev",
                    "build": "next build",
                    "start": "next start"
                },
                "dependencies": {
                    "next": "^14.0.0",
                    "react": "^18.0.0",
                    "react-dom": "^18.0.0",
                    "stripe": "^14.0.0",
                    "@stripe/stripe-js": "^2.0.0"
                },
                "devDependencies": {
                    "tailwindcss": "^3.4.0",
                    "postcss": "^8.0.0",
                    "autoprefixer": "^10.0.0"
                }
            }, indent=2)
        
        if "next.config.js" not in files and "next.config.mjs" not in files:
            files["next.config.js"] = "/** @type {import('next').NextConfig} */\nconst nextConfig = {}\nmodule.exports = nextConfig\n"
        
        if ".gitignore" not in files:
            files[".gitignore"] = "node_modules/\n.next/\n.env.local\n.env\n"
        
        if "README.md" not in files:
            files["README.md"] = (
                f"# {product_name}\n\n"
                f"{spec.get('problem', '')}\n\n"
                f"## Getting Started\n\n"
                f"```bash\nnpm install\nnpm run dev\n```\n\n"
                f"Built by [Foundry](https://github.com/foundry) 🏭\n"
            )
        
        return files
    
    def _save_build(self, local_dir: Path, files: dict):
        """Save generated files to local directory."""
        if local_dir.exists():
            import shutil
            shutil.rmtree(local_dir)
        
        for filepath, content in files.items():
            full_path = local_dir / filepath
            full_path.parent.mkdir(parents=True, exist_ok=True)
            with open(full_path, "w") as f:
                f.write(content)
        
        logger.info(f"Saved {len(files)} files to {local_dir}")
    
    def _save_product(self, product: dict):
        """Save product record."""
        path = self.data_dir / "launched_products.json"
        
        existing = []
        if path.exists():
            with open(path) as f:
                existing = json.load(f)
        
        existing.insert(0, product)
        
        with open(path, "w") as f:
            json.dump(existing, f, indent=2)
    
    def _get_top_opportunity(self) -> dict:
        """Get the top BUILD opportunity."""
        path = self.data_dir / "opportunities.json"
        if not path.exists():
            return None
        
        with open(path) as f:
            opps = json.load(f)
        
        builds = [o for o in opps if o.get("verdict") == "BUILD"]
        # Exclude already-built products
        launched_path = self.data_dir / "launched_products.json"
        if launched_path.exists():
            with open(launched_path) as f:
                launched = json.load(f)
            launched_names = {p.get("name", "").lower() for p in launched}
            builds = [o for o in builds if o.get("pain_title", "").lower() not in launched_names]
        
        return builds[0] if builds else None
    
    def _extract_json_from_text(self, text: str) -> dict:
        """Extract JSON from text."""
        try:
            return json.loads(text)
        except:
            pass
        
        match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except:
                pass
        
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
        
        return {}
    
    @staticmethod
    def _slugify(text: str) -> str:
        """Convert text to URL-safe slug."""
        slug = text.lower().strip()
        slug = re.sub(r'[^\w\s-]', '', slug)
        slug = re.sub(r'[\s_]+', '-', slug)
        slug = re.sub(r'-+', '-', slug)
        return slug[:50].strip('-')
    
    def get_launched_products(self) -> list:
        """Get all launched products."""
        path = self.data_dir / "launched_products.json"
        if not path.exists():
            return []
        with open(path) as f:
            return json.load(f)
