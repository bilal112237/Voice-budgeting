import logging
from flask import Flask, jsonify
from flask_cors import CORS

from config import Config
from routes.transactions import transactions_bp
from routes.reports import reports_bp
from routes.voice import voice_bp
from routes.whatsapp import whatsapp_bp


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.json.ensure_ascii = False

    # Enable CORS for all /api/* routes so Vercel / Live Server frontend can call Flask
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": Config.CORS_ORIGINS,
                "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                "allow_headers": ["Content-Type", "Authorization"],
            }
        },
    )

    # Register modular route blueprints
    app.register_blueprint(transactions_bp, url_prefix="/api")
    app.register_blueprint(reports_bp, url_prefix="/api/reports")
    app.register_blueprint(voice_bp, url_prefix="/api/voice")
    app.register_blueprint(whatsapp_bp, url_prefix="/api/webhook")

    # Health check (useful for local verification and Render deployment)
    @app.route("/api/health", methods=["GET"])
    def health_check():
        missing = Config.get_missing_env_vars()
        return jsonify(
            {
                "status": "ok",
                "environment": Config.FLASK_ENV,
                "cors_origins": Config.CORS_ORIGINS,
                "missing_env_vars": missing,
            }
        ), 200

    # Expose locked categories so frontend dropdowns never drift out of sync
    @app.route("/api/meta/categories", methods=["GET"])
    def get_categories():
        return jsonify(
            {
                "expense": Config.EXPENSE_CATEGORIES,
                "income": Config.INCOME_CATEGORIES,
            }
        ), 200

    # Global JSON error handlers (prevents HTML error pages breaking frontend fetch())
    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "Endpoint not found"}), 404

    @app.errorhandler(405)
    def method_not_allowed(_error):
        return jsonify({"error": "HTTP method not allowed"}), 405

    @app.errorhandler(413)
    def payload_too_large(_error):
        return jsonify({"error": "Audio file exceeds the 16 MB limit"}), 413

    @app.errorhandler(500)
    def internal_error(error):
        logger.exception("Unhandled server error: %s", error)
        return jsonify({"error": "Internal server error"}), 500

    missing = Config.get_missing_env_vars()
    if missing:
        logger.warning("Missing .env keys (expected during initial setup): %s", ", ".join(missing))

    return app


# Module-level app instance for Gunicorn (e.g., `gunicorn app:app` on Render)
app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=Config.PORT, debug=Config.DEBUG)