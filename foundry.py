#!/usr/bin/env python3
"""
🏭 FOUNDRY — Autonomous Micro-SaaS Factory
Main orchestrator that coordinates Scout, Analyst, and Builder agents.

Usage:
    python foundry.py --mode full          # Run full pipeline
    python foundry.py --mode scout         # Scout only (discover pain)
    python foundry.py --mode analyst       # Analyst only (validate + spec)
    python foundry.py --mode build         # Build top opportunity
    python foundry.py --mode build --opp 0 # Build specific opportunity by index
    python foundry.py --mode cron          # Scout + Analyst + Telegram digest
    python foundry.py --mode status        # Show current pipeline status
    python foundry.py --mode list          # List all opportunities
"""

import os
import sys
import json
import argparse
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("foundry.log")
    ]
)
logger = logging.getLogger("foundry")

# Load config
env_path = Path(__file__).parent / "config" / ".env"
if env_path.exists():
    load_dotenv(env_path)
else:
    load_dotenv()  # Try default .env

# Import agents
from agents.scout import ScoutAgent
from agents.analyst import AnalystAgent
from agents.builder import BuilderAgent
from utils.telegram import TelegramNotifier


def load_config() -> dict:
    """Load configuration from environment variables."""
    return {
        "ANTHROPIC_API_KEY": os.getenv("ANTHROPIC_API_KEY", ""),
        "CLAUDE_MODEL": os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5-20250929"),
        "REDDIT_CLIENT_ID": os.getenv("REDDIT_CLIENT_ID", ""),
        "REDDIT_CLIENT_SECRET": os.getenv("REDDIT_CLIENT_SECRET", ""),
        "REDDIT_USER_AGENT": os.getenv("REDDIT_USER_AGENT", "foundry-scout/1.0"),
        "TWITTER_BEARER_TOKEN": os.getenv("TWITTER_BEARER_TOKEN", ""),
        "TELEGRAM_BOT_TOKEN": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "TELEGRAM_CHAT_ID": os.getenv("TELEGRAM_CHAT_ID", ""),
        "VERCEL_TOKEN": os.getenv("VERCEL_TOKEN", ""),
        "VERCEL_TEAM_ID": os.getenv("VERCEL_TEAM_ID", ""),
        "STRIPE_SECRET_KEY": os.getenv("STRIPE_SECRET_KEY", ""),
        "GITHUB_TOKEN": os.getenv("GITHUB_TOKEN", ""),
        "GITHUB_ORG": os.getenv("GITHUB_ORG", ""),
        "SCOUT_MAX_SIGNALS_PER_RUN": os.getenv("SCOUT_MAX_SIGNALS_PER_RUN", "100"),
        "ANALYST_TOP_N_OPPORTUNITIES": os.getenv("ANALYST_TOP_N_OPPORTUNITIES", "10"),
        "BUILDER_AUTO_DEPLOY": os.getenv("BUILDER_AUTO_DEPLOY", "false"),
        "MAX_API_COST_PER_DAY": os.getenv("MAX_API_COST_PER_DAY", "5.00"),
    }


async def run_scout(config: dict) -> dict:
    """Run Scout agent only."""
    scout = ScoutAgent(config)
    return await scout.run()


async def run_analyst(config: dict, clusters: list = None) -> dict:
    """Run Analyst agent only."""
    analyst = AnalystAgent(config)
    return await analyst.run(clusters)


async def run_builder(config: dict, opportunity: dict = None) -> dict:
    """Run Builder agent only."""
    builder = BuilderAgent(config)
    return await builder.run(opportunity)


async def run_full_pipeline(config: dict):
    """Run the complete pipeline: Scout → Analyst → Builder."""
    logger.info("=" * 60)
    logger.info("🏭 FOUNDRY — Full Pipeline Starting")
    logger.info("=" * 60)
    
    start_time = datetime.utcnow()
    api_cost = 0.0
    
    # Phase 1: Scout
    logger.info("\n📡 PHASE 1: SCOUT")
    logger.info("-" * 40)
    scout_result = await run_scout(config)
    signals_count = scout_result.get("signals_count", 0)
    clusters = scout_result.get("clusters", [])
    logger.info(f"Scout found {signals_count} signals, {len(clusters)} clusters\n")
    
    # Phase 2: Analyst
    logger.info("\n🔬 PHASE 2: ANALYST")
    logger.info("-" * 40)
    analyst_result = await run_analyst(config, clusters)
    opportunities = analyst_result.get("opportunities", [])
    build_count = analyst_result.get("build_count", 0)
    logger.info(f"Analyst produced {len(opportunities)} opportunities, {build_count} BUILD candidates\n")
    
    # Phase 3: Builder (only if auto-deploy or explicit)
    product = None
    if build_count > 0:
        logger.info("\n🔨 PHASE 3: BUILDER")
        logger.info("-" * 40)
        
        top_opp = next((o for o in opportunities if o.get("verdict") == "BUILD"), None)
        if top_opp:
            product = await run_builder(config, top_opp)
            logger.info(f"Builder status: {product.get('status', 'unknown')}\n")
    
    # Send Telegram digest
    if config.get("TELEGRAM_BOT_TOKEN"):
        logger.info("\n📱 Sending Telegram digest...")
        notifier = TelegramNotifier(config["TELEGRAM_BOT_TOKEN"], config["TELEGRAM_CHAT_ID"])
        await notifier.send_daily_digest(opportunities, signals_count, api_cost)
        
        if product and product.get("status") == "deployed":
            await notifier.send_build_notification(product)
    
    elapsed = (datetime.utcnow() - start_time).total_seconds()
    
    logger.info("\n" + "=" * 60)
    logger.info(f"🏭 FOUNDRY Pipeline Complete")
    logger.info(f"   Duration: {elapsed:.0f}s")
    logger.info(f"   Signals: {signals_count}")
    logger.info(f"   Clusters: {len(clusters)}")
    logger.info(f"   Opportunities: {len(opportunities)}")
    logger.info(f"   BUILD candidates: {build_count}")
    logger.info(f"   Product built: {product.get('name', 'none') if product else 'none'}")
    logger.info("=" * 60)


async def run_cron(config: dict):
    """Cron mode: Scout + Analyst + Telegram digest (no auto-build)."""
    logger.info("🕐 Foundry Cron Mode")
    
    # Scout
    scout_result = await run_scout(config)
    
    # Analyst
    analyst_result = await run_analyst(config)
    opportunities = analyst_result.get("opportunities", [])
    
    # Telegram digest
    if config.get("TELEGRAM_BOT_TOKEN"):
        notifier = TelegramNotifier(config["TELEGRAM_BOT_TOKEN"], config["TELEGRAM_CHAT_ID"])
        await notifier.send_daily_digest(
            opportunities,
            scout_result.get("signals_count", 0),
            0.0  # TODO: track actual API cost
        )


def show_status(config: dict):
    """Show current pipeline status."""
    data_dir = Path(__file__).parent / "data"
    
    print("\n🏭 FOUNDRY STATUS")
    print("=" * 50)
    
    # Signals
    signals_path = data_dir / "pain_signals.json"
    if signals_path.exists():
        with open(signals_path) as f:
            signals = json.load(f)
        sources = {}
        for s in signals:
            src = s.get("source", "unknown")
            sources[src] = sources.get(src, 0) + 1
        print(f"\n📡 Pain Signals: {len(signals)} total")
        for src, count in sorted(sources.items(), key=lambda x: -x[1]):
            print(f"   {src}: {count}")
    else:
        print("\n📡 Pain Signals: none (run scout first)")
    
    # Clusters
    clusters_path = data_dir / "pain_clusters.json"
    if clusters_path.exists():
        with open(clusters_path) as f:
            clusters = json.load(f)
        new = sum(1 for c in clusters if c.get("status") == "new")
        processed = sum(1 for c in clusters if c.get("status") == "processed")
        print(f"\n🧩 Pain Clusters: {len(clusters)} total ({new} new, {processed} processed)")
    else:
        print("\n🧩 Pain Clusters: none")
    
    # Opportunities
    opps_path = data_dir / "opportunities.json"
    if opps_path.exists():
        with open(opps_path) as f:
            opps = json.load(f)
        builds = [o for o in opps if o.get("verdict") == "BUILD"]
        passes = [o for o in opps if o.get("verdict") == "PASS"]
        print(f"\n🎯 Opportunities: {len(opps)} total")
        print(f"   🟢 BUILD: {len(builds)}")
        print(f"   🔴 PASS: {len(passes)}")
        
        if builds:
            print(f"\n   Top BUILD candidates:")
            for i, b in enumerate(builds[:5], 1):
                score = b.get("opportunity_score", 0)
                name = b.get("pain_title", "Unknown")
                pricing = b.get("build_spec", {}).get("pricing", "?")
                print(f"   {i}. [{score}/100] {name} — {pricing}")
    else:
        print("\n🎯 Opportunities: none (run analyst first)")
    
    # Launched products
    products_path = data_dir / "launched_products.json"
    if products_path.exists():
        with open(products_path) as f:
            products = json.load(f)
        total_mrr = sum(p.get("revenue", {}).get("mrr", 0) for p in products)
        print(f"\n🚀 Launched Products: {len(products)}")
        print(f"   Total MRR: ${total_mrr:.2f}")
        for p in products[:5]:
            status = p.get("status", "unknown")
            name = p.get("name", "Unknown")
            mrr = p.get("revenue", {}).get("mrr", 0)
            print(f"   • {name} [{status}] — ${mrr:.2f}/mo")
    else:
        print("\n🚀 Launched Products: none")
    
    print("\n" + "=" * 50)


def list_opportunities():
    """List all opportunities with details."""
    data_dir = Path(__file__).parent / "data"
    opps_path = data_dir / "opportunities.json"
    
    if not opps_path.exists():
        print("No opportunities yet. Run: python foundry.py --mode analyst")
        return
    
    with open(opps_path) as f:
        opps = json.load(f)
    
    print(f"\n🎯 ALL OPPORTUNITIES ({len(opps)} total)")
    print("=" * 70)
    
    for i, opp in enumerate(opps):
        verdict = opp.get("verdict", "?")
        score = opp.get("opportunity_score", 0)
        name = opp.get("pain_title", "Unknown")
        angle = opp.get("our_angle", "")[:80]
        pricing = opp.get("build_spec", {}).get("pricing", "?")
        build_time = opp.get("build_spec", {}).get("estimated_build_time", "?")
        signals = opp.get("source_cluster", {}).get("signal_count", 0)
        
        emoji = {"BUILD": "🟢", "PASS": "🔴", "NEEDS_MORE_DATA": "🟡"}.get(verdict, "⚪")
        
        print(f"\n{emoji} [{i}] {name}")
        print(f"   Score: {score}/100 | Verdict: {verdict}")
        print(f"   Signals: {signals} | Build: {build_time}h | Price: {pricing}")
        print(f"   Angle: {angle}")
        
        kill_reasons = opp.get("kill_reasons", "")
        if kill_reasons:
            if isinstance(kill_reasons, list):
                kill_reasons = "; ".join(kill_reasons)
            print(f"   ⚠️  Risk: {kill_reasons[:100]}")
    
    print(f"\n{'=' * 70}")
    print(f"To build an opportunity: python foundry.py --mode build --opp <index>")


async def main():
    parser = argparse.ArgumentParser(description="🏭 Foundry — Autonomous Micro-SaaS Factory")
    parser.add_argument(
        "--mode", 
        choices=["full", "scout", "analyst", "build", "cron", "status", "list"],
        default="status",
        help="Pipeline mode to run"
    )
    parser.add_argument(
        "--opp",
        type=int,
        default=None,
        help="Opportunity index to build (for --mode build)"
    )
    
    args = parser.parse_args()
    config = load_config()
    
    # Validate critical config
    if args.mode in ("full", "scout", "analyst", "build", "cron"):
        if not config.get("ANTHROPIC_API_KEY"):
            logger.error("ANTHROPIC_API_KEY is required. Set it in config/.env")
            sys.exit(1)
    
    if args.mode == "full":
        await run_full_pipeline(config)
    
    elif args.mode == "scout":
        result = await run_scout(config)
        print(f"\n✅ Scout complete: {result['signals_count']} signals, {result['clusters_count']} clusters")
    
    elif args.mode == "analyst":
        result = await run_analyst(config)
        print(f"\n✅ Analyst complete: {result['opportunities_count']} opportunities, {result['build_count']} BUILD candidates")
    
    elif args.mode == "build":
        opportunity = None
        if args.opp is not None:
            # Load specific opportunity
            opps_path = Path(__file__).parent / "data" / "opportunities.json"
            if opps_path.exists():
                with open(opps_path) as f:
                    opps = json.load(f)
                if 0 <= args.opp < len(opps):
                    opportunity = opps[args.opp]
                else:
                    logger.error(f"Invalid opportunity index: {args.opp}")
                    sys.exit(1)
        
        result = await run_builder(config, opportunity)
        if result.get("status") in ("built", "deployed"):
            print(f"\n✅ Built: {result['name']}")
            print(f"   Local: {result.get('local_path', 'N/A')}")
            if result.get("deploy_result", {}).get("deploy_url"):
                print(f"   Live: {result['deploy_result']['deploy_url']}")
        else:
            print(f"\n⚠️ Build status: {result.get('status', 'unknown')}")
    
    elif args.mode == "cron":
        await run_cron(config)
    
    elif args.mode == "status":
        show_status(config)
    
    elif args.mode == "list":
        list_opportunities()


if __name__ == "__main__":
    asyncio.run(main())
