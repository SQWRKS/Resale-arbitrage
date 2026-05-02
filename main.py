#!/usr/bin/env python3
"""
Resale Arbitrage — CLI entry point.

Usage examples
--------------
Search for deals::

    python main.py search "iPhone 13" --budget 300 --min-roi 20 \\
        --postcode SW1A1AA --max-distance 50

Start the web dashboard::

    python main.py web
    python main.py web --port 8080 --debug
"""

from __future__ import annotations

import argparse
import sys
import os
from pathlib import Path

# Ensure the project root is always on the path
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import yaml

from utils.logger import setup_logging


def _load_config(config_path: str = "config.yaml") -> dict:
    """Load YAML configuration, returning sensible defaults on failure."""
    path = Path(config_path)
    if not path.exists():
        # Look relative to this file
        path = Path(_ROOT) / config_path
    if path.exists():
        try:
            with path.open("r", encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}
        except yaml.YAMLError as exc:
            print(f"[WARNING] Could not parse config.yaml: {exc}", file=sys.stderr)
    return {}


def _run_search(args: argparse.Namespace, config: dict) -> None:
    """Execute the full analysis pipeline and print a formatted results table."""
    try:
        from colorama import Fore, Style, init as colorama_init
        colorama_init(autoreset=True)
        HAS_COLORAMA = True
    except ImportError:
        HAS_COLORAMA = False

    try:
        from tabulate import tabulate
        HAS_TABULATE = True
    except ImportError:
        HAS_TABULATE = False

    from connectors.ebay_connector import EbayConnector
    from scrapers.gumtree_scraper import GumtreeScraper
    from scrapers.vinted_scraper import VintedScraper
    from analysis.market_value import MarketValueEstimator
    from analysis.profit_calculator import ProfitCalculator
    from analysis.deal_scorer import DealScorer
    from analysis.risk_analyser import RiskAnalyser
    from models.deal_analysis import DealAnalysis, RiskLevel, Recommendation
    from utils.geocoding import postcode_to_latlong, haversine_distance
    from utils.cache import FileCache

    keywords = args.keywords
    max_budget = args.budget
    min_roi = args.min_roi
    max_distance = args.max_distance
    postcode = args.postcode

    print(f"\n🔍 Searching for '{keywords}' (budget £{max_budget}, min ROI {min_roi}%, "
          f"within {max_distance} miles of {postcode})…\n")

    # Build pipeline components
    ebay_cfg = config.get("ebay", {})
    ebay = EbayConnector(ebay_cfg)
    cache = FileCache()
    estimator = MarketValueEstimator(ebay, cache)
    calc = ProfitCalculator()
    scorer = DealScorer()
    risk = RiskAnalyser()

    print("  → Fetching eBay listings…", end=" ", flush=True)
    all_listings = ebay.search_listings(keywords, max_price=max_budget)
    print(f"{len(all_listings)} found")

    print("  → Fetching Gumtree listings…", end=" ", flush=True)
    gumtree = GumtreeScraper()
    gt_listings = gumtree.search(keywords, max_price=max_budget)
    all_listings += gt_listings
    print(f"{len(gt_listings)} found")

    print("  → Fetching Vinted listings…", end=" ", flush=True)
    vinted = VintedScraper()
    vt_listings = vinted.search(keywords, max_price=max_budget)
    all_listings += vt_listings
    print(f"{len(vt_listings)} found")

    if not all_listings:
        print("\n⚠️  No listings found. Check your search term or network connection.")
        return

    print(f"\n  → Estimating market value for '{keywords}'…", end=" ", flush=True)
    market_estimate = estimator.estimate(keywords)
    print(
        f"Est. £{market_estimate.estimated_price:.2f} "
        f"(n={market_estimate.num_sales}, conf={market_estimate.confidence_score:.0%})"
    )

    origin_coords = postcode_to_latlong(postcode) if postcode else None
    if postcode and not origin_coords:
        print(f"  ⚠️  Could not geocode postcode '{postcode}' — distance filtering disabled.")

    print("\n  → Analysing deals…")
    analyses: list[DealAnalysis] = []
    for listing in all_listings:
        distance = 0.0
        if origin_coords and listing.postcode:
            coords = postcode_to_latlong(listing.postcode)
            if coords:
                listing.latitude, listing.longitude = coords
                distance = haversine_distance(*origin_coords, *coords)
        elif origin_coords and listing.latitude and listing.longitude:
            distance = haversine_distance(*origin_coords, listing.latitude, listing.longitude)

        if max_distance > 0 and distance > max_distance and listing.postcode:
            continue

        profit_info = calc.calculate(listing, market_estimate, distance)
        if profit_info["roi_percent"] < min_roi:
            continue

        risk_info = risk.analyse(listing, market_estimate)
        deal_score = scorer.score(listing, market_estimate, profit_info, risk_info)

        risk_level = RiskLevel(risk_info["risk_level"])
        if deal_score >= 70:
            recommendation = Recommendation.BUY
        elif deal_score >= 40:
            recommendation = Recommendation.CONSIDER
        else:
            recommendation = Recommendation.AVOID

        analyses.append(
            DealAnalysis(
                listing=listing,
                market_estimate=market_estimate,
                deal_score=deal_score,
                gross_profit=profit_info["gross_profit"],
                net_profit=profit_info["net_profit"],
                roi_percent=profit_info["roi_percent"],
                total_cost=profit_info["total_cost"],
                purchase_price=profit_info["purchase_price"],
                estimated_resale=profit_info["estimated_resale"],
                confidence=market_estimate.confidence_score,
                risk_level=risk_level,
                recommendation=recommendation,
                risk_flags=risk_info["flags"],
                cost_breakdown=profit_info["cost_breakdown"],
            )
        )

    analyses.sort(key=lambda a: a.deal_score, reverse=True)

    if not analyses:
        print(f"\n  No deals meet the criteria (min ROI {min_roi}%).")
        return

    # ---- Output table ----
    print(f"\n{'='*80}")
    print(f"  RESULTS — {len(analyses)} deal(s) found for '{keywords}'")
    print(f"{'='*80}\n")

    _print_alert_summary(analyses, max_count=args.top)

    if HAS_TABULATE:
        rows = []
        for deal in analyses[: args.top]:
            rec = deal.recommendation.value.upper()
            risk_val = deal.risk_level.value.upper()
            if HAS_COLORAMA:
                if deal.recommendation == Recommendation.BUY:
                    rec = Fore.GREEN + rec + Style.RESET_ALL
                elif deal.recommendation == Recommendation.CONSIDER:
                    rec = Fore.YELLOW + rec + Style.RESET_ALL
                else:
                    rec = Fore.RED + rec + Style.RESET_ALL

            title = deal.listing.title[:45] + ("…" if len(deal.listing.title) > 45 else "")
            rows.append(
                [
                    f"{deal.deal_score:.0f}",
                    title,
                    f"£{deal.listing.price:.2f}",
                    f"£{deal.estimated_resale:.2f}",
                    f"£{deal.net_profit:.2f}",
                    f"{deal.roi_percent:.1f}%",
                    risk_val,
                    rec,
                ]
            )
        headers = ["Score", "Item", "Price", "Est.Resale", "Net Profit", "ROI", "Risk", "Rec."]
        print(tabulate(rows, headers=headers, tablefmt="rounded_outline"))
    else:
        for deal in analyses[: args.top]:
            print(f"  [{deal.deal_score:.0f}] {deal.listing.title[:50]} | "
                  f"£{deal.listing.price:.2f} → £{deal.estimated_resale:.2f} | "
                  f"net £{deal.net_profit:.2f} | ROI {deal.roi_percent:.1f}% | "
                  f"{deal.recommendation.value.upper()}")

    # Alerts
    alert_cfg = config.get("alerts", {})
    threshold = float(alert_cfg.get("deal_score_threshold", 70))
    top_deals = [a for a in analyses if a.deal_score >= threshold]
    if top_deals:
        _send_alerts(top_deals, alert_cfg)


def _print_alert_summary(analyses: list, max_count: int = 10) -> None:
    """Print a brief summary of top deals."""
    buy = sum(1 for a in analyses if a.recommendation.value == "buy")
    consider = sum(1 for a in analyses if a.recommendation.value == "consider")
    avoid = sum(1 for a in analyses if a.recommendation.value == "avoid")
    print(f"  ✅ Buy: {buy}  ⚠️  Consider: {consider}  ❌ Avoid: {avoid}")
    if max_count < len(analyses):
        print(f"  (Showing top {max_count} of {len(analyses)} deals)\n")
    else:
        print()


def _send_alerts(deals: list, alert_cfg: dict) -> None:
    """Fire configured alerts for top-scoring deals."""
    from alerts.email_alert import send_email_alert
    from alerts.telegram_alert import send_telegram_alert

    for deal in deals[:3]:  # Cap at 3 alerts per run
        send_email_alert(deal, alert_cfg.get("email", {}))
        send_telegram_alert(deal, alert_cfg.get("telegram", {}))


def _run_web(args: argparse.Namespace, config: dict) -> None:
    """Start the Flask dashboard."""
    web_cfg = config.get("web", {})
    host = args.host or web_cfg.get("host", "0.0.0.0")
    port = args.port or int(web_cfg.get("port", 5000))
    debug = args.debug or bool(web_cfg.get("debug", False))

    print(f"\n🌐 Starting dashboard at http://{host}:{port}/\n")

    from ui.dashboard import create_app
    app = create_app(config)
    app.run(host=host, port=port, debug=debug)


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the argument parser."""
    parser = argparse.ArgumentParser(
        prog="resale-arbitrage",
        description="UK Resale Arbitrage Analysis System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to config.yaml (default: config.yaml in project root)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- search subcommand ---
    search_parser = subparsers.add_parser("search", help="Search for arbitrage deals")
    search_parser.add_argument("keywords", help="Search keywords (e.g. 'iPhone 13')")
    search_parser.add_argument(
        "--budget", "-b", type=float, default=500.0, help="Max purchase price in GBP (default 500)"
    )
    search_parser.add_argument(
        "--min-roi", "-r", type=float, default=20.0, dest="min_roi",
        help="Minimum ROI %% to include in results (default 20)",
    )
    search_parser.add_argument(
        "--postcode", "-p", default="SW1A 1AA",
        help="Your postcode for distance/travel calculations (default SW1A 1AA)",
    )
    search_parser.add_argument(
        "--max-distance", "-d", type=float, default=25.0, dest="max_distance",
        help="Max collection distance in miles (0 = no limit, default 25)",
    )
    search_parser.add_argument(
        "--top", "-n", type=int, default=20, help="Number of results to display (default 20)"
    )

    # --- web subcommand ---
    web_parser = subparsers.add_parser("web", help="Start the Flask web dashboard")
    web_parser.add_argument("--host", default=None, help="Bind host (default from config)")
    web_parser.add_argument("--port", type=int, default=None, help="Port (default from config)")
    web_parser.add_argument(
        "--debug", action="store_true", help="Enable Flask debug mode"
    )

    return parser


def main() -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    config = _load_config(args.config)
    setup_logging(level=args.log_level)

    if args.command == "search":
        _run_search(args, config)
    elif args.command == "web":
        _run_web(args, config)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
