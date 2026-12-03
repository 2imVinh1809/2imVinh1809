#!/usr/bin/env python3
"""Generate the animated Lamborghini Motorsport GitHub Telemetry SVG."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import subprocess
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "2imVinh1809")
ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = ROOT / "assets" / "lambo-engine-analytics.svg"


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
            "User-Agent": "lambo-telemetry-generator",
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
        "commits": 46,
        "contributions": 51,
        "prs": 2,
        "issues": 0,
        "stars": 0,
        "followers": 1,
        "public_repos": 6,
        "private_repos": 1,
        "own_repos": 3,
        "collab_repos": 4,
        "contributed_to": 6,
        "peak_day": 9,
        "monthly": [0, 0, 0, 0, 0, 22, 0, 0, 0, 2, 0, 8],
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


def build_dyno_path(values: list[int], x0: float, y_bottom: float, width: float, height: float) -> tuple[str, str, list[tuple[float, float, int]]]:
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
    line_d, area_d, pts = build_dyno_path(m["monthly"], x0=54, y_bottom=352, width=772, height=44)
    total_repos = m["public_repos"] + m["private_repos"]
    peak_month = max(m["monthly"], default=0)

    # Bar widths (max bar = 236px)
    commit_w = min(236, max(48, int(236 * min(1.0, m["commits"] / max(m["commits"], 50)))))
    contrib_w = min(236, max(48, int(236 * min(1.0, m["contributions"] / max(m["contributions"], 60)))))
    pr_w = min(236, max(36, int(236 * min(1.0, max(m["prs"], 1) / 10))))
    peak_w = min(236, max(42, int(236 * min(1.0, max(m["peak_day"], 1) / 12))))

    dyno_nodes = []
    for (px, py, val), lbl in zip(pts, m["month_labels"]):
        color = "#FFD400" if val > 0 else "#475569"
        r = "4" if val > 0 else "2.5"
        dyno_nodes.append(
            f'<circle cx="{px}" cy="{py}" r="{r}" fill="{color}" stroke="#0B101D" stroke-width="1.2"/>'
            f'<text x="{px}" y="368" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" font-weight="700" fill="#94A3B8">{lbl}</text>'
        )

    # Tachometer ticks around cx=152, cy=168
    ticks_svg = []
    cx, cy = 152, 168
    for i in range(10):
        deg = 135 + i * 30
        rad = math.radians(deg)
        x1 = cx + 62 * math.cos(rad)
        y1 = cy + 62 * math.sin(rad)
        x2 = cx + 72 * math.cos(rad)
        y2 = cy + 72 * math.sin(rad)
        tx = cx + 50 * math.cos(rad)
        ty = cy + 50 * math.sin(rad) + 3.5
        tcol = "#FF1E2D" if i >= 7 else ("#FFD400" if i >= 4 else "#00F0FF")
        ticks_svg.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{tcol}" stroke-width="2.5" stroke-linecap="round"/>'
            f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="9.5" font-weight="800" fill="{tcol}">{i}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="390" viewBox="0 0 880 390" role="img" aria-label="Motorsport GitHub Performance Telemetry">
  <defs>
    <linearGradient id="cockpitBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#090D18"/>
      <stop offset="50%" stop-color="#131C30"/>
      <stop offset="100%" stop-color="#090D18"/>
    </linearGradient>
    <linearGradient id="chassisGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#FFE600"/>
      <stop offset="45%" stop-color="#FF6B00"/>
      <stop offset="75%" stop-color="#FF1E2D"/>
      <stop offset="100%" stop-color="#00F0FF"/>
    </linearGradient>
    <linearGradient id="rpmArc" x1="0%" y1="100%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00F0FF"/>
      <stop offset="55%" stop-color="#FFE600"/>
      <stop offset="100%" stop-color="#FF1E2D"/>
    </linearGradient>
    <linearGradient id="dynoLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00F0FF"/>
      <stop offset="50%" stop-color="#FFE600"/>
      <stop offset="100%" stop-color="#FF1E2D"/>
    </linearGradient>
    <linearGradient id="dynoFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FFD400" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#FF1E2D" stop-opacity="0.02"/>
    </linearGradient>
    <filter id="neonGlow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="3" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <style>
    .rpmNeedle {{
      transform-origin: 152px 168px;
      animation: revNeedle 3.2s ease-in-out infinite;
    }}
    .barGrow {{
      transform-origin: 318px 0px;
      animation: barExpand 1.4s cubic-bezier(0.22, 1, 0.36, 1) both;
    }}
    .ringPulse {{
      animation: boostPulse 2.8s ease-in-out infinite;
    }}
    .dynoAnim {{
      stroke-dasharray: 920;
      animation: drawDyno 3.6s ease-out infinite;
    }}
    .liveDot {{
      animation: corsaPulse 1.6s ease-in-out infinite;
    }}
    @keyframes revNeedle {{
      0%, 100% {{ transform: rotate(86deg); }}
      40% {{ transform: rotate(116deg); }}
      70% {{ transform: rotate(102deg); }}
    }}
    @keyframes barExpand {{
      from {{ transform: scaleX(0); }}
      to {{ transform: scaleX(1); }}
    }}
    @keyframes boostPulse {{
      0%, 100% {{ opacity: 0.85; }}
      50% {{ opacity: 1; }}
    }}
    @keyframes drawDyno {{
      0% {{ stroke-dashoffset: 920; }}
      55%, 100% {{ stroke-dashoffset: 0; }}
    }}
    @keyframes corsaPulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.4; }}
    }}
  </style>

  <!-- Outer Cockpit Frame -->
  <rect x="2" y="2" width="876" height="386" rx="18" fill="url(#cockpitBg)" stroke="url(#chassisGrad)" stroke-width="2.5"/>

  <!-- Top Telemetry Header Bar -->
  <rect x="18" y="14" width="844" height="38" rx="10" fill="#0F172A" stroke="#1E293B" stroke-width="1.2"/>
  <polygon points="32,23 44,23 50,33 44,43 32,43 26,33" fill="#FFD400" filter="url(#neonGlow)"/>
  <text x="38" y="36.5" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="9.5" font-weight="900" fill="#0B101D">GT</text>
  <text x="62" y="37" font-family="'Segoe UI', Arial, sans-serif" font-size="13" font-weight="900" letter-spacing="1.6" fill="#FFFFFF">
    CORSA TELEMETRY  <tspan fill="#FFD400">//</tspan>  <tspan fill="#38BDF8">GITHUB PERFORMANCE ANALYTICS</tspan>
  </text>

  <g class="liveDot">
    <rect x="612" y="22" width="114" height="22" rx="11" fill="#22C55E" fill-opacity="0.14" stroke="#22C55E" stroke-width="1.1"/>
    <circle cx="626" cy="33" r="3.8" fill="#22C55E"/>
    <text x="674" y="36.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="800" fill="#86EFAC">LIVE TELEMETRY</text>
  </g>
  <rect x="734" y="22" width="118" height="22" rx="11" fill="#FFD400" fill-opacity="0.14" stroke="#FFD400" stroke-width="1.1"/>
  <text x="793" y="36.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="800" fill="#FFE600">CORSA • M6</text>

  <!-- LEFT PANEL: PRECISION TACHOMETER -->
  <rect x="18" y="62" width="268" height="208" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="152" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="10.5" font-weight="800" letter-spacing="1.4" fill="#FFD400">COMMIT VELOCITY • RPM</text>

  <circle cx="152" cy="168" r="76" fill="#090D16" stroke="#1E293B" stroke-width="4"/>
  <path d="M 98 222 A 76 76 0 1 1 206 222" fill="none" stroke="url(#rpmArc)" stroke-width="6" stroke-linecap="round" filter="url(#neonGlow)"/>
  {''.join(ticks_svg)}

  <!-- Needle placed BEFORE center readout box so numbers stay crisp -->
  <g class="rpmNeedle" filter="url(#neonGlow)">
    <polygon points="152,104 148,172 156,172" fill="#FF1E2D"/>
    <circle cx="152" cy="168" r="7.5" fill="#FFD400" stroke="#FFFFFF" stroke-width="1.4"/>
  </g>

  <rect x="102" y="182" width="100" height="44" rx="8" fill="#0F172A" stroke="#334155" stroke-width="1.2"/>
  <text x="152" y="205" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="22" font-weight="900" fill="#FFFFFF">{m['commits']}</text>
  <text x="152" y="219" text-anchor="middle" font-family="Consolas, monospace" font-size="8.8" font-weight="700" fill="#FFD400">TOTAL COMMITS</text>
  <text x="152" y="258" text-anchor="middle" font-family="Consolas, monospace" font-size="9.5" font-weight="700" fill="#38BDF8">{m['contributions']} CONTRIBUTIONS • REDLINE</text>

  <!-- CENTER PANEL: EXECUTIVE POWERTRAIN KPI METRICS -->
  <rect x="298" y="62" width="284" height="208" rx="14" fill="#0E1525" stroke="#FFD400" stroke-opacity="0.45" stroke-width="1.5"/>
  <text x="440" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="10.5" font-weight="800" letter-spacing="1.4" fill="#FFE600">POWERTRAIN OUTPUT METRICS</text>

  <!-- 4 Precision Telemetry Rows -->
  <g font-family="Consolas, monospace">
    <rect x="314" y="94" width="252" height="32" rx="7" fill="#11192C" stroke="#1E293B" stroke-width="1"/>
    <text x="324" y="107" font-size="9.5" font-weight="700" fill="#94A3B8">TOTAL COMMITS</text>
    <text x="556" y="107" text-anchor="end" font-size="11" font-weight="900" fill="#FFE600">{m['commits']}</text>
    <rect x="324" y="114" width="232" height="5" rx="2.5" fill="#1E293B"/>
    <rect x="324" y="114" width="{commit_w}" height="5" rx="2.5" fill="#FFD400" class="barGrow"/>

    <rect x="314" y="132" width="252" height="32" rx="7" fill="#11192C" stroke="#1E293B" stroke-width="1"/>
    <text x="324" y="145" font-size="9.5" font-weight="700" fill="#94A3B8">ALL-TIME CONTRIBUTIONS</text>
    <text x="556" y="145" text-anchor="end" font-size="11" font-weight="900" fill="#00F0FF">{m['contributions']}</text>
    <rect x="324" y="152" width="232" height="5" rx="2.5" fill="#1E293B"/>
    <rect x="324" y="152" width="{contrib_w}" height="5" rx="2.5" fill="#00F0FF" class="barGrow"/>

    <rect x="314" y="170" width="252" height="32" rx="7" fill="#11192C" stroke="#1E293B" stroke-width="1"/>
    <text x="324" y="183" font-size="9.5" font-weight="700" fill="#94A3B8">PULL REQUESTS MERGED</text>
    <text x="556" y="183" text-anchor="end" font-size="11" font-weight="900" fill="#22C55E">{m['prs']}</text>
    <rect x="324" y="190" width="232" height="5" rx="2.5" fill="#1E293B"/>
    <rect x="324" y="190" width="{pr_w}" height="5" rx="2.5" fill="#22C55E" class="barGrow"/>

    <rect x="314" y="208" width="252" height="32" rx="7" fill="#11192C" stroke="#1E293B" stroke-width="1"/>
    <text x="324" y="221" font-size="9.5" font-weight="700" fill="#94A3B8">PEAK DAILY OUTPUT</text>
    <text x="556" y="221" text-anchor="end" font-size="11" font-weight="900" fill="#FB7185">{m['peak_day']} / DAY</text>
    <rect x="324" y="228" width="232" height="5" rx="2.5" fill="#1E293B"/>
    <rect x="324" y="228" width="{peak_w}" height="5" rx="2.5" fill="#FF1E2D" class="barGrow"/>
  </g>

  <text x="440" y="258" text-anchor="middle" font-family="Consolas, monospace" font-size="9.3" font-weight="700" fill="#E2E8F0">
    ANGULAR • NODE.JS • SPRING • PHP • JAVA • MVC
  </text>

  <!-- RIGHT PANEL: GARAGE & REPOSITORY TELEMETRY -->
  <rect x="594" y="62" width="268" height="208" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="728" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="10.5" font-weight="800" letter-spacing="1.4" fill="#00F0FF">GARAGE &amp; REPO TELEMETRY</text>

  <g class="ringPulse">
    <circle cx="728" cy="126" r="34" fill="#090D16" stroke="#1E293B" stroke-width="5"/>
    <circle cx="728" cy="126" r="34" fill="none" stroke="url(#dynoLine)" stroke-width="5" stroke-dasharray="182 214" stroke-linecap="round" filter="url(#neonGlow)"/>
  </g>
  <text x="728" y="128" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="20" font-weight="900" fill="#FFFFFF">{total_repos}</text>
  <text x="728" y="142" text-anchor="middle" font-family="Consolas, monospace" font-size="8.2" font-weight="700" fill="#38BDF8">TOTAL REPOS</text>

  <g font-family="Consolas, monospace" font-size="10" font-weight="700">
    <text x="614" y="182" fill="#94A3B8">OWN / COLLAB</text>
    <text x="842" y="182" text-anchor="end" fill="#FFFFFF">{m['own_repos']} OWN • {m['collab_repos']} TEAM</text>
    <line x1="614" y1="189" x2="842" y2="189" stroke="#1E293B" stroke-width="1"/>

    <text x="614" y="205" fill="#94A3B8">VISIBILITY</text>
    <text x="842" y="205" text-anchor="end" fill="#00F0FF">{m['public_repos']} PUB • {m['private_repos']} PRIV</text>
    <line x1="614" y1="212" x2="842" y2="212" stroke="#1E293B" stroke-width="1"/>

    <text x="614" y="228" fill="#94A3B8">CONTRIBUTED TO</text>
    <text x="842" y="228" text-anchor="end" fill="#22C55E">{m['contributed_to']} REPOS</text>
    <line x1="614" y1="235" x2="842" y2="235" stroke="#1E293B" stroke-width="1"/>

    <text x="614" y="253" fill="#94A3B8">FOLLOWERS / STARS</text>
    <text x="842" y="253" text-anchor="end" fill="#FFE600">{m['followers']} FOL • {m['stars']} ★</text>
  </g>

  <!-- BOTTOM PANEL: 12-MONTH PERFORMANCE DYNO CURVE -->
  <rect x="18" y="280" width="844" height="96" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="36" y="299" font-family="Consolas, monospace" font-size="10.5" font-weight="800" letter-spacing="1.2" fill="#FFD400">
    12-MONTH PERFORMANCE DYNO CURVE
  </text>
  <text x="842" y="299" text-anchor="end" font-family="Consolas, monospace" font-size="10.5" font-weight="800" fill="#00F0FF">
    PEAK MONTH: {peak_month} CONTRIB • TELEMETRY NOMINAL
  </text>

  <line x1="48" y1="352" x2="832" y2="352" stroke="#334155" stroke-width="1"/>
  <line x1="48" y1="330" x2="832" y2="330" stroke="#1E293B" stroke-width="1" stroke-dasharray="4 4"/>
  <line x1="48" y1="308" x2="832" y2="308" stroke="#1E293B" stroke-width="1" stroke-dasharray="4 4"/>

  <path d="{area_d}" fill="url(#dynoFill)"/>
  <path d="{line_d}" fill="none" stroke="url(#dynoLine)" stroke-width="3" stroke-linecap="round" filter="url(#neonGlow)" class="dynoAnim"/>
  {''.join(dyno_nodes)}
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
