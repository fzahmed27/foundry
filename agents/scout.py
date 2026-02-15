"""
SCOUT AGENT — Pain Discovery
Scrapes multiple sources for pain signals and clusters them using Claude.
"""

import os
import json
import logging
import asyncio
from datetime import datetime
from pathlib import Path

import anthropic

from utils.scraper import FoundryScraper

logger = logging.getLogger("foundry.scout")


class ScoutAgent:
    """Discovers and clusters pain signals from the internet."""
    
    def __init__(self, config: dict):
        self.config = config
        self.scraper = FoundryScraper(config)
        self.client = anthropic.Anthropic(api_key=config["ANTHROPIC_API_KEY"])
        self.model = config.get("CLAUDE_MODEL", "claude-sonnet-4-5-20250929")
        
        # Load prompts
        prompts_path = Path(__file__).parent.parent / "config" / "prompts.json"
        with open(prompts_path) as f:
            self.prompts = json.load(f)
        
        self.data_dir = Path(__file__).parent.parent / "data"
        self.data_dir.mkdir(exist_ok=True)
    
    async def run(self) -> dict:
        """Full Scout pipeline: scrape → cluster → save."""
        logger.info("🔭 Scout Agent starting...")
        
        # Step 1: Scrape all sources
        logger.info("Step 1: Scraping pain signals...")
        signals = await self.scraper.scrape_all()
        logger.info(f"Scraped {len(signals)} raw signals")
        
        if not signals:
            logger.warning("No signals found. Check API keys and rate limits.")
            return {"signals_count": 0, "clusters": []}
        
        # Save raw signals
        new_signals = self.scraper.save_signals(signals, str(self.data_dir / "pain_signals.json"))
        
        # Step 2: Cluster signals using Claude
        logger.info("Step 2: Clustering signals with Claude...")
        clusters = await self._cluster_signals(signals)
        logger.info(f"Found {len(clusters)} pain clusters")
        
        # Step 3: Save clusters
        self._save_clusters(clusters)
        
        result = {
            "signals_count": len(signals),
            "new_signals_count": len(new_signals),
            "clusters_count": len(clusters),
            "clusters": clusters,
            "run_at": datetime.utcnow().isoformat()
        }
        
        logger.info(f"🔭 Scout complete: {len(signals)} signals → {len(clusters)} clusters")
        return result
    
    async def _cluster_signals(self, signals: list) -> list:
        """Use Claude to cluster and analyze pain signals."""
        
        # Prepare signals for Claude (batch to stay within token limits)
        signal_texts = []
        for s in signals:
            if hasattr(s, 'to_dict'):
                s = s.to_dict()
            text = (
                f"[{s['source']}] {s.get('subreddit', '')}\n"
                f"Title: {s['title']}\n"
                f"Body: {s['body'][:500]}\n"
                f"Score: {s['score']} | Comments: {s['comment_count']}\n"
                f"URL: {s['url']}\n"
                f"---"
            )
            signal_texts.append(text)
        
        # Process in batches of 30 signals
        all_clusters = []
        batch_size = 30
        
        for i in range(0, len(signal_texts), batch_size):
            batch = signal_texts[i:i + batch_size]
            batch_text = "\n\n".join(batch)
            
            prompt_config = self.prompts["scout_cluster"]
            
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    system=prompt_config["system"],
                    messages=[{
                        "role": "user",
                        "content": prompt_config["user"].format(signals=batch_text)
                    }]
                )
                
                # Parse Claude's response
                response_text = response.content[0].text
                
                # Extract JSON from response
                clusters = self._extract_json(response_text)
                if clusters:
                    all_clusters.extend(clusters)
                
                # Track token usage for cost
                input_tokens = response.usage.input_tokens
                output_tokens = response.usage.output_tokens
                cost = (input_tokens * 0.003 + output_tokens * 0.015) / 1000  # Sonnet pricing
                logger.info(f"Batch {i//batch_size + 1}: {len(clusters or [])} clusters, cost: ${cost:.4f}")
                
            except Exception as e:
                logger.error(f"Claude clustering error: {e}")
                continue
        
        # Deduplicate clusters by pain title
        seen_titles = set()
        unique_clusters = []
        for cluster in all_clusters:
            title = cluster.get("pain_title", "").lower().strip()
            if title and title not in seen_titles:
                seen_titles.add(title)
                unique_clusters.append(cluster)
        
        # Sort by signal count and urgency
        unique_clusters.sort(
            key=lambda c: (c.get("signal_count", 0) * c.get("urgency", 1)),
            reverse=True
        )
        
        return unique_clusters
    
    def _extract_json(self, text: str) -> list:
        """Extract JSON array from Claude's response."""
        import re
        
        # Try direct parse
        try:
            return json.loads(text)
        except:
            pass
        
        # Try extracting from code block
        json_match = re.search(r'```(?:json)?\s*(\[.*?\])\s*```', text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except:
                pass
        
        # Try finding array in text
        bracket_match = re.search(r'\[.*\]', text, re.DOTALL)
        if bracket_match:
            try:
                return json.loads(bracket_match.group())
            except:
                pass
        
        logger.warning("Could not parse Claude response as JSON")
        return []
    
    def _save_clusters(self, clusters: list):
        """Save pain clusters to disk."""
        output_path = self.data_dir / "pain_clusters.json"
        
        # Load existing clusters
        existing = []
        if output_path.exists():
            with open(output_path) as f:
                existing = json.load(f)
        
        # Append new clusters with timestamp
        for cluster in clusters:
            cluster["discovered_at"] = datetime.utcnow().isoformat()
            cluster["status"] = "new"
        
        combined = clusters + existing  # Newest first
        
        with open(output_path, "w") as f:
            json.dump(combined[:200], f, indent=2)  # Keep top 200
        
        logger.info(f"Saved {len(clusters)} new clusters to {output_path}")
    
    def get_latest_clusters(self, limit: int = 10) -> list:
        """Read latest clusters from disk."""
        path = self.data_dir / "pain_clusters.json"
        if not path.exists():
            return []
        with open(path) as f:
            clusters = json.load(f)
        return clusters[:limit]
