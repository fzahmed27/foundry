"""
ANALYST AGENT — Opportunity Validation & Spec Generation
Takes pain clusters from Scout, validates them, and generates build specs.
"""

import os
import json
import logging
import asyncio
from datetime import datetime
from pathlib import Path

from openai import OpenAI

logger = logging.getLogger("foundry.analyst")


class AnalystAgent:
    """Validates pain clusters and generates actionable build specs."""
    
    def __init__(self, config: dict):
        self.config = config
        self.client = OpenAI(api_key=config.get("OPENAI_API_KEY", os.environ.get("OPENAI_API_KEY")))
        self.model = config.get("OPENAI_MODEL", "gpt-4o-mini")
        
        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        with open(prompts_path) as f:
            self.prompts = json.load(f)
        
        self.data_dir = Path(__file__).parent.parent / "data"
        self.data_dir.mkdir(exist_ok=True)
    
    async def run(self, clusters: list = None) -> dict:
        """Full Analyst pipeline: load clusters → validate → spec → rank."""
        logger.info("🔬 Analyst Agent starting...")
        
        # Load clusters from Scout if not provided
        if clusters is None:
            clusters = self._load_clusters()
        
        if not clusters:
            logger.warning("No pain clusters to analyze")
            return {"opportunities": []}
        
        # Only analyze new/unprocessed clusters
        new_clusters = [c for c in clusters if c.get("status") == "new"]
        if not new_clusters:
            logger.info("No new clusters to analyze. Using existing opportunities.")
            return {"opportunities": self._load_opportunities()}
        
        logger.info(f"Analyzing {len(new_clusters)} new clusters...")
        
        # Step 1: Validate and generate specs
        opportunities = []
        for i, cluster in enumerate(new_clusters):
            logger.info(f"Validating [{i+1}/{len(new_clusters)}]: {cluster.get('pain_title', 'Unknown')}")
            opp = await self._validate_cluster(cluster)
            if opp:
                opportunities.append(opp)
            await asyncio.sleep(1)  # Rate limiting
        
        # Step 2: Competition deep-dive for BUILD candidates
        build_candidates = [o for o in opportunities if o.get("verdict") == "BUILD"]
        logger.info(f"Found {len(build_candidates)} BUILD candidates, running competition analysis...")
        
        for opp in build_candidates:
            competition = await self._analyze_competition(opp)
            opp["competition_analysis"] = competition
        
        # Step 3: Rank by composite score
        opportunities.sort(key=lambda o: o.get("opportunity_score", 0), reverse=True)
        
        # Step 4: Save
        self._save_opportunities(opportunities)
        self._mark_clusters_processed(new_clusters)
        
        top_n = int(self.config.get("ANALYST_TOP_N_OPPORTUNITIES", 10))
        result = {
            "total_analyzed": len(new_clusters),
            "opportunities_count": len(opportunities),
            "build_count": len(build_candidates),
            "opportunities": opportunities[:top_n],
            "run_at": datetime.utcnow().isoformat()
        }
        
        logger.info(
            f"🔬 Analyst complete: {len(new_clusters)} clusters → "
            f"{len(opportunities)} opportunities ({len(build_candidates)} BUILD)"
        )
        return result
    
    async def _validate_cluster(self, cluster: dict) -> dict:
        """Use Claude to validate a pain cluster as a micro-SaaS opportunity."""
        prompt_config = self.prompts["analyst_validate"]
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=4096,
                messages=[
                    {"role": "system", "content": prompt_config["system"]},
                    {
                        "role": "user",
                        "content": prompt_config["user"].format(
                            cluster=json.dumps(cluster, indent=2)
                        ),
                    },
                ],
            )

            response_text = response.choices[0].message.content
            opp = self._extract_json_object(response_text)
            
            if opp:
                # Enrich with source cluster data
                opp["source_cluster"] = {
                    "pain_title": cluster.get("pain_title"),
                    "signal_count": cluster.get("signal_count"),
                    "source_urls": cluster.get("source_urls", [])[:5]
                }
                opp["analyzed_at"] = datetime.utcnow().isoformat()
                
                # Calculate composite score if not provided
                if "opportunity_score" not in opp:
                    opp["opportunity_score"] = self._calculate_score(opp)
                
                return opp
            
        except Exception as e:
            logger.error(f"Validation error for '{cluster.get('pain_title')}': {e}")
        
        return None
    
    async def _analyze_competition(self, opportunity: dict) -> dict:
        """Deep-dive on existing competition for BUILD candidates."""
        existing = opportunity.get("existing_solutions", [])
        name = opportunity.get("pain_title", opportunity.get("name", ""))
        angle = opportunity.get("our_angle", "")
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=2048,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a competitive intelligence analyst for micro-SaaS products. Be specific and data-driven.",
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Analyze the competitive landscape for this micro-SaaS opportunity:\n\n"
                            f"Pain: {name}\n"
                            f"Our Angle: {angle}\n"
                            f"Known Competitors: {json.dumps(existing)}\n\n"
                            f"For each competitor, estimate:\n"
                            f"1. Monthly revenue (if visible — check their Stripe/pricing page)\n"
                            f"2. Number of customers (from reviews, social proof)\n"
                            f"3. Biggest weakness we can exploit\n"
                            f"4. Their pricing model and price point\n\n"
                            f"Also identify:\n"
                            f"5. Any open-source alternatives\n"
                            f"6. Whether big players (Google, Microsoft, etc.) offer this free\n"
                            f"7. Recommended pricing to undercut OR differentiate\n\n"
                            f"Return as JSON."
                        ),
                    },
                ],
            )

            result = self._extract_json_object(response.choices[0].message.content)
            return result or {}
            
        except Exception as e:
            logger.error(f"Competition analysis error: {e}")
            return {}
    
    def _calculate_score(self, opp: dict) -> int:
        """Calculate composite opportunity score (0-100)."""
        score = 50  # Base
        
        # Signal count bonus (more people complaining = bigger market)
        signal_count = opp.get("source_cluster", {}).get("signal_count", 0)
        score += min(signal_count * 3, 15)
        
        # Build effort penalty (lower is better)
        build_hours = opp.get("build_spec", {}).get("estimated_build_time", 20)
        if isinstance(build_hours, str):
            try:
                build_hours = int(build_hours.replace("h", "").strip())
            except:
                build_hours = 20
        if build_hours <= 4:
            score += 15
        elif build_hours <= 8:
            score += 10
        elif build_hours <= 16:
            score += 5
        else:
            score -= 10
        
        # Pricing confidence
        pricing = opp.get("build_spec", {}).get("pricing", "")
        if "$" in str(pricing):
            try:
                price = int(''.join(c for c in str(pricing) if c.isdigit())[:3])
                if 9 <= price <= 99:
                    score += 10  # Sweet spot for micro-SaaS
                elif price > 0:
                    score += 5
            except:
                pass
        
        # Verdict boost
        verdict = opp.get("verdict", "")
        if verdict == "BUILD":
            score += 10
        elif verdict == "PASS":
            score -= 20
        
        return min(max(score, 0), 100)
    
    def _extract_json_object(self, text: str) -> dict:
        """Extract JSON object from Claude's response."""
        import re
        
        # Try direct parse
        try:
            result = json.loads(text)
            if isinstance(result, dict):
                return result
            if isinstance(result, list) and result:
                return result[0]
        except:
            pass
        
        # Try code block
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except:
                pass
        
        # Try finding object in text
        brace_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', text, re.DOTALL)
        if brace_match:
            try:
                return json.loads(brace_match.group())
            except:
                pass
        
        logger.warning("Could not parse Claude response as JSON object")
        return None
    
    def _load_clusters(self) -> list:
        path = self.data_dir / "pain_clusters.json"
        if not path.exists():
            return []
        with open(path) as f:
            return json.load(f)
    
    def _load_opportunities(self) -> list:
        path = self.data_dir / "opportunities.json"
        if not path.exists():
            return []
        with open(path) as f:
            return json.load(f)
    
    def _save_opportunities(self, opportunities: list):
        path = self.data_dir / "opportunities.json"
        
        # Load existing
        existing = []
        if path.exists():
            with open(path) as f:
                existing = json.load(f)
        
        # Merge: update existing by pain_title, append new
        existing_titles = {o.get("pain_title", "").lower() for o in existing}
        new_opps = [o for o in opportunities if o.get("pain_title", "").lower() not in existing_titles]
        
        combined = opportunities + [o for o in existing if o.get("pain_title", "").lower() not in 
                                    {op.get("pain_title", "").lower() for op in opportunities}]
        
        with open(path, "w") as f:
            json.dump(combined[:100], f, indent=2)
        
        logger.info(f"Saved {len(new_opps)} new opportunities (total: {len(combined)})")
    
    def _mark_clusters_processed(self, clusters: list):
        """Mark clusters as processed so they aren't re-analyzed."""
        path = self.data_dir / "pain_clusters.json"
        if not path.exists():
            return
        
        with open(path) as f:
            all_clusters = json.load(f)
        
        processed_titles = {c.get("pain_title", "").lower() for c in clusters}
        for cluster in all_clusters:
            if cluster.get("pain_title", "").lower() in processed_titles:
                cluster["status"] = "processed"
        
        with open(path, "w") as f:
            json.dump(all_clusters, f, indent=2)
    
    def get_top_opportunities(self, verdict: str = "BUILD", limit: int = 5) -> list:
        """Get top BUILD opportunities."""
        opps = self._load_opportunities()
        if verdict:
            opps = [o for o in opps if o.get("verdict") == verdict]
        return opps[:limit]
