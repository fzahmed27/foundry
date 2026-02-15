/**
 * FOUNDRY TAB — Mission Control Dashboard Component
 * Autonomous Micro-SaaS Factory Dashboard
 * 
 * Drop this into your Mission Control app alongside your existing tabs.
 * Reads from your Foundry data files (pain_signals.json, opportunities.json, launched_products.json)
 * 
 * Integration:
 *   1. Copy this file to your Mission Control components directory
 *   2. Add "FOUNDRY" to your tab navigation
 *   3. Wire up the data source (local JSON files, Convex DB, or API)
 */

import React, { useState, useEffect, useMemo } from 'react';

// ============================================================
// DATA TYPES
// ============================================================

/*
  PainSignal: { id, source, title, body, url, score, comment_count, created_at, subreddit }
  Opportunity: { pain_title, opportunity_score, verdict, our_angle, build_spec, source_cluster, kill_reasons, analyzed_at }
  Product: { name, project_name, status, deploy_result, revenue: { mrr, subscribers, total_revenue }, built_at }
*/

// ============================================================
// SAMPLE DATA (Replace with real data fetching)
// ============================================================

const SAMPLE_DATA = {
  signals: [
    { id: "a1b2c3", source: "reddit", title: "Why is there no simple tool for...", body: "I spend 2 hours every week manually...", url: "#", score: 47, comment_count: 23, subreddit: "SaaS", created_at: new Date().toISOString() },
    { id: "d4e5f6", source: "hn", title: "Ask HN: How do you handle invoice follow-ups?", body: "Every month I chase 10+ clients...", url: "#", score: 89, comment_count: 45, created_at: new Date().toISOString() },
    { id: "g7h8i9", source: "twitter", title: "", body: "I wish there was a tool that automatically...", url: "#", score: 12, comment_count: 3, created_at: new Date().toISOString() },
  ],
  opportunities: [
    {
      pain_title: "Invoice Follow-up Automation",
      opportunity_score: 87,
      verdict: "BUILD",
      our_angle: "WhatsApp-native invoice reminder that sends escalating follow-ups automatically",
      build_spec: { pricing: "$29/mo", estimated_build_time: "6h", core_feature: "Auto-escalating payment reminders via WhatsApp", landing_page_headline: "Stop Chasing Invoices. Get Paid on Time.", target_first_10_customers: "Freelancers in r/freelance" },
      source_cluster: { signal_count: 14, source_urls: ["#", "#"] },
      kill_reasons: "WhatsApp Business API costs may eat margin",
      analyzed_at: new Date().toISOString()
    },
    {
      pain_title: "Changelog to Social Media",
      opportunity_score: 72,
      verdict: "BUILD",
      our_angle: "Auto-convert GitHub releases into Twitter threads and LinkedIn posts",
      build_spec: { pricing: "$19/mo", estimated_build_time: "4h", core_feature: "GitHub webhook → social post pipeline", landing_page_headline: "Ship Features. We'll Tell the World.", target_first_10_customers: "Indie hackers on Twitter" },
      source_cluster: { signal_count: 8 },
      kill_reasons: "Twitter API pricing unpredictable",
      analyzed_at: new Date().toISOString()
    },
    {
      pain_title: "Client Reporting Dashboard",
      opportunity_score: 45,
      verdict: "PASS",
      our_angle: "Too crowded — DataBox, AgencyAnalytics, etc.",
      build_spec: { pricing: "$49/mo", estimated_build_time: "20h" },
      source_cluster: { signal_count: 5 },
      kill_reasons: "Highly competitive, requires many integrations",
      analyzed_at: new Date().toISOString()
    },
  ],
  products: [
    {
      name: "Invoice Follow-up Automation",
      project_name: "invoice-followup",
      status: "deployed",
      deploy_result: { deploy_url: "https://invoice-followup.vercel.app" },
      revenue: { mrr: 58, subscribers: 2, total_revenue: 58 },
      built_at: new Date(Date.now() - 86400000 * 3).toISOString()
    }
  ],
  pipeline_stats: {
    total_signals: 247,
    total_clusters: 34,
    total_opportunities: 12,
    build_candidates: 3,
    products_launched: 1,
    total_mrr: 58,
    api_cost_today: 1.23,
    last_scout_run: new Date(Date.now() - 3600000).toISOString(),
  }
};

// ============================================================
// HELPER COMPONENTS
// ============================================================

const Badge = ({ children, color = "cyan" }) => {
  const colors = {
    cyan: "border-cyan-500/50 text-cyan-400 bg-cyan-500/10",
    green: "border-green-500/50 text-green-400 bg-green-500/10",
    red: "border-red-500/50 text-red-400 bg-red-500/10",
    yellow: "border-yellow-500/50 text-yellow-400 bg-yellow-500/10",
    purple: "border-purple-500/50 text-purple-400 bg-purple-500/10",
    orange: "border-orange-500/50 text-orange-400 bg-orange-500/10",
  };
  return (
    <span className={`px-2 py-0.5 text-xs font-mono border rounded ${colors[color] || colors.cyan}`}>
      {children}
    </span>
  );
};

const StatCard = ({ label, value, sub, color = "text-cyan-400" }) => (
  <div className="border border-gray-700/50 rounded-lg p-4 bg-gray-900/50">
    <div className="text-xs font-mono text-gray-500 uppercase tracking-wider">{label}</div>
    <div className={`text-2xl font-mono font-bold mt-1 ${color}`}>{value}</div>
    {sub && <div className="text-xs font-mono text-gray-600 mt-1">{sub}</div>}
  </div>
);

const SourceIcon = ({ source }) => {
  const icons = {
    reddit: "🔴",
    hn: "🟠",
    twitter: "🐦",
    producthunt: "🐱",
    indiehackers: "💡"
  };
  return <span className="mr-1">{icons[source] || "📡"}</span>;
};

const VerdictBadge = ({ verdict }) => {
  const map = {
    BUILD: { color: "green", label: "BUILD" },
    PASS: { color: "red", label: "PASS" },
    NEEDS_MORE_DATA: { color: "yellow", label: "NEEDS DATA" },
  };
  const v = map[verdict] || { color: "cyan", label: verdict };
  return <Badge color={v.color}>{v.label}</Badge>;
};

const ScoreBar = ({ score, max = 100 }) => {
  const pct = Math.min((score / max) * 100, 100);
  const color = score >= 75 ? "bg-green-500" : score >= 50 ? "bg-yellow-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full transition-all`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs font-mono text-gray-400">{score}</span>
    </div>
  );
};

const timeAgo = (dateStr) => {
  if (!dateStr) return "";
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
};

// ============================================================
// PIPELINE OVERVIEW
// ============================================================

const PipelineOverview = ({ stats }) => (
  <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
    <StatCard label="Signals" value={stats.total_signals} sub="pain signals scraped" />
    <StatCard label="Clusters" value={stats.total_clusters} sub="unique pain themes" />
    <StatCard label="Opportunities" value={stats.total_opportunities} sub="validated specs" />
    <StatCard label="BUILD" value={stats.build_candidates} sub="ready to ship" color="text-green-400" />
    <StatCard label="Launched" value={stats.products_launched} sub="live products" color="text-purple-400" />
    <StatCard label="MRR" value={`$${stats.total_mrr}`} sub="monthly revenue" color="text-green-400" />
    <StatCard label="API Cost" value={`$${stats.api_cost_today}`} sub="today" color="text-yellow-400" />
  </div>
);

// ============================================================
// LIVE SIGNAL FEED
// ============================================================

const SignalFeed = ({ signals }) => (
  <div className="border border-gray-700/50 rounded-lg bg-gray-900/30">
    <div className="flex justify-between items-center px-4 py-3 border-b border-gray-700/50">
      <h3 className="text-sm font-mono text-red-400 uppercase tracking-wider">▶ Live Signal Feed</h3>
      <span className="text-xs font-mono text-gray-600">{signals.length} signals</span>
    </div>
    <div className="max-h-80 overflow-y-auto">
      {signals.map((signal) => (
        <div key={signal.id} className="px-4 py-3 border-b border-gray-800/50 hover:bg-gray-800/30 transition-colors">
          <div className="flex items-start gap-2">
            <SourceIcon source={signal.source} />
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <a href={signal.url} target="_blank" rel="noopener noreferrer"
                   className="text-sm font-mono text-gray-300 hover:text-cyan-400 truncate">
                  {signal.title || signal.body?.slice(0, 80) + "..."}
                </a>
              </div>
              <div className="flex items-center gap-3 mt-1">
                <Badge color="purple">{signal.source}</Badge>
                {signal.subreddit && <span className="text-xs font-mono text-gray-600">r/{signal.subreddit}</span>}
                <span className="text-xs font-mono text-gray-600">▲{signal.score}</span>
                <span className="text-xs font-mono text-gray-600">💬{signal.comment_count}</span>
                <span className="text-xs font-mono text-gray-700">{timeAgo(signal.created_at)}</span>
              </div>
            </div>
          </div>
        </div>
      ))}
    </div>
  </div>
);

// ============================================================
// OPPORTUNITY CARDS
// ============================================================

const OpportunityCard = ({ opp, index, onBuild }) => {
  const [expanded, setExpanded] = useState(false);
  const spec = opp.build_spec || {};

  return (
    <div className="border border-gray-700/50 rounded-lg bg-gray-900/30 hover:border-gray-600/50 transition-colors">
      <div className="p-4">
        {/* Header */}
        <div className="flex items-start justify-between">
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1">
              <VerdictBadge verdict={opp.verdict} />
              <span className="text-lg font-mono text-gray-200">{opp.pain_title}</span>
            </div>
            <ScoreBar score={opp.opportunity_score} />
          </div>
        </div>

        {/* Quick stats */}
        <div className="flex items-center gap-4 mt-3">
          <span className="text-xs font-mono text-gray-500">
            📡 {opp.source_cluster?.signal_count || 0} signals
          </span>
          <span className="text-xs font-mono text-gray-500">
            ⏱ {spec.estimated_build_time || "?"}h build
          </span>
          <span className="text-xs font-mono text-green-400">
            💰 {spec.pricing || "TBD"}
          </span>
        </div>

        {/* Angle */}
        <p className="text-sm font-mono text-gray-400 mt-2">{opp.our_angle}</p>

        {/* Expanded details */}
        {expanded && (
          <div className="mt-4 pt-4 border-t border-gray-800/50 space-y-3">
            {spec.core_feature && (
              <div>
                <span className="text-xs font-mono text-gray-600 uppercase">Core Feature</span>
                <p className="text-sm font-mono text-gray-300 mt-1">{spec.core_feature}</p>
              </div>
            )}
            {spec.landing_page_headline && (
              <div>
                <span className="text-xs font-mono text-gray-600 uppercase">Headline</span>
                <p className="text-sm font-mono text-cyan-400 mt-1">"{spec.landing_page_headline}"</p>
              </div>
            )}
            {spec.target_first_10_customers && (
              <div>
                <span className="text-xs font-mono text-gray-600 uppercase">First 10 Customers</span>
                <p className="text-sm font-mono text-gray-300 mt-1">{spec.target_first_10_customers}</p>
              </div>
            )}
            {opp.kill_reasons && (
              <div>
                <span className="text-xs font-mono text-red-500 uppercase">⚠ Risks</span>
                <p className="text-sm font-mono text-gray-400 mt-1">{opp.kill_reasons}</p>
              </div>
            )}
          </div>
        )}

        {/* Actions */}
        <div className="flex items-center gap-2 mt-3">
          <button
            onClick={() => setExpanded(!expanded)}
            className="px-3 py-1 text-xs font-mono border border-gray-700 text-gray-400 
                       hover:text-cyan-400 hover:border-cyan-500/50 rounded transition-colors"
          >
            {expanded ? "COLLAPSE" : "DETAILS"}
          </button>
          {opp.verdict === "BUILD" && (
            <button
              onClick={() => onBuild && onBuild(opp, index)}
              className="px-3 py-1 text-xs font-mono border border-green-500/50 text-green-400 
                         bg-green-500/10 hover:bg-green-500/20 rounded transition-colors"
            >
              🔨 BUILD THIS
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================
// LAUNCHED PRODUCTS
// ============================================================

const ProductCard = ({ product }) => {
  const revenue = product.revenue || {};
  const statusColor = {
    deployed: "green",
    built: "yellow",
    failed: "red"
  }[product.status] || "cyan";

  return (
    <div className="border border-gray-700/50 rounded-lg bg-gray-900/30 p-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-base font-mono text-gray-200">{product.name}</span>
            <Badge color={statusColor}>{product.status?.toUpperCase()}</Badge>
          </div>
          {product.deploy_result?.deploy_url && (
            <a href={product.deploy_result.deploy_url} target="_blank" rel="noopener noreferrer"
               className="text-xs font-mono text-cyan-500 hover:text-cyan-400 mt-1 block">
              {product.deploy_result.deploy_url}
            </a>
          )}
        </div>
        <div className="text-right">
          <div className="text-xl font-mono font-bold text-green-400">${revenue.mrr || 0}</div>
          <div className="text-xs font-mono text-gray-600">MRR</div>
        </div>
      </div>
      <div className="flex items-center gap-4 mt-3">
        <span className="text-xs font-mono text-gray-500">👥 {revenue.subscribers || 0} subs</span>
        <span className="text-xs font-mono text-gray-500">💵 ${revenue.total_revenue || 0} total</span>
        <span className="text-xs font-mono text-gray-700">{timeAgo(product.built_at)}</span>
      </div>
    </div>
  );
};

// ============================================================
// MAIN FOUNDRY TAB
// ============================================================

const FoundryTab = ({ 
  // Pass real data as props, or use sample data for demo
  data = SAMPLE_DATA 
}) => {
  const [view, setView] = useState("pipeline"); // pipeline | signals | opportunities | products
  const [buildingOpp, setBuildingOpp] = useState(null);

  const { signals, opportunities, products, pipeline_stats } = data;

  const buildOpps = useMemo(() => 
    opportunities.filter(o => o.verdict === "BUILD").sort((a, b) => b.opportunity_score - a.opportunity_score),
    [opportunities]
  );

  const handleBuild = (opp, index) => {
    setBuildingOpp(opp);
    // Trigger build via API call to your backend
    // fetch('/api/foundry/build', { method: 'POST', body: JSON.stringify({ opportunity_index: index }) })
    console.log("Building:", opp.pain_title);
    // For now, just show confirmation
    setTimeout(() => setBuildingOpp(null), 3000);
  };

  return (
    <div className="space-y-6 p-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-mono text-gray-300 uppercase tracking-wider">🏭 Foundry</h2>
          <Badge color="green">ACTIVE</Badge>
          <span className="text-xs font-mono text-gray-600">
            Last scan: {timeAgo(pipeline_stats.last_scout_run)}
          </span>
        </div>
        <div className="flex gap-2">
          {["pipeline", "signals", "opportunities", "products"].map((v) => (
            <button
              key={v}
              onClick={() => setView(v)}
              className={`px-3 py-1 text-xs font-mono rounded border transition-colors ${
                view === v
                  ? "border-cyan-500/50 text-cyan-400 bg-cyan-500/10"
                  : "border-gray-700 text-gray-500 hover:text-gray-300"
              }`}
            >
              {v.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {/* Building notification */}
      {buildingOpp && (
        <div className="border border-green-500/50 rounded-lg p-3 bg-green-500/5 animate-pulse">
          <span className="text-sm font-mono text-green-400">
            🔨 Building "{buildingOpp.pain_title}"... Check terminal for progress.
          </span>
        </div>
      )}

      {/* Pipeline Overview (always visible) */}
      <PipelineOverview stats={pipeline_stats} />

      {/* View-specific content */}
      {view === "pipeline" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Left: Signal feed + Top BUILD */}
          <div className="space-y-6">
            <SignalFeed signals={signals} />
          </div>
          {/* Right: Top opportunities + Products */}
          <div className="space-y-6">
            <div>
              <h3 className="text-sm font-mono text-green-400 uppercase tracking-wider mb-3">
                ▶ Top BUILD Candidates
              </h3>
              <div className="space-y-3">
                {buildOpps.slice(0, 3).map((opp, i) => (
                  <OpportunityCard key={i} opp={opp} index={i} onBuild={handleBuild} />
                ))}
                {buildOpps.length === 0 && (
                  <div className="text-sm font-mono text-gray-600 py-8 text-center">
                    No BUILD candidates yet. Run Scout + Analyst first.
                  </div>
                )}
              </div>
            </div>
            {products.length > 0 && (
              <div>
                <h3 className="text-sm font-mono text-purple-400 uppercase tracking-wider mb-3">
                  ▶ Launched Products
                </h3>
                <div className="space-y-3">
                  {products.map((p, i) => <ProductCard key={i} product={p} />)}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {view === "signals" && <SignalFeed signals={signals} />}

      {view === "opportunities" && (
        <div className="space-y-3">
          <h3 className="text-sm font-mono text-cyan-400 uppercase tracking-wider">
            All Opportunities ({opportunities.length})
          </h3>
          {opportunities.map((opp, i) => (
            <OpportunityCard key={i} opp={opp} index={i} onBuild={handleBuild} />
          ))}
        </div>
      )}

      {view === "products" && (
        <div className="space-y-3">
          <h3 className="text-sm font-mono text-purple-400 uppercase tracking-wider">
            Launched Products ({products.length})
          </h3>
          {products.length > 0 ? (
            products.map((p, i) => <ProductCard key={i} product={p} />)
          ) : (
            <div className="text-sm font-mono text-gray-600 py-8 text-center">
              No products launched yet. Build your first opportunity!
            </div>
          )}
          {/* Revenue summary */}
          {products.length > 0 && (
            <div className="border border-green-500/20 rounded-lg p-4 bg-green-500/5 mt-4">
              <div className="grid grid-cols-3 gap-4">
                <div>
                  <div className="text-xs font-mono text-gray-500 uppercase">Total MRR</div>
                  <div className="text-2xl font-mono font-bold text-green-400">
                    ${products.reduce((s, p) => s + (p.revenue?.mrr || 0), 0)}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-mono text-gray-500 uppercase">Total Subscribers</div>
                  <div className="text-2xl font-mono font-bold text-cyan-400">
                    {products.reduce((s, p) => s + (p.revenue?.subscribers || 0), 0)}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-mono text-gray-500 uppercase">Total Revenue</div>
                  <div className="text-2xl font-mono font-bold text-green-400">
                    ${products.reduce((s, p) => s + (p.revenue?.total_revenue || 0), 0)}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default FoundryTab;
