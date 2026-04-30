# Job Scanner – Setup Guide
## Autonomous weekly job monitoring for Jack Ryan

---

## What this system does

Every Monday at 7am AEST, this system automatically:

1. Searches 18 pre-configured job queries across SEEK and LinkedIn
2. Uses Claude AI to score each listing against your profile (0–10)
3. Filters to only Strong Fits (8–10) and Good Fits (6–7)
4. Generates an executive summary of this week's market
5. Emails you a beautifully formatted digest with direct apply links

**Cost:** ~$0.10–0.30 per weekly run in Claude API credits. GitHub Actions is free.

---

## Setup — 4 steps, ~20 minutes

### Step 1: Get your API keys

**Anthropic API key** (for Claude)
1. Go to https://console.anthropic.com
2. Sign in → API Keys → Create Key
3. Copy the key (starts with `sk-ant-...`)
4. Add ~$5 credit to your account (lasts months at this usage)

**Gmail App Password** (for sending emails)
1. Go to https://myaccount.google.com/security
2. Enable 2-Factor Authentication if not already on
3. Search "App passwords" → Create one called "Job Scanner"
4. Copy the 16-character password (format: `xxxx xxxx xxxx xxxx`)

> **Why App Password?** Gmail blocks regular passwords for scripts.
> An App Password is a separate credential just for this tool.

---

### Step 2: Create a GitHub repository

1. Go to https://github.com → New repository
2. Name it `job-scanner` (private ✓)
3. Upload all files from this folder, keeping the structure:
   ```
   job-scanner/
   ├── job_scanner/
   │   ├── job_scanner.py
   │   └── config.json
   ├── .github/
   │   └── workflows/
   │       └── weekly_scan.yml
   └── requirements.txt
   ```

---

### Step 3: Add your secrets to GitHub

Never put API keys in the code directly. Instead:

1. In your GitHub repo → Settings → Secrets and variables → Actions
2. Click **New repository secret** and add:

| Secret Name | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your `sk-ant-...` key from Step 1 |
| `EMAIL_PASSWORD` | Your 16-char Gmail App Password from Step 1 |

---

### Step 4: Edit config.json

Open `job_scanner/config.json` and update:

```json
"email": {
  "from_address": "yourname@gmail.com",   ← Your Gmail
  "to_address":   "yourname@gmail.com",   ← Where digest goes
  "smtp_host":    "smtp.gmail.com",
  "smtp_port":    465
}
```

Leave `"anthropic_api_key"` and `"email_password"` as placeholders —
they're loaded from GitHub Secrets automatically.

---

## Test it immediately

Once your repo is set up:

1. Go to your GitHub repo → Actions tab
2. Click **Weekly Job Scanner** → **Run workflow** → **Run workflow**
3. Watch the logs — you should receive an email within 2–3 minutes

---

## Customise your searches

Edit the `"searches"` array in `config.json` to add, remove or modify queries.

Each search entry looks like:
```json
{
  "label":    "What you'll see in the digest",
  "query":    "keywords to search",
  "location": "Sydney",
  "source":   "seek"    ← "seek" or "linkedin"
}
```

**Tips:**
- Use firm names for targeted searches (`"Teneo risk advisory"`)
- Use role types for broad sweeps (`"geopolitical risk manager"`)
- Mix SEEK (Australia) and LinkedIn (international) for full coverage

---

## Schedule

The system runs every **Sunday at 9pm UTC = Monday 7am AEST**.

To change the schedule, edit `.github/workflows/weekly_scan.yml`:
```yaml
- cron: "0 21 * * 0"   # Sunday 9pm UTC
```

Cron format: `minute hour day-of-month month day-of-week`
Use https://crontab.guru to build a custom schedule.

---

## Adjust Claude's scoring

The candidate profile used for scoring is in `job_scanner.py` in the
`CANDIDATE_PROFILE` variable. Update it if your situation changes —
new roles, new target locations, different salary floor, etc.

---

## Alternative: Run locally without GitHub

If you prefer to run it manually on your computer:

```bash
# Install dependencies
pip install requests beautifulsoup4 anthropic

# Set environment variables (Mac/Linux)
export ANTHROPIC_API_KEY="sk-ant-..."
export EMAIL_PASSWORD="your-app-password"

# Run the scanner
python job_scanner/job_scanner.py
```

Use macOS's built-in `launchd` or Windows Task Scheduler for weekly automation.

---

## Troubleshooting

**No email received**
- Check GitHub Actions logs for errors (Actions tab → latest run)
- Verify Gmail App Password is correct (not your regular password)
- Check spam folder

**Claude API errors**
- Verify your API key is correct in GitHub Secrets
- Check you have API credit at console.anthropic.com

**No jobs found**
- LinkedIn and SEEK occasionally block scrapers; try running again
- Broaden search queries in config.json
- The system will still email you with "0 matches" so you know it ran

**Want more jobs?** Add more search entries to config.json.
**Too many irrelevant results?** Raise the score threshold in job_scanner.py
(change `score >= 6` to `score >= 7` in `score_and_filter_jobs`).

---

## Privacy note

Your profile data and job listings are sent to Anthropic's API for scoring.
Anthropic's API does not train on API data by default.
No job listings are stored anywhere — each run is stateless.
