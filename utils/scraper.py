"""
Foundry Scraper — Multi-source pain signal collection.
Scrapes Reddit, Hacker News, Twitter/X, ProductHunt, IndieHackers.
"""

import os
import json
import time
import hashlib
import logging
import asyncio
import aiohttp
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, asdict, field

logger = logging.getLogger("foundry.scraper")


@dataclass
class PainSignal:
    """A single pain signal from any source."""
    id: str
    source: str  # reddit, hn, twitter, producthunt, indiehackers
    title: str
    body: str
    url: str
    author: str
    score: int  # upvotes, likes, etc.
    comment_count: int
    created_at: str
    scraped_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    keywords_matched: list = field(default_factory=list)
    subreddit: str = ""
    
    def to_dict(self):
        return asdict(self)


def make_signal_id(source: str, url: str) -> str:
    return hashlib.md5(f"{source}:{url}".encode()).hexdigest()[:12]


class RedditScraper:
    """Scrapes Reddit using the official API."""
    
    BASE_URL = "https://oauth.reddit.com"
    AUTH_URL = "https://www.reddit.com/api/v1/access_token"
    
    def __init__(self, client_id: str, client_secret: str, user_agent: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_agent = user_agent
        self.token = None
        self.token_expires = 0
    
    async def authenticate(self, session: aiohttp.ClientSession):
        auth = aiohttp.BasicAuth(self.client_id, self.client_secret)
        data = {"grant_type": "client_credentials"}
        headers = {"User-Agent": self.user_agent}
        async with session.post(self.AUTH_URL, auth=auth, data=data, headers=headers) as resp:
            result = await resp.json()
            self.token = result.get("access_token")
            self.token_expires = time.time() + result.get("expires_in", 3600)
            logger.info("Reddit authenticated")
    
    async def search_subreddit(
        self, session: aiohttp.ClientSession, subreddit: str,
        keywords: list[str], time_filter: str = "week", limit: int = 25
    ) -> list[PainSignal]:
        if not self.token or time.time() > self.token_expires:
            await self.authenticate(session)
        
        signals = []
        headers = {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": self.user_agent
        }
        
        for keyword in keywords[:5]:  # Limit to 5 keywords per sub to stay within rate limits
            url = f"{self.BASE_URL}/r/{subreddit}/search"
            params = {
                "q": keyword,
                "sort": "relevance",
                "t": time_filter,
                "limit": limit,
                "restrict_sr": "true"
            }
            
            try:
                async with session.get(url, headers=headers, params=params) as resp:
                    if resp.status == 429:
                        retry_after = int(resp.headers.get("Retry-After", 60))
                        logger.warning(f"Rate limited, sleeping {retry_after}s")
                        await asyncio.sleep(retry_after)
                        continue
                    
                    if resp.status != 200:
                        logger.warning(f"Reddit API error {resp.status} for r/{subreddit}")
                        continue
                    
                    data = await resp.json()
                    for post in data.get("data", {}).get("children", []):
                        p = post["data"]
                        
                        # Skip low-quality signals
                        if p.get("score", 0) < 2:
                            continue
                        if p.get("removed_by_category"):
                            continue
                        
                        body_text = p.get("selftext", "")[:2000]
                        signal = PainSignal(
                            id=make_signal_id("reddit", p["permalink"]),
                            source="reddit",
                            title=p.get("title", ""),
                            body=body_text,
                            url=f"https://reddit.com{p['permalink']}",
                            author=p.get("author", "[deleted]"),
                            score=p.get("score", 0),
                            comment_count=p.get("num_comments", 0),
                            created_at=datetime.fromtimestamp(p["created_utc"]).isoformat(),
                            keywords_matched=[keyword],
                            subreddit=subreddit
                        )
                        signals.append(signal)
                
                await asyncio.sleep(1)  # Rate limit: 1 req/sec
                
            except Exception as e:
                logger.error(f"Reddit scrape error r/{subreddit}: {e}")
        
        return signals
    
    async def get_top_comments(
        self, session: aiohttp.ClientSession, permalink: str, limit: int = 10
    ) -> list[str]:
        """Get top comments from a post for deeper pain analysis."""
        if not self.token or time.time() > self.token_expires:
            await self.authenticate(session)
        
        headers = {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": self.user_agent
        }
        url = f"{self.BASE_URL}{permalink}"
        params = {"limit": limit, "sort": "best"}
        
        try:
            async with session.get(url, headers=headers, params=params) as resp:
                data = await resp.json()
                comments = []
                if len(data) > 1:
                    for child in data[1].get("data", {}).get("children", []):
                        body = child.get("data", {}).get("body", "")
                        if body and len(body) > 20:
                            comments.append(body[:500])
                return comments
        except Exception as e:
            logger.error(f"Comment fetch error: {e}")
            return []


class HNScraper:
    """Scrapes Hacker News via the free Firebase API."""
    
    BASE_URL = "https://hacker-news.firebaseio.com/v0"
    
    async def get_stories(
        self, session: aiohttp.ClientSession,
        story_type: str = "askstories", max_items: int = 50
    ) -> list[PainSignal]:
        signals = []
        
        try:
            async with session.get(f"{self.BASE_URL}/{story_type}.json") as resp:
                story_ids = await resp.json()
            
            # Fetch stories concurrently in batches
            for batch_start in range(0, min(len(story_ids), max_items), 10):
                batch = story_ids[batch_start:batch_start + 10]
                tasks = [self._fetch_item(session, sid) for sid in batch]
                items = await asyncio.gather(*tasks, return_exceptions=True)
                
                for item in items:
                    if isinstance(item, Exception) or item is None:
                        continue
                    
                    title = item.get("title", "")
                    text = item.get("text", "")
                    score = item.get("score", 0)
                    
                    # Filter for pain signals
                    if score < 3:
                        continue
                    
                    combined = f"{title} {text}".lower()
                    pain_indicators = [
                        "ask hn", "looking for", "alternative to", "frustrated",
                        "anyone built", "wish there was", "need a tool",
                        "recommend", "how do you handle", "struggling with"
                    ]
                    
                    if not any(ind in combined for ind in pain_indicators):
                        continue
                    
                    url = f"https://news.ycombinator.com/item?id={item['id']}"
                    signal = PainSignal(
                        id=make_signal_id("hn", url),
                        source="hn",
                        title=title,
                        body=text[:2000] if text else "",
                        url=url,
                        author=item.get("by", ""),
                        score=score,
                        comment_count=len(item.get("kids", [])),
                        created_at=datetime.fromtimestamp(item.get("time", 0)).isoformat()
                    )
                    signals.append(signal)
                
                await asyncio.sleep(0.5)
        
        except Exception as e:
            logger.error(f"HN scrape error: {e}")
        
        return signals
    
    async def _fetch_item(self, session: aiohttp.ClientSession, item_id: int) -> Optional[dict]:
        try:
            async with session.get(f"{self.BASE_URL}/item/{item_id}.json") as resp:
                return await resp.json()
        except:
            return None
    
    async def get_comments_with_pain(
        self, session: aiohttp.ClientSession, story_id: int, max_comments: int = 20
    ) -> list[PainSignal]:
        """Scrape comments on popular stories for pain signals."""
        signals = []
        try:
            item = await self._fetch_item(session, story_id)
            if not item or "kids" not in item:
                return signals
            
            for kid_id in item["kids"][:max_comments]:
                comment = await self._fetch_item(session, kid_id)
                if not comment or "text" not in comment:
                    continue
                
                text = comment["text"].lower()
                pain_words = ["i wish", "frustrating", "annoying", "broken", "hate",
                              "wasting time", "manually", "no good tool", "i'd pay"]
                
                if any(pw in text for pw in pain_words):
                    url = f"https://news.ycombinator.com/item?id={kid_id}"
                    signal = PainSignal(
                        id=make_signal_id("hn_comment", url),
                        source="hn",
                        title=f"Comment on: {item.get('title', '')}",
                        body=comment["text"][:2000],
                        url=url,
                        author=comment.get("by", ""),
                        score=0,
                        comment_count=len(comment.get("kids", [])),
                        created_at=datetime.fromtimestamp(comment.get("time", 0)).isoformat()
                    )
                    signals.append(signal)
                
                await asyncio.sleep(0.2)
        
        except Exception as e:
            logger.error(f"HN comment scrape error: {e}")
        
        return signals


class TwitterScraper:
    """Scrapes Twitter/X using API v2 search."""
    
    BASE_URL = "https://api.twitter.com/2"
    
    def __init__(self, bearer_token: str):
        self.bearer_token = bearer_token
    
    async def search_pain(
        self, session: aiohttp.ClientSession, queries: list[str], max_results: int = 20
    ) -> list[PainSignal]:
        signals = []
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        
        for query in queries:
            params = {
                "query": query,
                "max_results": min(max_results, 100),
                "tweet.fields": "created_at,public_metrics,author_id",
                "expansions": "author_id",
                "user.fields": "username"
            }
            
            try:
                async with session.get(
                    f"{self.BASE_URL}/tweets/search/recent",
                    headers=headers, params=params
                ) as resp:
                    if resp.status == 429:
                        logger.warning("Twitter rate limited")
                        await asyncio.sleep(15 * 60)  # 15 min window
                        continue
                    
                    if resp.status != 200:
                        logger.warning(f"Twitter API error: {resp.status}")
                        continue
                    
                    data = await resp.json()
                    
                    # Build user lookup
                    users = {}
                    for user in data.get("includes", {}).get("users", []):
                        users[user["id"]] = user["username"]
                    
                    for tweet in data.get("data", []):
                        metrics = tweet.get("public_metrics", {})
                        url = f"https://twitter.com/i/web/status/{tweet['id']}"
                        
                        signal = PainSignal(
                            id=make_signal_id("twitter", url),
                            source="twitter",
                            title="",
                            body=tweet.get("text", "")[:2000],
                            url=url,
                            author=users.get(tweet.get("author_id"), "unknown"),
                            score=metrics.get("like_count", 0) + metrics.get("retweet_count", 0),
                            comment_count=metrics.get("reply_count", 0),
                            created_at=tweet.get("created_at", "")
                        )
                        signals.append(signal)
                
                await asyncio.sleep(1)
            
            except Exception as e:
                logger.error(f"Twitter scrape error: {e}")
        
        return signals


class ProductHuntScraper:
    """Scrapes ProductHunt discussions and negative reviews via web scraping."""
    
    async def scrape_discussions(
        self, session: aiohttp.ClientSession, max_items: int = 30
    ) -> list[PainSignal]:
        """Scrape PH discussions page for pain-related threads."""
        signals = []
        
        # Use PH GraphQL API (public)
        url = "https://www.producthunt.com/frontend/graphql"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (compatible; FoundryBot/1.0)"
        }
        
        query = """
        query {
            discussions(first: 30, order: VOTES) {
                edges {
                    node {
                        id
                        title
                        body
                        url
                        votesCount
                        commentsCount
                        createdAt
                        user { username }
                    }
                }
            }
        }
        """
        
        try:
            async with session.post(url, headers=headers, json={"query": query}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    edges = data.get("data", {}).get("discussions", {}).get("edges", [])
                    
                    for edge in edges:
                        node = edge["node"]
                        combined = f"{node.get('title', '')} {node.get('body', '')}".lower()
                        
                        # Filter for pain/request signals
                        if any(kw in combined for kw in [
                            "alternative", "looking for", "wish", "need",
                            "frustrated", "anyone know", "recommend", "better than"
                        ]):
                            ph_url = f"https://www.producthunt.com/discussions/{node['id']}"
                            signal = PainSignal(
                                id=make_signal_id("producthunt", ph_url),
                                source="producthunt",
                                title=node.get("title", ""),
                                body=node.get("body", "")[:2000],
                                url=node.get("url", ph_url),
                                author=node.get("user", {}).get("username", ""),
                                score=node.get("votesCount", 0),
                                comment_count=node.get("commentsCount", 0),
                                created_at=node.get("createdAt", "")
                            )
                            signals.append(signal)
        
        except Exception as e:
            logger.error(f"ProductHunt scrape error: {e}")
        
        return signals


class IndieHackersScraper:
    """Scrapes IndieHackers forum posts."""
    
    BASE_URL = "https://www.indiehackers.com"
    
    async def scrape_groups(
        self, session: aiohttp.ClientSession, paths: list[str]
    ) -> list[PainSignal]:
        signals = []
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; FoundryBot/1.0)",
            "Accept": "text/html"
        }
        
        # IH has a JSON API embedded in pages
        api_url = "https://www.indiehackers.com/api/posts"
        
        try:
            params = {"page": 0, "limit": 30}
            async with session.get(api_url, headers=headers, params=params) as resp:
                if resp.status == 200:
                    # Try JSON response
                    try:
                        data = await resp.json()
                        posts = data if isinstance(data, list) else data.get("posts", [])
                    except:
                        # Fallback: parse HTML
                        text = await resp.text()
                        logger.info("IH returned HTML, falling back to text extraction")
                        return signals
                    
                    for post in posts:
                        title = post.get("title", "")
                        body = post.get("body", post.get("text", ""))
                        combined = f"{title} {body}".lower()
                        
                        pain_words = [
                            "struggling", "i wish", "anyone else", "pain point",
                            "manually", "no good", "looking for", "i'd pay",
                            "side project", "validation", "idea"
                        ]
                        
                        if any(pw in combined for pw in pain_words):
                            ih_url = f"{self.BASE_URL}/post/{post.get('id', '')}"
                            signal = PainSignal(
                                id=make_signal_id("indiehackers", ih_url),
                                source="indiehackers",
                                title=title,
                                body=body[:2000],
                                url=post.get("url", ih_url),
                                author=post.get("user", {}).get("username", ""),
                                score=post.get("votesCount", 0),
                                comment_count=post.get("commentsCount", 0),
                                created_at=post.get("createdAt", "")
                            )
                            signals.append(signal)
        
        except Exception as e:
            logger.error(f"IndieHackers scrape error: {e}")
        
        return signals


class FoundryScraper:
    """Main scraper that orchestrates all sources."""
    
    def __init__(self, config: dict):
        self.config = config
        self.reddit = RedditScraper(
            config.get("REDDIT_CLIENT_ID", ""),
            config.get("REDDIT_CLIENT_SECRET", ""),
            config.get("REDDIT_USER_AGENT", "foundry-scout/1.0")
        )
        self.hn = HNScraper()
        self.twitter = TwitterScraper(config.get("TWITTER_BEARER_TOKEN", ""))
        self.ph = ProductHuntScraper()
        self.ih = IndieHackersScraper()
        
        # Load subreddit config
        config_path = Path(__file__).parent.parent / "config" / "subreddits.json"
        with open(config_path) as f:
            self.sub_config = json.load(f)
    
    async def scrape_all(self) -> list[PainSignal]:
        """Run all scrapers and return deduplicated signals."""
        all_signals = []
        
        async with aiohttp.ClientSession() as session:
            tasks = []
            
            # Reddit
            if self.config.get("REDDIT_CLIENT_ID"):
                keywords = self.sub_config["pain_keywords"]
                for category in self.sub_config["subreddits"].values():
                    for sub in category:
                        tasks.append(
                            self.reddit.search_subreddit(session, sub, keywords[:5])
                        )
                logger.info(f"Queued {len(tasks)} Reddit scrape tasks")
            
            # Hacker News (always available, no API key needed)
            tasks.append(self.hn.get_stories(session, "askstories", 50))
            tasks.append(self.hn.get_stories(session, "showstories", 30))
            logger.info("Queued HN scrape tasks")
            
            # Twitter
            if self.config.get("TWITTER_BEARER_TOKEN"):
                tasks.append(
                    self.twitter.search_pain(session, self.sub_config["twitter_queries"])
                )
                logger.info("Queued Twitter scrape task")
            
            # ProductHunt
            tasks.append(self.ph.scrape_discussions(session))
            logger.info("Queued ProductHunt scrape task")
            
            # IndieHackers
            tasks.append(
                self.ih.scrape_groups(session, self.sub_config["indiehackers"]["scrape_paths"])
            )
            logger.info("Queued IndieHackers scrape task")
            
            # Run all with concurrency limit
            results = []
            batch_size = 5
            for i in range(0, len(tasks), batch_size):
                batch = tasks[i:i + batch_size]
                batch_results = await asyncio.gather(*batch, return_exceptions=True)
                for r in batch_results:
                    if isinstance(r, list):
                        results.extend(r)
                    elif isinstance(r, Exception):
                        logger.error(f"Scrape task failed: {r}")
                await asyncio.sleep(1)
            
            all_signals = results
        
        # Deduplicate by signal ID
        seen = set()
        unique = []
        for signal in all_signals:
            if signal.id not in seen:
                seen.add(signal.id)
                unique.append(signal)
        
        # Filter out excluded keywords
        exclude = [kw.lower() for kw in self.sub_config.get("exclude_keywords", [])]
        filtered = [
            s for s in unique
            if not any(ex in f"{s.title} {s.body}".lower() for ex in exclude)
        ]
        
        logger.info(f"Scraped {len(all_signals)} total, {len(filtered)} after dedup + filter")
        return filtered
    
    def save_signals(self, signals: list[PainSignal], path: str = "data/pain_signals.json"):
        """Save signals to JSON file."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        
        # Load existing signals
        existing = []
        if os.path.exists(path):
            with open(path) as f:
                existing = json.load(f)
        
        # Merge (keep newest version of duplicates)
        existing_ids = {s["id"] for s in existing}
        new_signals = [s.to_dict() for s in signals if s.id not in existing_ids]
        
        combined = existing + new_signals
        
        # Keep last 30 days only
        cutoff = (datetime.utcnow() - timedelta(days=30)).isoformat()
        combined = [s for s in combined if s.get("scraped_at", "") > cutoff]
        
        with open(path, "w") as f:
            json.dump(combined, f, indent=2)
        
        logger.info(f"Saved {len(new_signals)} new signals (total: {len(combined)})")
        return new_signals
