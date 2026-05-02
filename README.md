# 🏷️ UK Resale Arbitrage Analysis System

A production-grade Python system that identifies profitable buy-low/sell-high opportunities across UK marketplaces by comparing asking prices against eBay sold-listing data.

---

## Features

| Feature | Detail |
|---|---|
| **Multi-source search** | eBay (API), Gumtree, Vinted, Facebook Marketplace |
| **Market value estimation** | Queries eBay sold listings; IQR outlier removal; confidence & liquidity scoring |
| **Full cost model** | eBay fees (13%), payment fees (2.9%), shipping by category, HMRC mileage |
| **Deal scoring** | Weighted 0–100 composite score (profit, ROI, liquidity, risk, confidence) |
| **Risk analysis** | Suspicious keyword detection, price anomalies, seller credibility checks |
| **Geocoding** | UK postcode → lat/long via postcodes.io; Haversine distance filtering |
| **Alerts** | Email (SMTP) and Telegram bot notifications for high-scoring deals |
| **Web dashboard** | Bootstrap 5 Flask UI with sortable results table |
| **CLI interface** | Colorised table output with argparse subcommands |
| **Caching** | 24-hour file-based JSON cache for market estimates |
| **Rate limiting** | Token-bucket rate limiter for polite scraping |

---

## Requirements

- Python 3.10+
- Internet connection (eBay API or scraping targets must be reachable)

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/SQWRKS/Resale-arbitrage.git
cd Resale-arbitrage

# 2. Create and activate a virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate        # Linux / macOS
.venv\Scripts\activate           # Windows

# 3. Install dependencies
pip install -r requirements.txt
```

---

## Configuration

Edit `config.yaml` before running:

```yaml
ebay:
  app_id: "YOUR_EBAY_APP_ID"   # Required for live eBay data
  cert_id: ""                   # Required for sold-listing Browse API

search:
  max_budget: 500
  min_roi: 20
  max_distance: 25
  postcode: "SW1A 1AA"

costs:
  ebay_fee_percent: 13.0
  payment_fee_percent: 2.9
  travel_cost_per_mile: 0.30

alerts:
  deal_score_threshold: 70
  email:
    enabled: false
    # ... SMTP settings
  telegram:
    enabled: false
    # ... bot token and chat ID
```

> **Note:** The system works without an eBay API key — it uses realistic mock data so you can explore the full pipeline immediately.

---

## eBay API Setup

1. Register at <https://developer.ebay.com>
2. Create a new application (Production environment)
3. Copy your **App ID** (Client ID) into `config.yaml` under `ebay.app_id`
4. For sold-listing data (Browse API), also add your **Cert ID** under `ebay.cert_id`

Without an API key, the system returns mock sold-listing data for all market-value estimates.

---

## CLI Usage

### Search for deals

```bash
# Basic search
python main.py search "iPhone 13"

# Full options
python main.py search "iPhone 13" \
  --budget 300 \
  --min-roi 20 \
  --postcode SW1A1AA \
  --max-distance 50 \
  --top 10

# LEGO arbitrage
python main.py search "LEGO Star Wars" --budget 80 --min-roi 30

# Clothing
python main.py search "North Face jacket" --budget 50 --min-roi 40 --max-distance 30
```

**Search options:**

| Flag | Default | Description |
|---|---|---|
| `--budget`, `-b` | 500 | Max purchase price (£) |
| `--min-roi`, `-r` | 20 | Minimum ROI % to include |
| `--postcode`, `-p` | SW1A 1AA | Your postcode |
| `--max-distance`, `-d` | 25 | Max collection distance (miles) |
| `--top`, `-n` | 20 | Number of results to display |
| `--log-level` | INFO | Logging verbosity |

### Start the web dashboard

```bash
python main.py web
# → Dashboard at http://localhost:5000/

python main.py web --port 8080 --debug
```

---

## Web Dashboard

Visit `http://localhost:5000/` after starting with `python main.py web`.

- **Search form** — enter keywords, budget, ROI threshold, postcode, max distance
- **Results table** — sortable columns, colour-coded recommendations
- **JSON API** — `GET /api/search?keywords=iPhone+13&max_budget=300`

---

## Architecture Overview

```
main.py                     ← CLI entry point (argparse)
├── connectors/
│   └── ebay_connector.py   ← eBay Finding + Browse APIs
├── scrapers/
│   ├── facebook_scraper.py ← Facebook Marketplace (HTML)
│   ├── gumtree_scraper.py  ← Gumtree UK (HTML)
│   └── vinted_scraper.py   ← Vinted UK (unofficial API)
├── analysis/
│   ├── market_value.py     ← eBay sold-listing statistics
│   ├── cost_model.py       ← Fee & cost calculations
│   ├── profit_calculator.py← Gross/net profit, ROI
│   ├── deal_scorer.py      ← Weighted 0–100 composite score
│   └── risk_analyser.py    ← Risk flags & scoring
├── models/
│   ├── listing.py          ← Normalised Listing dataclass
│   ├── market_estimate.py  ← MarketEstimate dataclass
│   └── deal_analysis.py    ← DealAnalysis result dataclass
├── utils/
│   ├── cache.py            ← File-based JSON cache
│   ├── geocoding.py        ← postcodes.io + Haversine
│   ├── rate_limiter.py     ← Token bucket limiter
│   └── logger.py           ← Logging setup
├── alerts/
│   ├── email_alert.py      ← SMTP email alerts
│   └── telegram_alert.py   ← Telegram Bot API alerts
├── ui/
│   ├── dashboard.py        ← Flask application factory
│   └── templates/
│       ├── index.html      ← Search form (Bootstrap 5)
│       └── results.html    ← Results table (Bootstrap 5)
└── config.yaml             ← Configuration file
```

### Deal Score Weights

| Component | Weight | Notes |
|---|---|---|
| Profit margin | 30% | Net profit as % of resale price; capped at 50% → 100 |
| ROI | 20% | Return on total cost; capped at 100% → 100 |
| Liquidity | 20% | Sales-per-week from eBay data |
| Risk (inverse) | 20% | Lower risk → higher component score |
| Confidence | 10% | Market estimate confidence (sample size) |

### Risk Flags

The risk analyser checks for:
- Price more than 60% below market estimate (possible scam/defect)
- Suspicious keywords: *"quick sale", "urgent", "as seen", "no returns", "broken", "spares"*, etc.
- Very short or missing description
- No listing images
- Seller with no or very few reviews
- Low market data confidence
- Wide market price spread

---

## Alerts Setup

### Email (Gmail)

1. Enable 2-Factor Authentication on your Google account
2. Generate an **App Password** (Google Account → Security → App Passwords)
3. Set `alerts.email.enabled: true` in `config.yaml`
4. Fill in `sender`, `password` (the app password), and `recipient`

### Telegram

1. Message `@BotFather` on Telegram → `/newbot` → copy the token
2. Start a chat with your bot, then visit:
   `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat_id`
3. Set `alerts.telegram.enabled: true` and fill in `bot_token` and `chat_id`

---

## Disclaimer

> **This software is provided for personal research and educational purposes only.**
>
> - Scraping Facebook Marketplace, Gumtree, and Vinted may violate their Terms of Service. Always review each platform's ToS before scraping.
> - Respect `robots.txt` and implement reasonable request delays (already built-in).
> - Market estimates are based on historical eBay sold data and are **not financial advice**.
> - Always independently verify listings and seller legitimacy before making any purchase.
> - The authors accept no liability for financial losses arising from the use of this software.

---

## Contributing

Pull requests are welcome. Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Write tests for new functionality
4. Submit a pull request with a clear description

---

## Licence

MIT — see `LICENSE` for details.
