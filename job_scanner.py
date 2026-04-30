#!/usr/bin/env python3
"""
Job Scanner – Autonomous weekly job monitoring for Jack Ryan
Uses Claude to search, score and summarise new job postings,
then emails a formatted digest.

Requirements: pip install requests beautifulsoup4 anthropic
Schedule:     GitHub Actions (see .github/workflows/weekly_scan.yml)
"""

import json
import os
import re
import smtplib
import time
import urllib.parse
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests
from bs4 import BeautifulSoup

# ─────────────────────────────────────────────
# Load config
# ─────────────────────────────────────────────
with open(os.path.join(os.path.dirname(__file__), "config.json")) as f:
    CONFIG = json.load(f)

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", CONFIG.get("anthropic_api_key", ""))
EMAIL_PASSWORD     = os.environ.get("EMAIL_PASSWORD",     CONFIG.get("email_password", ""))


# ─────────────────────────────────────────────
# Profile context sent to Claude for scoring
# ─────────────────────────────────────────────
CANDIDATE_PROFILE = """
Candidate: Jack Ryan
Current role: National Security & Economic Advisor, Prime Minister & Cabinet (2025–present)
Previous: Assistant Director Capital & International Initiatives, Office of National Intelligence (2024–25);
          Principal Consultant Air Threat Analyst, Downer Professional Services (2023–24);
          Air Intelligence Officer, RAAF (2017–2022, current reservist)
Education: MA Political Philosophy (HD), University of Pompre Fabreu Barcelona;
           BA International Politics & History (Distinction), UNSW;
           Distinguished Military Graduate, ADFA
Clearance: TSPV/TSPA + Compartments
Key skills: All-source intelligence analysis (SIGINT/GEOINT/OSINT), geopolitical risk assessment,
            executive decision support, national security policy, dual-use technology, venture capital
            for emerging technology, Five Eyes stakeholder management, structured analytical techniques

Target roles: Senior Consultant / Manager level in:
  - Geopolitical / threat / risk advisory (Control Risks, Kroll, Teneo, Sibylline)
  - AI & technology policy (Anthropic, Google, Meta, Microsoft)
  - Corporate intelligence functions (banks, airlines, tech firms)
  - National security strategy consulting (McKinsey/BCG Defence, Big 4)
  
Target locations: Sydney, Melbourne, Singapore, London, Canberra, select SE Asia
Target salary: $180,000+ AUD
Deal-breakers: Pure cyber/technical roles, entry-level analyst roles, roles below Senior Consultant
"""


# ─────────────────────────────────────────────
# Job search functions
# ─────────────────────────────────────────────

def build_search_urls() -> list[dict]:
    """Build search URLs from config search terms."""
    urls = []
    base_headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
    }

    for search in CONFIG["searches"]:
        query  = urllib.parse.quote_plus(search["query"])
        source = search.get("source", "linkedin")

        if source == "linkedin":
            url = f"https://www.linkedin.com/jobs/search/?keywords={query}&location={urllib.parse.quote_plus(search.get('location',''))}&f_TPR=r604800&sortBy=DD"
        elif source == "seek":
            url = f"https://www.seek.com.au/jobs?keywords={query}&where={urllib.parse.quote_plus(search.get('location','Australia'))}&daterange=7"
        elif source == "indeed":
            url = f"https://www.indeed.com/jobs?q={query}&l={urllib.parse.quote_plus(search.get('location',''))}&fromage=7&sort=date"
        else:
            continue

        urls.append({"url": url, "label": search["label"], "source": source, "headers": base_headers})

    return urls


def scrape_linkedin_jobs(url: str, headers: dict) -> list[dict]:
    """Scrape job listings from a LinkedIn search URL."""
    jobs = []
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        cards = soup.find_all("div", class_=re.compile(r"job-search-card|base-card"))

        for card in cards[:20]:
            title_el   = card.find("h3") or card.find(class_=re.compile(r"job-title|title"))
            company_el = card.find("h4") or card.find(class_=re.compile(r"company|subtitle"))
            loc_el     = card.find(class_=re.compile(r"location|job-location"))
            link_el    = card.find("a", href=True)
            date_el    = card.find("time") or card.find(class_=re.compile(r"date|listed"))

            if title_el:
                jobs.append({
                    "title":   title_el.get_text(strip=True),
                    "company": company_el.get_text(strip=True) if company_el else "Unknown",
                    "location": loc_el.get_text(strip=True) if loc_el else "",
                    "url":     link_el["href"] if link_el else url,
                    "date":    date_el.get_text(strip=True) if date_el else "This week",
                    "source":  "LinkedIn"
                })
    except Exception as e:
        print(f"  LinkedIn scrape error: {e}")
    return jobs


def scrape_seek_jobs(url: str, headers: dict) -> list[dict]:
    """Scrape job listings from SEEK."""
    jobs = []
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        articles = soup.find_all("article", {"data-automation": re.compile(r"job")})

        for art in articles[:20]:
            title_el   = art.find("a", {"data-automation": "jobTitle"})
            company_el = art.find("a", {"data-automation": "jobCompany"})
            loc_el     = art.find("span", {"data-automation": "jobCardLocation"})
            date_el    = art.find("span", {"data-automation": "jobListingDate"})

            if title_el:
                jobs.append({
                    "title":   title_el.get_text(strip=True),
                    "company": company_el.get_text(strip=True) if company_el else "Unknown",
                    "location": loc_el.get_text(strip=True) if loc_el else "Australia",
                    "url":     "https://www.seek.com.au" + title_el.get("href", ""),
                    "date":    date_el.get_text(strip=True) if date_el else "This week",
                    "source":  "SEEK"
                })
    except Exception as e:
        print(f"  SEEK scrape error: {e}")
    return jobs


def fetch_all_raw_jobs() -> list[dict]:
    """Fetch raw job listings from all configured sources."""
    all_jobs = []
    urls = build_search_urls()

    for item in urls:
        print(f"  Searching: {item['label']} ({item['source']})…")
        time.sleep(2)  # polite delay

        if item["source"] == "linkedin":
            jobs = scrape_linkedin_jobs(item["url"], item["headers"])
        elif item["source"] == "seek":
            jobs = scrape_seek_jobs(item["url"], item["headers"])
        else:
            jobs = []

        for job in jobs:
            job["search_label"] = item["label"]

        all_jobs.extend(jobs)
        print(f"    Found {len(jobs)} listings")

    # Deduplicate by title + company
    seen = set()
    unique = []
    for job in all_jobs:
        key = (job["title"].lower()[:60], job["company"].lower()[:40])
        if key not in seen:
            seen.add(key)
            unique.append(job)

    print(f"\n  Total unique listings: {len(unique)}")
    return unique


# ─────────────────────────────────────────────
# Claude scoring and summarisation
# ─────────────────────────────────────────────

def call_claude(prompt: str, max_tokens: int = 2000) -> str:
    """Call the Claude API and return the text response."""
    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        },
        json={
            "model": "claude-sonnet-4-20250514",
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]
        },
        timeout=60
    )
    data = response.json()
    if "content" in data and data["content"]:
        return data["content"][0].get("text", "")
    raise ValueError(f"Claude API error: {data}")


def score_and_filter_jobs(raw_jobs: list[dict]) -> list[dict]:
    """Use Claude to score each job against the candidate profile and filter to best matches."""
    if not raw_jobs:
        return []

    # Batch jobs into groups of 10 to avoid token limits
    scored = []
    batch_size = 10

    for i in range(0, len(raw_jobs), batch_size):
        batch = raw_jobs[i:i+batch_size]
        batch_text = "\n".join([
            f"{idx+1}. Title: {j['title']} | Company: {j['company']} | Location: {j['location']} | Source: {j['source']}"
            for idx, j in enumerate(batch)
        ])

        prompt = f"""You are a career advisor helping Jack Ryan find the best job matches.

CANDIDATE PROFILE:
{CANDIDATE_PROFILE}

JOB LISTINGS TO EVALUATE:
{batch_text}

For each job, respond with a JSON array. Each object must have:
- "index": the job number (1-based)
- "score": integer 1-10 (10 = perfect fit, 1 = totally wrong)
- "verdict": one of "STRONG FIT", "GOOD FIT", "WEAK FIT", "SKIP"
- "reason": one sentence explaining the score
- "estimated_salary_aud": your best estimate as a string like "$180k–$230k" or "Unknown"

Only include STRONG FIT and GOOD FIT jobs (score >= 6) in your response.
Respond ONLY with a valid JSON array, no other text."""

        try:
            result = call_claude(prompt, max_tokens=1500)
            # Strip any markdown fences
            result = re.sub(r"```json|```", "", result).strip()
            ratings = json.loads(result)

            for rating in ratings:
                idx = rating["index"] - 1
                if idx < len(batch):
                    job = batch[idx].copy()
                    job.update({
                        "score":           rating.get("score", 0),
                        "verdict":         rating.get("verdict", "SKIP"),
                        "reason":          rating.get("reason", ""),
                        "salary_estimate": rating.get("estimated_salary_aud", "Unknown")
                    })
                    scored.append(job)

            time.sleep(1)

        except Exception as e:
            print(f"  Scoring error for batch {i//batch_size + 1}: {e}")

    # Sort by score descending, keep top 20
    scored.sort(key=lambda x: x.get("score", 0), reverse=True)
    return scored[:20]


def generate_digest_summary(top_jobs: list[dict]) -> str:
    """Use Claude to write a brief executive summary of this week's findings."""
    if not top_jobs:
        return "No strong matches found this week."

    jobs_text = "\n".join([
        f"- {j['title']} at {j['company']} ({j['location']}) — Score: {j['score']}/10 — {j['reason']}"
        for j in top_jobs[:10]
    ])

    prompt = f"""You are a career advisor writing a brief weekly summary for Jack Ryan.

Jack is a senior Australian national security and intelligence professional looking to move into 
risk advisory, strategic consulting, and AI/tech policy in the private sector.
Target salary: $180k+ AUD. Target level: Senior Consultant / Manager.

This week's top job matches:
{jobs_text}

Write a short (3-4 sentence) executive summary of this week's job market findings.
Note any interesting trends, standout opportunities, or strategic observations.
Be direct and useful — no fluff. Write in second person ("This week you have...").
"""
    try:
        return call_claude(prompt, max_tokens=300)
    except Exception:
        return f"Found {len(top_jobs)} matching roles this week across your target sectors."


# ─────────────────────────────────────────────
# Email generation
# ─────────────────────────────────────────────

VERDICT_COLORS = {
    "STRONG FIT": "#1a3a2a",
    "GOOD FIT":   "#2a4a60",
}

VERDICT_BADGE_COLORS = {
    "STRONG FIT": "#2d7a5f",
    "GOOD FIT":   "#2a5f8a",
}


def build_email_html(top_jobs: list[dict], summary: str, run_date: str) -> str:
    """Build the HTML email digest."""

    strong = [j for j in top_jobs if j.get("verdict") == "STRONG FIT"]
    good   = [j for j in top_jobs if j.get("verdict") == "GOOD FIT"]

    def job_card(job: dict) -> str:
        badge_color = VERDICT_BADGE_COLORS.get(job.get("verdict", "GOOD FIT"), "#555")
        score_bar_width = job.get("score", 5) * 10
        return f"""
        <div style="background:#ffffff; border:1px solid #e0ddd5; border-radius:6px;
                    margin-bottom:16px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,0.06);">
          <div style="background:{badge_color}; padding:10px 18px; display:flex; justify-content:space-between; align-items:center;">
            <span style="color:#ffffff; font-size:10px; font-weight:700; letter-spacing:2px; text-transform:uppercase;">
              {job.get('verdict','GOOD FIT')}
            </span>
            <span style="color:rgba(255,255,255,0.8); font-size:11px; font-family:monospace;">
              {job.get('score',0)}/10 match
            </span>
          </div>
          <div style="padding:16px 18px;">
            <div style="font-size:15px; font-weight:700; color:#1a1a16; margin-bottom:4px; line-height:1.3;">
              {job.get('title','Role')}
            </div>
            <div style="font-size:13px; color:#555; margin-bottom:8px;">
              {job.get('company','Company')} &nbsp;·&nbsp; {job.get('location','')}
            </div>
            <div style="background:#f0ede6; border-radius:3px; height:4px; margin-bottom:10px;">
              <div style="background:{badge_color}; border-radius:3px; height:4px; width:{score_bar_width}%;"></div>
            </div>
            <div style="font-size:12.5px; color:#4a4a40; line-height:1.5; margin-bottom:10px;">
              {job.get('reason','')}
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
              <div style="font-size:11.5px; color:#2d7a5f; font-weight:600;">
                💰 {job.get('salary_estimate','Unknown')} AUD
              </div>
              <div style="font-size:10.5px; color:#888;">
                via {job.get('source','Web')} &nbsp;·&nbsp; {job.get('search_label','')}
              </div>
            </div>
            <div style="margin-top:12px;">
              <a href="{job.get('url','#')}"
                 style="display:inline-block; background:#1a3a2a; color:#ffffff; text-decoration:none;
                        padding:8px 16px; border-radius:4px; font-size:11.5px; font-weight:600; letter-spacing:0.5px;">
                View Role →
              </a>
            </div>
          </div>
        </div>"""

    strong_cards = "".join(job_card(j) for j in strong) if strong else \
        "<p style='color:#888; font-style:italic; padding:12px 0;'>No strong fits found this week.</p>"
    good_cards   = "".join(job_card(j) for j in good)   if good   else \
        "<p style='color:#888; font-style:italic; padding:12px 0;'>No good fits found this week.</p>"

    next_run = (datetime.now() + timedelta(days=7)).strftime("%-d %B %Y")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Weekly Job Digest – {run_date}</title>
</head>
<body style="margin:0; padding:0; background:#f0ede6; font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;">

<!-- Wrapper -->
<div style="max-width:640px; margin:32px auto; background:#f5f2eb; border-radius:8px; overflow:hidden;
            box-shadow:0 4px 20px rgba(0,0,0,0.1);">

  <!-- Header -->
  <div style="background:#1a3a2a; padding:32px 36px;">
    <div style="font-size:10px; font-weight:700; letter-spacing:3px; text-transform:uppercase;
                color:rgba(255,255,255,0.5); margin-bottom:10px;">
      Autonomous Job Monitor · Weekly Digest
    </div>
    <div style="font-size:26px; font-weight:700; color:#ffffff; line-height:1.2; margin-bottom:6px;">
      Your Job Digest
    </div>
    <div style="font-size:13px; color:rgba(255,255,255,0.6);">{run_date}</div>
  </div>

  <!-- Summary band -->
  <div style="background:#2d5a40; padding:20px 36px;">
    <div style="font-size:13.5px; color:rgba(255,255,255,0.9); line-height:1.7;">
      {summary}
    </div>
  </div>

  <!-- Stats bar -->
  <div style="background:#ffffff; border-bottom:1px solid #e0ddd5; padding:16px 36px;
              display:flex; gap:32px;">
    <div style="text-align:center;">
      <div style="font-size:22px; font-weight:700; color:#1a3a2a;">{len(strong)}</div>
      <div style="font-size:10px; color:#888; letter-spacing:1px; text-transform:uppercase;">Strong Fits</div>
    </div>
    <div style="text-align:center;">
      <div style="font-size:22px; font-weight:700; color:#2a5f8a;">{len(good)}</div>
      <div style="font-size:10px; color:#888; letter-spacing:1px; text-transform:uppercase;">Good Fits</div>
    </div>
    <div style="text-align:center;">
      <div style="font-size:22px; font-weight:700; color:#555;">{len(strong)+len(good)}</div>
      <div style="font-size:10px; color:#888; letter-spacing:1px; text-transform:uppercase;">Total Matches</div>
    </div>
    <div style="text-align:center; margin-left:auto;">
      <div style="font-size:13px; font-weight:600; color:#555;">{next_run}</div>
      <div style="font-size:10px; color:#888; letter-spacing:1px; text-transform:uppercase;">Next Scan</div>
    </div>
  </div>

  <!-- Body -->
  <div style="padding:28px 36px;">

    <!-- Strong fits -->
    <div style="font-size:10px; font-weight:700; letter-spacing:2.5px; text-transform:uppercase;
                color:#2d7a5f; margin-bottom:16px; padding-bottom:8px;
                border-bottom:2px solid #2d7a5f;">
      ★ Strong Fits — Apply This Week
    </div>
    {strong_cards}

    <!-- Good fits -->
    <div style="font-size:10px; font-weight:700; letter-spacing:2.5px; text-transform:uppercase;
                color:#2a5f8a; margin-bottom:16px; margin-top:28px; padding-bottom:8px;
                border-bottom:2px solid #2a5f8a;">
      Good Fits — Worth Reviewing
    </div>
    {good_cards}

  </div>

  <!-- Footer -->
  <div style="background:#2a2a24; padding:20px 36px;">
    <div style="font-size:11px; color:rgba(255,255,255,0.4); line-height:1.7;">
      This digest was generated automatically using Claude AI and web search.<br>
      Searches ran across LinkedIn, SEEK, and company career pages.<br>
      Targeting: Senior Consultant / Manager · $180k+ AUD · Sydney / Melbourne / Singapore / London
    </div>
  </div>

</div>
</body>
</html>"""


def send_email(html_body: str, subject: str):
    """Send the digest email via SMTP."""
    cfg = CONFIG["email"]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = cfg["from_address"]
    msg["To"]      = cfg["to_address"]
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL(cfg["smtp_host"], cfg.get("smtp_port", 465)) as server:
        server.login(cfg["from_address"], EMAIL_PASSWORD)
        server.sendmail(cfg["from_address"], cfg["to_address"], msg.as_string())

    print(f"  Email sent to {cfg['to_address']}")


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

def main():
    run_date = datetime.now().strftime("%-d %B %Y")
    print(f"\n{'='*55}")
    print(f"  Job Scanner — {run_date}")
    print(f"{'='*55}\n")

    # 1. Fetch raw jobs
    print("[ 1/4 ] Fetching job listings…")
    raw_jobs = fetch_all_raw_jobs()

    if not raw_jobs:
        print("  No jobs found. Check network or search config.")
        return

    # 2. Score with Claude
    print(f"\n[ 2/4 ] Scoring {len(raw_jobs)} listings with Claude…")
    top_jobs = score_and_filter_jobs(raw_jobs)
    print(f"  {len(top_jobs)} matches found (score ≥ 6)")

    # 3. Generate summary
    print("\n[ 3/4 ] Generating executive summary…")
    summary = generate_digest_summary(top_jobs)
    print(f"  Summary: {summary[:80]}…")

    # 4. Send email
    print("\n[ 4/4 ] Sending email digest…")
    html  = build_email_html(top_jobs, summary, run_date)
    subj  = f"🔍 Weekly Job Digest — {len(top_jobs)} matches · {run_date}"
    send_email(html, subj)

    print(f"\n✓ Done. {len(top_jobs)} matches delivered.\n")


if __name__ == "__main__":
    main()
