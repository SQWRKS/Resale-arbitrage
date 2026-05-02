"""
Flask web dashboard for the Resale Arbitrage system.

Routes
------
GET  /              — Search form (index.html)
POST /search        — Run a search and display results (results.html)
GET  /api/search    — JSON API endpoint for programmatic access
"""

from __future__ import annotations

import logging
import sys
import os

# Ensure the project root is on the Python path when running this module directly
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from flask import Flask, jsonify, render_template, request

from utils.logger import setup_logging

logger = logging.getLogger(__name__)


def create_app(config: dict | None = None) -> Flask:
    """
    Application factory — creates and configures the Flask application.

    Parameters
    ----------
    config:
        Full application config dict (loaded from config.yaml).  When
        ``None`` a minimal default configuration is used so the app can
        be started without a config file.

    Returns
    -------
    Flask
        Configured Flask application instance.
    """
    app = Flask(__name__, template_folder="templates")
    app.config["APP_CONFIG"] = config or {}
    app.config["SECRET_KEY"] = os.urandom(24)

    @app.route("/")
    def index():
        """Render the main search form."""
        cfg = app.config["APP_CONFIG"]
        defaults = {
            "keywords": "",
            "max_budget": cfg.get("search", {}).get("max_budget", 500),
            "min_roi": cfg.get("search", {}).get("min_roi", 20),
            "max_distance": cfg.get("search", {}).get("max_distance", 25),
            "postcode": cfg.get("search", {}).get("postcode", "SW1A 1AA"),
        }
        return render_template("index.html", defaults=defaults)

    @app.route("/search", methods=["POST"])
    def search():
        """Run a full arbitrage search and render the results page."""
        keywords = request.form.get("keywords", "").strip()
        try:
            max_budget = float(request.form.get("max_budget", 500))
            min_roi = float(request.form.get("min_roi", 20))
            max_distance = float(request.form.get("max_distance", 25))
        except ValueError:
            max_budget, min_roi, max_distance = 500.0, 20.0, 25.0
        postcode = request.form.get("postcode", "SW1A 1AA").strip()

        if not keywords:
            return render_template(
                "results.html",
                results=[],
                keywords="",
                error="Please enter search keywords.",
                stats={},
            )

        try:
            results, stats = _run_search(
                app.config["APP_CONFIG"],
                keywords=keywords,
                max_budget=max_budget,
                min_roi=min_roi,
                max_distance=max_distance,
                postcode=postcode,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Search pipeline error: %s", exc)
            results, stats = [], {}
            error = f"Search failed: {exc}"
            return render_template(
                "results.html",
                results=results,
                keywords=keywords,
                error=error,
                stats=stats,
            )

        return render_template(
            "results.html",
            results=results,
            keywords=keywords,
            error=None,
            stats=stats,
        )

    @app.route("/api/search")
    def api_search():
        """
        JSON API endpoint.

        Query parameters: keywords, max_budget, min_roi, max_distance, postcode.
        """
        keywords = request.args.get("keywords", "").strip()
        try:
            max_budget = float(request.args.get("max_budget", 500))
            min_roi = float(request.args.get("min_roi", 20))
            max_distance = float(request.args.get("max_distance", 25))
        except ValueError:
            return jsonify({"error": "Invalid numeric parameter"}), 400
        postcode = request.args.get("postcode", "SW1A 1AA").strip()

        if not keywords:
            return jsonify({"error": "keywords parameter is required"}), 400

        try:
            results, stats = _run_search(
                app.config["APP_CONFIG"],
                keywords=keywords,
                max_budget=max_budget,
                min_roi=min_roi,
                max_distance=max_distance,
                postcode=postcode,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("API search error: %s", exc)
            return jsonify({"error": "An internal error occurred. Please try again."}), 500

        return jsonify(
            {
                "keywords": keywords,
                "count": len(results),
                "stats": stats,
                "results": [r.to_dict() for r in results],
            }
        )

    return app


def _run_search(
    config: dict,
    keywords: str,
    max_budget: float,
    min_roi: float,
    max_distance: float,
    postcode: str,
) -> tuple[list, dict]:
    """
    Execute the full arbitrage analysis pipeline.

    Returns a tuple of (list[DealAnalysis], stats_dict).
    """
    # Inline import to avoid circular dependency at module load time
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

    ebay_config = config.get("ebay", {})
    ebay = EbayConnector(ebay_config)
    cache = FileCache()
    estimator = MarketValueEstimator(ebay, cache)
    calc = ProfitCalculator()
    scorer = DealScorer()
    risk = RiskAnalyser()

    # Collect listings from all sources
    all_listings = ebay.search_listings(keywords, max_price=max_budget)

    gumtree = GumtreeScraper()
    all_listings += gumtree.search(keywords, max_price=max_budget)

    vinted = VintedScraper()
    all_listings += vinted.search(keywords, max_price=max_budget)

    if not all_listings:
        return [], {"total": 0, "buy": 0, "consider": 0, "avoid": 0}

    # Get market estimate once for the search term
    market_estimate = estimator.estimate(keywords)

    # Geocode the buyer's origin
    origin_coords = postcode_to_latlong(postcode)

    analyses: list[DealAnalysis] = []
    for listing in all_listings:
        # Distance calculation
        distance = 0.0
        if origin_coords and listing.latitude and listing.longitude:
            distance = haversine_distance(*origin_coords, listing.latitude, listing.longitude)
        elif origin_coords and listing.postcode:
            from utils.geocoding import postcode_to_latlong as p2ll
            coords = p2ll(listing.postcode)
            if coords:
                listing.latitude, listing.longitude = coords
                distance = haversine_distance(*origin_coords, *coords)

        if max_distance > 0 and distance > max_distance and listing.postcode:
            continue

        profit_info = calc.calculate(listing, market_estimate, distance)
        risk_info = risk.analyse(listing, market_estimate)

        if profit_info["roi_percent"] < min_roi:
            continue

        deal_score = scorer.score(listing, market_estimate, profit_info, risk_info)

        risk_level = RiskLevel(risk_info["risk_level"])
        if deal_score >= 70:
            recommendation = Recommendation.BUY
        elif deal_score >= 40:
            recommendation = Recommendation.CONSIDER
        else:
            recommendation = Recommendation.AVOID

        analysis = DealAnalysis(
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
        analyses.append(analysis)

    # Sort by deal_score descending
    analyses.sort(key=lambda a: a.deal_score, reverse=True)

    # Summary stats
    stats = {
        "total": len(analyses),
        "buy": sum(1 for a in analyses if a.recommendation.value == "buy"),
        "consider": sum(1 for a in analyses if a.recommendation.value == "consider"),
        "avoid": sum(1 for a in analyses if a.recommendation.value == "avoid"),
        "best_score": analyses[0].deal_score if analyses else 0,
        "best_roi": max((a.roi_percent for a in analyses), default=0),
    }
    return analyses, stats


def run_dashboard(config: dict | None = None) -> None:
    """Start the Flask development server."""
    cfg = config or {}
    web_cfg = cfg.get("web", {})
    app = create_app(config)
    app.run(
        host=web_cfg.get("host", "0.0.0.0"),
        port=int(web_cfg.get("port", 5000)),
        debug=bool(web_cfg.get("debug", False)),
    )
