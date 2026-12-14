#!/usr/bin/env python3
"""Generate a clean, bright Glassmorphic GitHub Engineering Analytics SVG."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "2imVinh1809")
ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = ROOT / "assets" / "engineering-analytics.svg"


def get_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        res = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return res.stdout.strip() or None
    except Exception:
        return None


def graphql_query(token: str, query: str, variables: dict | None = None) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "engineering-analytics-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]


def fetch_metrics(token: str | None) -> dict:
    metrics = {
        "commits": 50,
        "contributions": 55,
        "prs": 2,
        "issues": 0,
        "stars": 0,
        "followers": 1,
        "public_repos": 6,
        "private_repos": 1,
        "own_repos": 3,
        "collab_repos": 4,
        "contributed_to": 6,
        "peak_day": 12,
        "monthly": [0, 0, 0, 0, 0, 22, 0, 0, 0, 2, 0, 12],
        "month_labels": [
            "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
            "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
        ],
    }
    if not token:
        return metrics

    base_q = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: [OWNER, COLLABORATOR]) {
          totalCount
          nodes {
            name
            isPrivate
            stargazerCount
            owner { login }
          }
        }
        repositoriesContributedTo(first: 100, contributionTypes: [COMMIT, PULL_REQUEST, REPOSITORY]) {
          totalCount
        }
      }
    }
    """
    data = graphql_query(token, base_q, {"login": USERNAME})
    user = data["user"]
    created_year = int(user["createdAt"][:4])
    now = dt.datetime.now(dt.timezone.utc)
    current_year = now.year

    repos = user["repositories"]["nodes"]
    public_count = sum(1 for r in repos if not r["isPrivate"])
    private_count = sum(1 for r in repos if r["isPrivate"])
    own_count = sum(1 for r in repos if r["owner"]["login"].lower() == USERNAME.lower())
    collab_count = len(repos) - own_count
    stars = sum(r["stargazerCount"] for r in repos)

    total_commits = 0
    total_prs = 0
    total_issues = 0
    total_contributions = 0
    day_counts: dict[str, int] = {}

    contrib_q = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    for year in range(created_year, current_year + 1):
        start = f"{year}-01-01T00:00:00Z"
        end = f"{year}-12-31T23:59:59Z"
        cdata = graphql_query(token, contrib_q, {"login": USERNAME, "from": start, "to": end})
        cc = cdata["user"]["contributionsCollection"]
        total_commits += cc["totalCommitContributions"]
        total_prs += cc["totalPullRequestContributions"]
        total_issues += cc["totalIssueContributions"]
        total_contributions += cc["contributionCalendar"]["totalContributions"]
        for week in cc["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                day_counts[day["date"]] = day["contributionCount"]

    month_keys: list[str] = []
    month_labels: list[str] = []
    y, m = now.year, now.month
    for i in range(11, -1, -1):
        mm = m - i
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        month_keys.append(f"{yy:04d}-{mm:02d}")
        month_labels.append(dt.date(yy, mm, 1).strftime("%b").upper())

    monthly_totals = [
        sum(cnt for d, cnt in day_counts.items() if d.startswith(k))
        for k in month_keys
    ]
    peak_day = max(day_counts.values(), default=0)

    metrics.update(
        {
            "commits": total_commits,
            "contributions": total_contributions,
            "prs": total_prs,
            "issues": total_issues,
            "stars": stars,
            "followers": user["followers"]["totalCount"],
            "public_repos": public_count,
            "private_repos": private_count,
            "own_repos": own_count,
            "collab_repos": collab_count,
            "contributed_to": max(user["repositoriesContributedTo"]["totalCount"], public_count),
            "peak_day": peak_day,
            "monthly": monthly_totals,
            "month_labels": month_labels,
        }
    )
    return metrics


def build_curve(values: list[int], x0: float, y_bottom: float, width: float, height: float) -> tuple[str, str, list[tuple[float, float, int]]]:
    vmax = max(max(values), 4)
    n = len(values)
    step = width / max(n - 1, 1)
    pts = []
    for idx, val in enumerate(values):
        x = x0 + idx * step
        y = y_bottom - (val / vmax) * height
        pts.append((round(x, 1), round(y, 1), val))

    d = [f"M {pts[0][0]},{pts[0][1]}"]
    for i in range(1, len(pts)):
        x_prev, y_prev, _ = pts[i - 1]
        x_curr, y_curr, _ = pts[i]
        cx = round((x_prev + x_curr) / 2, 1)
        d.append(f"C {cx},{y_prev} {cx},{y_curr} {x_curr},{y_curr}")

    line_d = " ".join(d)
    area_d = f"{line_d} L {pts[-1][0]},{y_bottom} L {pts[0][0]},{y_bottom} Z"
    return line_d, area_d, pts


def render_svg(m: dict) -> str:
    line_d, area_d, pts = build_curve(m["monthly"], x0=44, y_bottom=316, width=492, height=96)
    total_repos = m["public_repos"] + m["private_repos"]
    peak_month = max(m["monthly"], default=0)

    # Bar widths for right breakdown panel (max bar = 236px)
    pub_w = max(24, int(236 * (m["public_repos"] / max(total_repos, 1))))
    collab_w = max(24, int(236 * (m["collab_repos"] / max(total_repos, 1))))
    own_w = max(24, int(236 * (m["own_repos"] / max(total_repos, 1))))

    nodes_svg = []
    for (px, py, val), lbl in zip(pts, m["month_labels"]):
        fill = "#EA580C" if val == peak_month and val > 0 else ("#2563EB" if val > 0 else "#CBD5E1")
        r = "4.5" if val > 0 else "2.5"
        nodes_svg.append(
            f'<circle cx="{px}" cy="{py}" r="{r}" fill="{fill}" stroke="#FFFFFF" stroke-width="1.5"/>'
            f'<text x="{px}" y="335" text-anchor="middle" font-family="Consolas, monospace" font-size="9" font-weight="700" fill="#64748B">{lbl}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="370" viewBox="0 0 880 370" role="img" aria-label="Nguyen Le Quang Vinh Engineering Analytics Dashboard">
  <defs>
    <linearGradient id="dashBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#F8FAFC"/>
      <stop offset="60%" stop-color="#EFF6FF"/>
      <stop offset="100%" stop-color="#FFF7ED"/>
    </linearGradient>
    <linearGradient id="curveGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#2563EB"/>
      <stop offset="60%" stop-color="#0EA5E9"/>
      <stop offset="100%" stop-color="#EA580C"/>
    </linearGradient>
    <linearGradient id="curveFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#2563EB" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#2563EB" stop-opacity="0.01"/>
    </linearGradient>
    <filter id="softShadow" x="-10%" y="-10%" width="120%" height="125%">
      <feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#0F172A" flood-opacity="0.05"/>
    </filter>
  </defs>

  <style>
    .drawCurve {{
      stroke-dasharray: 820;
      animation: revealCurve 2.2s cubic-bezier(0.22, 1, 0.36, 1) both;
    }}
    .barAnim {{
      transform-origin: 604px 0px;
      animation: growBar 1.2s cubic-bezier(0.22, 1, 0.36, 1) both;
    }}
    .syncDot {{
      animation: dotPulse 2s ease-in-out infinite;
    }}
    @keyframes revealCurve {{
      from {{ stroke-dashoffset: 820; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes growBar {{
      from {{ transform: scaleX(0); }}
      to {{ transform: scaleX(1); }}
    }}
    @keyframes dotPulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.4; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .drawCurve, .barAnim, .syncDot {{
        animation: none !important;
      }}
    }}
  </style>

  <!-- Outer Bright Glass Frame -->
  <rect x="2" y="2" width="876" height="366" rx="18" fill="url(#dashBg)" stroke="#CBD5E1" stroke-width="1.5"/>

  <!-- Top Header Bar -->
  <rect x="20" y="16" width="840" height="36" rx="10" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
  <rect x="32" y="26" width="16" height="16" rx="4" fill="#2563EB"/>
  <path d="M 36 37 L 39 33 L 42 35 L 45 30" fill="none" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="58" y="38.5" font-family="'Segoe UI', Inter, Arial, sans-serif" font-size="13" font-weight="800" letter-spacing="0.6" fill="#0F172A">
    ENGINEERING METRICS  <tspan fill="#94A3B8">//</tspan>  <tspan fill="#2563EB">GITHUB ACTIVITY OVERVIEW</tspan>
  </text>

  <rect x="614" y="23" width="150" height="22" rx="11" fill="#ECFDF5" stroke="#A7F3D0" stroke-width="1"/>
  <circle class="syncDot" cx="628" cy="34" r="3.5" fill="#10B981"/>
  <text x="694" y="37.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#047857">AUTO-SYNCED (12H)</text>

  <rect x="772" y="23" width="76" height="22" rx="11" fill="#EFF6FF" stroke="#BFDBFE" stroke-width="1"/>
  <text x="810" y="37.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#1D4ED8">@{USERNAME[:8]}</text>

  <!-- ROW 1: 4 EXECUTIVE KPI CARDS -->
  <!-- KPI 1: Commits -->
  <g filter="url(#softShadow)">
    <rect x="20" y="64" width="201" height="84" rx="12" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <rect x="20" y="64" width="5" height="84" rx="2.5" fill="#2563EB"/>
    <text x="38" y="86" font-family="'Segoe UI', Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="0.6" fill="#64748B">TOTAL COMMITS</text>
    <text x="38" y="120" font-family="'Segoe UI', Arial, sans-serif" font-size="28" font-weight="800" fill="#0F172A">{m['commits']}</text>
    <text x="38" y="137" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#2563EB">All-time code pushes</text>
  </g>

  <!-- KPI 2: Contributions -->
  <g filter="url(#softShadow)">
    <rect x="233" y="64" width="201" height="84" rx="12" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <rect x="233" y="64" width="5" height="84" rx="2.5" fill="#0EA5E9"/>
    <text x="251" y="86" font-family="'Segoe UI', Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="0.6" fill="#64748B">CONTRIBUTIONS</text>
    <text x="251" y="120" font-family="'Segoe UI', Arial, sans-serif" font-size="28" font-weight="800" fill="#0F172A">{m['contributions']}</text>
    <text x="251" y="137" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#0284C7">Peak: {m['peak_day']} actions / day</text>
  </g>

  <!-- KPI 3: Active Repositories -->
  <g filter="url(#softShadow)">
    <rect x="446" y="64" width="201" height="84" rx="12" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <rect x="446" y="64" width="5" height="84" rx="2.5" fill="#10B981"/>
    <text x="464" y="86" font-family="'Segoe UI', Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="0.6" fill="#64748B">ACTIVE REPOSITORIES</text>
    <text x="464" y="120" font-family="'Segoe UI', Arial, sans-serif" font-size="28" font-weight="800" fill="#0F172A">{total_repos}</text>
    <text x="464" y="137" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#059669">{m['own_repos']} Own • {m['collab_repos']} Team Collab</text>
  </g>

  <!-- KPI 4: Pull Requests -->
  <g filter="url(#softShadow)">
    <rect x="659" y="64" width="201" height="84" rx="12" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <rect x="659" y="64" width="5" height="84" rx="2.5" fill="#EA580C"/>
    <text x="677" y="86" font-family="'Segoe UI', Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="0.6" fill="#64748B">PULL REQUESTS</text>
    <text x="677" y="120" font-family="'Segoe UI', Arial, sans-serif" font-size="28" font-weight="800" fill="#0F172A">{m['prs']}</text>
    <text x="677" y="137" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#EA580C">Contributed to {m['contributed_to']} repos</text>
  </g>

  <!-- ROW 2 LEFT: 12-MONTH CONTRIBUTION VELOCITY CHART -->
  <g filter="url(#softShadow)">
    <rect x="20" y="162" width="548" height="190" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <text x="38" y="186" font-family="'Segoe UI', Arial, sans-serif" font-size="12" font-weight="800" fill="#0F172A">
      12-Month Contribution Velocity
    </text>
    <text x="548" y="186" text-anchor="end" font-family="Consolas, monospace" font-size="10.5" font-weight="700" fill="#2563EB">
      PEAK MONTH: {peak_month} CONTRIB
    </text>

    <!-- Subtle Chart Grid -->
    <line x1="38" y1="316" x2="548" y2="316" stroke="#CBD5E1" stroke-width="1.2"/>
    <line x1="38" y1="284" x2="548" y2="284" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4 4"/>
    <line x1="38" y1="252" x2="548" y2="252" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4 4"/>
    <line x1="38" y1="220" x2="548" y2="220" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4 4"/>

    <!-- Smooth Area & Animated Curve -->
    <path d="{area_d}" fill="url(#curveFill)"/>
    <path d="{line_d}" fill="none" stroke="url(#curveGrad)" stroke-width="3" stroke-linecap="round" class="drawCurve"/>
    {''.join(nodes_svg)}
  </g>

  <!-- ROW 2 RIGHT: REPOSITORY & COLLABORATION BREAKDOWN -->
  <g filter="url(#softShadow)">
    <rect x="584" y="162" width="276" height="190" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1"/>
    <text x="604" y="186" font-family="'Segoe UI', Arial, sans-serif" font-size="12" font-weight="800" fill="#0F172A">
      Repository &amp; Team Breakdown
    </text>

    <g font-family="'Segoe UI', Arial, sans-serif" font-size="11" font-weight="600">
      <text x="604" y="214" fill="#475569">Public Repositories</text>
      <text x="840" y="214" text-anchor="end" font-weight="700" fill="#0F172A">{m['public_repos']} / {total_repos}</text>
      <rect x="604" y="220" width="236" height="7" rx="3.5" fill="#F1F5F9"/>
      <rect x="604" y="220" width="{pub_w}" height="7" rx="3.5" fill="#2563EB" class="barAnim"/>

      <text x="604" y="248" fill="#475569">Team Collaborations</text>
      <text x="840" y="248" text-anchor="end" font-weight="700" fill="#0F172A">{m['collab_repos']} / {total_repos}</text>
      <rect x="604" y="254" width="236" height="7" rx="3.5" fill="#F1F5F9"/>
      <rect x="604" y="254" width="{collab_w}" height="7" rx="3.5" fill="#10B981" class="barAnim"/>

      <text x="604" y="282" fill="#475569">Owned Repositories</text>
      <text x="840" y="282" text-anchor="end" font-weight="700" fill="#0F172A">{m['own_repos']} ({m['private_repos']} Private)</text>
      <rect x="604" y="288" width="236" height="7" rx="3.5" fill="#F1F5F9"/>
      <rect x="604" y="288" width="{own_w}" height="7" rx="3.5" fill="#EA580C" class="barAnim"/>
    </g>

    <rect x="604" y="312" width="236" height="26" rx="7" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1"/>
    <text x="722" y="329" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#334155">
      {m['followers']} Followers  •  {m['stars']} Stars  •  MVC &amp; SOA
    </text>
  </g>
</svg>
"""


def main() -> None:
    token = get_token()
    metrics = fetch_metrics(token)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(render_svg(metrics), encoding="utf-8")
    print(f"Generated {OUT_PATH} with metrics: {json.dumps(metrics)}")


if __name__ == "__main__":
    main()
