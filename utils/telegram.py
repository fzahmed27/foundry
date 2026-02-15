"""
Foundry Telegram Notifier — Sends daily digests and alerts.
"""

import logging
import aiohttp
from datetime import datetime

logger = logging.getLogger("foundry.telegram")


class TelegramNotifier:
    """Sends formatted messages to Telegram."""
    
    BASE_URL = "https://api.telegram.org/bot{token}"
    
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = self.BASE_URL.format(token=bot_token)
    
    async def send_message(self, text: str, parse_mode: str = "HTML"):
        """Send a message to the configured chat."""
        async with aiohttp.ClientSession() as session:
            url = f"{self.api_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": text[:4096],  # Telegram limit
                "parse_mode": parse_mode,
                "disable_web_page_preview": True
            }
            async with session.post(url, json=payload) as resp:
                if resp.status != 200:
                    error = await resp.text()
                    logger.error(f"Telegram send failed: {error}")
                    return False
                return True
    
    async def send_daily_digest(self, opportunities: list, signals_count: int, api_cost: float):
        """Send the daily Foundry digest."""
        now = datetime.utcnow().strftime("%Y-%m-%d")
        
        header = (
            f"🏭 <b>FOUNDRY DAILY DIGEST</b>\n"
            f"📅 {now}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📡 <b>Signals Scraped:</b> {signals_count}\n"
            f"💰 <b>API Cost Today:</b> ${api_cost:.2f}\n\n"
        )
        
        if not opportunities:
            msg = header + "No high-confidence opportunities found today. Scout is still learning.\n"
            await self.send_message(msg)
            return
        
        # Top opportunities
        opp_text = "🎯 <b>TOP OPPORTUNITIES</b>\n\n"
        
        for i, opp in enumerate(opportunities[:5], 1):
            score = opp.get("opportunity_score", 0)
            verdict = opp.get("verdict", "UNKNOWN")
            name = opp.get("pain_title", opp.get("name", "Unnamed"))
            angle = opp.get("our_angle", "")[:100]
            pricing = opp.get("build_spec", {}).get("pricing", "TBD")
            build_hours = opp.get("build_spec", {}).get("estimated_build_time", "?")
            
            verdict_emoji = {"BUILD": "🟢", "PASS": "🔴", "NEEDS_MORE_DATA": "🟡"}.get(verdict, "⚪")
            
            opp_text += (
                f"<b>{i}. {name}</b> {verdict_emoji} {verdict}\n"
                f"   Score: {score}/100 | Build: {build_hours}h | Price: {pricing}\n"
                f"   💡 {angle}\n\n"
            )
        
        # Build candidates
        build_candidates = [o for o in opportunities if o.get("verdict") == "BUILD"]
        if build_candidates:
            opp_text += (
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🚀 <b>{len(build_candidates)} BUILD candidate(s) ready</b>\n"
                f"Reply /build to auto-deploy the top one\n"
            )
        
        msg = header + opp_text
        
        # Split if too long
        if len(msg) > 4096:
            await self.send_message(header)
            await self.send_message(opp_text)
        else:
            await self.send_message(msg)
    
    async def send_build_notification(self, product: dict):
        """Notify when a product has been built and deployed."""
        name = product.get("name", "Unknown")
        url = product.get("url", "")
        pricing = product.get("pricing", "")
        
        msg = (
            f"🚀 <b>NEW PRODUCT DEPLOYED</b>\n\n"
            f"📦 <b>{name}</b>\n"
            f"🌐 {url}\n"
            f"💰 {pricing}\n\n"
            f"Launch copy is ready. Reply /launch to post to communities."
        )
        await self.send_message(msg)
    
    async def send_revenue_alert(self, product_name: str, event: str, amount: float):
        """Notify on revenue events."""
        msg = (
            f"💸 <b>REVENUE EVENT</b>\n\n"
            f"📦 {product_name}\n"
            f"📊 {event}\n"
            f"💰 ${amount:.2f}\n"
        )
        await self.send_message(msg)
    
    async def send_error(self, agent: str, error: str):
        """Notify on agent errors."""
        msg = (
            f"⚠️ <b>FOUNDRY ERROR</b>\n\n"
            f"🤖 Agent: {agent}\n"
            f"❌ {error[:500]}\n"
        )
        await self.send_message(msg)
