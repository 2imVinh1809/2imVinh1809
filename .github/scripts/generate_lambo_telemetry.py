#!/usr/bin/env python3
"""Generate the animated Lamborghini V12 Engine Telemetry SVG for GitHub Profile."""

from __future__ import annotations

import datetime as dt
import json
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
    # Real fallback baseline verified from GitHub API
    metrics = {
        "commits": 46,
        "contributions": 52,
        "prs": 2,
        "issues": 0,
        "stars": 0,
        "followers": 1,
        "public_repos": 6,
        "private_repos": 1,
        "contributed_to": 5,
        "peak_day": 8,
        "monthly": [0, 2, 0, 0, 0, 0, 12, 0, 0, 2, 2, 16],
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
          nodes { name isPrivate stargazerCount }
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

    # Last 12 rolling months for dyno curve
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

    # Smooth cubic bezier curve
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

    # 6 V12 paired piston cylinders in center engine bay
    piston_xs = [322, 362, 402, 442, 482, 522]
    # Realistic firing phase delays
    delays = ["0s", "0.22s", "0.44s", "0.11s", "0.33s", "0.55s"]
    pistons_svg = []
    for idx, (px, delay) in enumerate(zip(piston_xs, delays), start=1):
        pistons_svg.append(
            f"""
    <g>
      <!-- Cylinder Bore -->
      <rect x="{px}" y="102" width="28" height="94" rx="5" fill="#090D16" stroke="#334155" stroke-width="1.2"/>
      <!-- Combustion Spark Flash -->
      <ellipse cx="{px + 14}" cy="112" rx="11" ry="6" fill="url(#sparkGrad)" class="spark" style="animation-delay:{delay};"/>
      <!-- Animated Piston & Rod -->
      <g class="piston" style="animation-delay:{delay};">
        <rect x="{px + 11}" y="145" width="6" height="42" rx="2" fill="#64748B"/>
        <rect x="{px + 3}" y="122" width="22" height="24" rx="3" fill="url(#pistonMetal)" stroke="#FFD400" stroke-width="0.9"/>
        <line x1="{px + 5}" y1="128" x2="{px + 23}" y2="128" stroke="#0F172A" stroke-width="1.4"/>
        <line x1="{px + 5}" y1="133" x2="{px + 23}" y2="133" stroke="#0F172A" stroke-width="1.4"/>
        <circle cx="{px + 14}" cy="140" r="3" fill="#FF6B00"/>
      </g>
      <text x="{px + 14}" y="208" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" font-weight="700" fill="#94A3B8">C{idx}</text>
    </g>"""
        )

    dyno_nodes = []
    for idx, ((px, py, val), lbl) in enumerate(zip(pts, m["month_labels"])):
        color = "#FFD400" if val > 0 else "#475569"
        r = "4" if val > 0 else "2.5"
        dyno_nodes.append(
            f'<circle cx="{px}" cy="{py}" r="{r}" fill="{color}" stroke="#0B101D" stroke-width="1.2"/>'
            f'<text x="{px}" y="368" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" font-weight="700" fill="#94A3B8">{lbl}</text>'
        )

    # Tachometer RPM tick marks around cx=152, cy=166, r=74
    import math
    ticks_svg = []
    cx, cy = 152, 168
    for i in range(10):
        # Sweep from 135 deg to 405 deg (270 deg sweep)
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

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="390" viewBox="0 0 880 390" role="img" aria-label="Lamborghini V12 Engine GitHub Telemetry">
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
    <linearGradient id="pistonMetal" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#94A3B8"/>
      <stop offset="50%" stop-color="#F8FAFC"/>
      <stop offset="100%" stop-color="#64748B"/>
    </linearGradient>
    <radialGradient id="sparkGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="45%" stop-color="#FFE600"/>
      <stop offset="100%" stop-color="#FF4500" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="dynoLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00F0FF"/>
      <stop offset="50%" stop-color="#FFE600"/>
      <stop offset="100%" stop-color="#FF1E2D"/>
    </linearGradient>
    <linearGradient id="dynoFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FFD400" stop-opacity="0.38"/>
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
    .piston {{
      animation: pistonStroke 0.68s ease-in-out infinite;
    }}
    .spark {{
      animation: ignitionFlash 0.68s ease-in-out infinite;
    }}
    .rpmNeedle {{
      transform-origin: 152px 168px;
      animation: revNeedle 2.4s ease-in-out infinite;
    }}
    .turboL {{
      transform-origin: 342px 242px;
      animation: spinTurbo 1.1s linear infinite;
    }}
    .turboR {{
      transform-origin: 530px 242px;
      animation: spinTurbo 1.1s linear infinite reverse;
    }}
    .dynoAnim {{
      stroke-dasharray: 920;
      animation: drawDyno 3.4s ease-out infinite;
    }}
    .corsaBlink {{
      animation: corsaPulse 1.4s ease-in-out infinite;
    }}
    .exhaustBar {{
      animation: exhaustPulse 0.45s ease-in-out infinite alternate;
      transform-origin: center;
    }}
    @keyframes pistonStroke {{
      0%, 100% {{ transform: translateY(0px); }}
      50% {{ transform: translateY(24px); }}
    }}
    @keyframes ignitionFlash {{
      0%, 15% {{ opacity: 1; transform: scale(1.15); }}
      40%, 100% {{ opacity: 0.1; transform: scale(0.7); }}
    }}
    @keyframes revNeedle {{
      0%, 100% {{ transform: rotate(88deg); }}
      35% {{ transform: rotate(122deg); }}
      65% {{ transform: rotate(106deg); }}
      85% {{ transform: rotate(128deg); }}
    }}
    @keyframes spinTurbo {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}
    @keyframes drawDyno {{
      0% {{ stroke-dashoffset: 920; }}
      55%, 100% {{ stroke-dashoffset: 0; }}
    }}
    @keyframes corsaPulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.45; }}
    }}
    @keyframes exhaustPulse {{
      0% {{ opacity: 0.55; transform: scaleX(0.85); }}
      100% {{ opacity: 1; transform: scaleX(1.05); }}
    }}
  </style>

  <!-- Outer Cockpit Frame -->
  <rect x="2" y="2" width="876" height="386" rx="18" fill="url(#cockpitBg)" stroke="url(#chassisGrad)" stroke-width="2.5"/>

  <!-- Top Telemetry Header Bar -->
  <rect x="18" y="14" width="844" height="38" rx="10" fill="#0F172A" stroke="#1E293B" stroke-width="1.2"/>
  <polygon points="32,23 44,23 50,33 44,43 32,43 26,33" fill="#FFD400" filter="url(#neonGlow)"/>
  <text x="38" y="36.5" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="10" font-weight="900" fill="#0B101D">V12</text>
  <text x="62" y="37" font-family="'Segoe UI', Arial, sans-serif" font-size="13.5" font-weight="900" letter-spacing="1.8" fill="#FFFFFF">
    LAMBORGHINI V12 TELEMETRY  <tspan fill="#FFD400">//</tspan>  <tspan fill="#38BDF8">GITHUB ENGINE ANALYTICS</tspan>
  </text>

  <g class="corsaBlink">
    <rect x="606" y="22" width="114" height="22" rx="11" fill="#FFD400" fill-opacity="0.16" stroke="#FFD400" stroke-width="1.2"/>
    <circle cx="620" cy="33" r="4" fill="#22C55E"/>
    <text x="668" y="36.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10.5" font-weight="800" fill="#FFE600">CORSA MODE</text>
  </g>
  <rect x="728" y="22" width="124" height="22" rx="11" fill="#FF1E2D" fill-opacity="0.18" stroke="#FF1E2D" stroke-width="1.2"/>
  <text x="790" y="36.5" text-anchor="middle" font-family="Consolas, monospace" font-size="10.5" font-weight="800" fill="#FCA5A5">GEAR M6 • 8500</text>

  <!-- LEFT PANEL: TACHOMETER -->
  <rect x="18" y="62" width="268" height="208" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="152" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="11" font-weight="800" letter-spacing="1.5" fill="#FFD400">ENGINE RPM • COMMITS</text>

  <!-- Outer Gauge Ring -->
  <circle cx="152" cy="168" r="76" fill="#090D16" stroke="#1E293B" stroke-width="4"/>
  <path d="M 98 222 A 76 76 0 1 1 206 222" fill="none" stroke="url(#rpmArc)" stroke-width="6" stroke-linecap="round" filter="url(#neonGlow)"/>
  {''.join(ticks_svg)}

  <!-- Animated Revving Needle -->
  <g class="rpmNeedle" filter="url(#neonGlow)">
    <polygon points="152,102 148,172 156,172" fill="#FF1E2D"/>
    <circle cx="152" cy="168" r="8" fill="#FFD400" stroke="#FFFFFF" stroke-width="1.5"/>
  </g>

  <!-- Center Tachometer Digital Readout -->
  <rect x="104" y="182" width="96" height="44" rx="8" fill="#0F172A" stroke="#334155" stroke-width="1.2"/>
  <text x="152" y="206" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="22" font-weight="900" fill="#FFFFFF">{m['commits']}</text>
  <text x="152" y="220" text-anchor="middle" font-family="Consolas, monospace" font-size="9" font-weight="700" fill="#FFD400">COMMITS ({m['contributions']} CONTRIB)</text>
  <text x="152" y="258" text-anchor="middle" font-family="Consolas, monospace" font-size="10" font-weight="700" fill="#38BDF8">x1000 RPM • REDLINE READY</text>

  <!-- CENTER PANEL: ANIMATED V12 ENGINE BLOCK -->
  <rect x="298" y="62" width="284" height="208" rx="14" fill="#0E1525" stroke="#FFD400" stroke-opacity="0.45" stroke-width="1.5"/>
  <text x="440" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="11" font-weight="800" letter-spacing="1.5" fill="#FFE600">V12 POWERTRAIN FIRING</text>

  <!-- Engine Block Housing -->
  <rect x="312" y="92" width="256" height="122" rx="10" fill="#11192C" stroke="#334155" stroke-width="1.2"/>
  {''.join(pistons_svg)}

  <!-- Twin Spinning Turbos + Exhaust Boost -->
  <g class="turboL">
    <circle cx="342" cy="242" r="16" fill="#090D16" stroke="#00F0FF" stroke-width="2"/>
    <path d="M 342 228 L 345 242 L 342 256 M 328 242 L 342 239 L 356 242 M 332 232 L 344 240 L 352 252 M 352 232 L 340 244 L 332 252" stroke="#38BDF8" stroke-width="1.6" fill="none"/>
    <circle cx="342" cy="242" r="3.5" fill="#FFD400"/>
  </g>

  <g class="turboR">
    <circle cx="530" cy="242" r="16" fill="#090D16" stroke="#00F0FF" stroke-width="2"/>
    <path d="M 530 228 L 533 242 L 530 256 M 516 242 L 530 239 L 544 242 M 520 232 L 532 240 L 540 252 M 540 232 L 528 244 L 520 252" stroke="#38BDF8" stroke-width="1.6" fill="none"/>
    <circle cx="530" cy="242" r="3.5" fill="#FFD400"/>
  </g>

  <rect class="exhaustBar" x="370" y="227" width="132" height="14" rx="7" fill="url(#chassisGrad)" filter="url(#neonGlow)"/>
  <text x="436" y="237.5" text-anchor="middle" font-family="Consolas, monospace" font-size="9" font-weight="900" fill="#090D18">TWIN-TURBO BOOST</text>
  <text x="436" y="256" text-anchor="middle" font-family="Consolas, monospace" font-size="9.5" font-weight="700" fill="#E2E8F0">ANGULAR • NODE • SPRING • MVC</text>

  <!-- RIGHT PANEL: BOOST & GARAGE TELEMETRY -->
  <rect x="594" y="62" width="268" height="208" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="728" y="82" text-anchor="middle" font-family="Consolas, monospace" font-size="11" font-weight="800" letter-spacing="1.5" fill="#00F0FF">GARAGE &amp; BOOST SPECS</text>

  <!-- Boost Ring -->
  <circle cx="728" cy="126" r="34" fill="#090D16" stroke="#1E293B" stroke-width="5"/>
  <circle cx="728" cy="126" r="34" fill="none" stroke="url(#dynoLine)" stroke-width="5" stroke-dasharray="178 214" stroke-linecap="round" filter="url(#neonGlow)"/>
  <text x="728" y="128" text-anchor="middle" font-family="'Segoe UI', Arial, sans-serif" font-size="20" font-weight="900" fill="#FFFFFF">{total_repos}</text>
  <text x="728" y="142" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" font-weight="700" fill="#38BDF8">TOTAL REPOS</text>

  <!-- Telemetry Spec Bars -->
  <g font-family="Consolas, monospace" font-size="10.5" font-weight="700">
    <text x="614" y="182" fill="#94A3B8">PUBLIC / PRIVATE</text>
    <text x="842" y="182" text-anchor="end" fill="#FFFFFF">{m['public_repos']} PUB / {m['private_repos']} PRIV</text>
    <rect x="614" y="187" width="228" height="6" rx="3" fill="#1E293B"/>
    <rect x="614" y="187" width="186" height="6" rx="3" fill="#00F0FF"/>

    <text x="614" y="208" fill="#94A3B8">PULL REQUESTS</text>
    <text x="842" y="208" text-anchor="end" fill="#FFE600">{m['prs']}</text>
    <rect x="614" y="213" width="228" height="6" rx="3" fill="#1E293B"/>
    <rect x="614" y="213" width="136" height="6" rx="3" fill="#FFD400"/>

    <text x="614" y="234" fill="#94A3B8">REPOS CONTRIBUTED</text>
    <text x="842" y="234" text-anchor="end" fill="#22C55E">{m['contributed_to']}</text>
    <rect x="614" y="239" width="228" height="6" rx="3" fill="#1E293B"/>
    <rect x="614" y="239" width="198" height="6" rx="3" fill="#22C55E"/>

    <text x="614" y="259" fill="#94A3B8">FOLLOWERS / STARS</text>
    <text x="842" y="259" text-anchor="end" fill="#F472B6">{m['followers']} FOL • {m['stars']} ★</text>
  </g>

  <!-- BOTTOM PANEL: DYNO HORSEPOWER CURVE -->
  <rect x="18" y="280" width="844" height="96" rx="14" fill="#0E1525" stroke="#1E293B" stroke-width="1.4"/>
  <text x="36" y="299" font-family="Consolas, monospace" font-size="10.5" font-weight="800" letter-spacing="1.2" fill="#FFD400">
    DYNO TORQUE CURVE • 12-MONTH CONTRIBUTION OUTPUT
  </text>
  <text x="842" y="299" text-anchor="end" font-family="Consolas, monospace" font-size="10.5" font-weight="800" fill="#00F0FF">
    PEAK DAY: {m['peak_day']} COMMITS • THROTTLE 100%
  </text>

  <!-- Dyno Grid Baseline -->
  <line x1="48" y1="352" x2="832" y2="352" stroke="#334155" stroke-width="1"/>
  <line x1="48" y1="330" x2="832" y2="330" stroke="#1E293B" stroke-width="1" stroke-dasharray="4 4"/>
  <line x1="48" y1="308" x2="832" y2="308" stroke="#1E293B" stroke-width="1" stroke-dasharray="4 4"/>

  <!-- Dyno Area & Animated Power Line -->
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
