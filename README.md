# 🏭 FOUNDRY — Autonomous Micro-SaaS Factory

An AI agent swarm that discovers pain points, validates opportunities, builds micro-SaaS tools, deploys them, and monetizes — all autonomously.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    ORCHESTRATOR                       │
│              (foundry.py — cron or manual)            │
└──────────┬──────────────┬──────────────┬─────────────┘
           │              │              │
     ┌─────▼─────┐ ┌─────▼─────┐ ┌─────▼─────┐
     │   SCOUT   │ │  ANALYST  │ │  BUILDER  │
     │           │ │           │ │           │
     │ Reddit    │ │ Validate  │ │ Generate  │
     │ HN        │ │ Score     │ │ Deploy    │
     │ Twitter   │ │ Spec      │ │ Launch    │
     │ PH        │ │ Compete   │ │ Monitor   │
     │ IH        │ │ Price     │ │ Iterate   │
     └─────┬─────┘ └─────┬─────┘ └─────┬─────┘
           │              │              │
     ┌─────▼──────────────▼──────────────▼─────────────┐
     │              DATA STORE (JSON / Convex)          │
     └──────────┬──────────────────────┬───────────────┘
                │                      │
     ┌──────────▼──────────┐  ┌───────▼────────────┐
     │  Mission Control    │  │  Telegram Digest    │
     │  (Foundry Tab)      │  │  (Daily Summary)    │
     └─────────────────────┘  └────────────────────┘
```

## Agents

### 1. Scout Agent (`agents/scout.py`)
Scrapes pain signals from:
- **Reddit** — r/SaaS, r/smallbusiness, r/webdev, r/entrepreneur, r/selfhosted, r/Automate + 20 more
- **Hacker News** — Ask HN, Show HN comments, front page complaints
- **Twitter/X** — "I wish there was...", "why is there no...", frustration signals
- **Product Hunt** — negative reviews, feature gaps, "alternatives to" discussions
- **IndieHackers** — pain posts, idea validation threads, "I'd pay for..." signals

### 2. Analyst Agent (`agents/analyst.py`)
- Deduplicates and clusters pain signals
- Checks for existing solutions + why they fail
- Scores: build effort (1-10) × revenue potential (1-10) × market size
- Generates one-page build spec with pricing model
- Outputs ranked opportunity cards

### 3. Builder Agent (`agents/builder.py`)
- Takes approved spec → generates full working app
- Creates landing page with Stripe checkout
- Deploys to Vercel automatically
- Posts launch announcement to source communities
- Tracks signups, revenue, churn per product

## Setup

```bash
# 1. Clone and install
cd foundry
pip install -r requirements.txt

# 2. Configure API keys
cp config/config.example.env config/.env
# Edit .env with your keys

# 3. Run the pipeline
python foundry.py --mode full        # Full pipeline
python foundry.py --mode scout       # Scout only
python foundry.py --mode analyst     # Analyst only (needs scout data)
python foundry.py --mode build       # Build top opportunity

# 4. Run daily via cron
python foundry.py --mode cron        # Scout + Analyst, digest to Telegram

# 5. Dashboard
# Copy dashboard/FoundryTab.jsx into your Mission Control project
```

## Config

See `config/config.example.env` for all required API keys:
- `ANTHROPIC_API_KEY` — Claude API for analysis
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` — Reddit API
- `HN_API` — No key needed (free Firebase API)
- `TWITTER_BEARER_TOKEN` — Twitter/X API v2
- `TELEGRAM_BOT_TOKEN` — For daily digest
- `TELEGRAM_CHAT_ID` — Your Telegram user/group ID
- `VERCEL_TOKEN` — For auto-deployment
- `STRIPE_SECRET_KEY` — For payment integration

## Data Flow

1. Scout runs → writes `data/pain_signals.json`
2. Analyst runs → reads signals → writes `data/opportunities.json`
3. Builder runs → reads top opportunity → generates code → deploys
4. Dashboard reads from `data/` or Convex DB
5. Telegram bot sends daily digest at configured time

## File Structure

```
foundry/
├── foundry.py              # Main orchestrator
├── requirements.txt
├── config/
│   ├── config.example.env
│   ├── subreddits.json     # Monitored subreddits + keywords
│   └── prompts.json        # Claude prompts for each agent
├── agents/
│   ├── scout.py            # Pain discovery agent
│   ├── analyst.py          # Validation + spec agent
│   └── builder.py          # Code gen + deploy agent
├── utils/
│   ├── scraper.py          # Reddit/HN/Twitter scrapers
│   ├── telegram.py         # Telegram notifier
│   └── deployer.py         # Vercel deployment helper
├── templates/
│   ├── landing.html        # Landing page template
│   ├── stripe_checkout.js  # Stripe integration template
│   └── next_app/           # Next.js app template
├── dashboard/
│   └── FoundryTab.jsx      # Mission Control dashboard component
└── data/
    ├── pain_signals.json
    ├── opportunities.json
    └── launched_products.json
```
