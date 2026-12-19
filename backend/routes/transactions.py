import math
import uuid
from datetime import date

from flask import Blueprint, g, jsonify, request

from config import Config
from services.supabase_client import (
    delete_transaction_for_user,
    get_profile_for_user,
    get_transaction_by_id,
    list_transactions_for_user,
    require_auth,
    save_transaction_for_user,
    update_transaction_for_user,
    update_whatsapp_number,
)

transactions_bp = Blueprint("transactions", __name__)

_DEFAULT_EXPENSE = [
    "Food & Drinks",
    "Transport & Fuel",
    "Bills & Utilities",
    "Groceries",
    "Shopping",
    "Health",
    "Education",
    "Entertainment",
    "Other Expense",
]
_DEFAULT_INCOME = [
    "Salary",
    "Freelance",
    "Allowance",
    "Business",
    "Other Income",
]

ALLOWED_CATEGORIES = {
    "expense": set(getattr(Config, "EXPENSE_CATEGORIES", _DEFAULT_EXPENSE)),
    "income": set(getattr(Config, "INCOME_CATEGORIES", _DEFAULT_INCOME)),
}
ALLOWED_CLIENT_SOURCES = {"web", "manual"}


def _is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _validate_amount(raw_amount) -> float:
    try:
        amount = float(raw_amount)
    except (TypeError, ValueError):
        raise ValueError("amount must be a valid number.")
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be greater than 0.")
    return round(amount, 2)


def _validate_date(raw_date: str) -> str:
    try:
        return date.fromisoformat(str(raw_date).strip()).isoformat()
    except ValueError:
        raise ValueError("transaction_date must be in YYYY-MM-DD format.")


def _validate_confidence(raw_conf):
    if raw_conf is None or raw_conf == "":
        return None
    try:
        conf = float(raw_conf)
    except (TypeError, ValueError):
        raise ValueError("confidence must be a number between 0 and 1.")
    if not math.isfinite(conf) or not (0.0 <= conf <= 1.0):
        raise ValueError("confidence must be between 0 and 1.")
    return round(conf, 3)


@transactions_bp.route("/transactions", methods=["GET"])
@require_auth
def get_transactions():
    month = request.args.get("month", "").strip() or None
    tx_type = request.args.get("type", "").strip().lower() or None

    if tx_type and tx_type not in ALLOWED_CATEGORIES:
        return jsonify({"error": "type must be 'expense' or 'income'."}), 400

    try:
        rows = list_transactions_for_user(g.user_id, month=month, tx_type=tx_type)
        return jsonify({"transactions": rows}), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "Failed to fetch transactions."}), 500


@transactions_bp.route("/transactions", methods=["POST"])
@require_auth
def create_transaction():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON body."}), 400

    tx_type = str(data.get("type", "")).strip().lower()
    if tx_type not in ALLOWED_CATEGORIES:
        return jsonify({"error": "type must be 'expense' or 'income'."}), 400

    category = str(data.get("category", "")).strip()
    if category not in ALLOWED_CATEGORIES[tx_type]:
        return jsonify(
            {
                "error": f"Invalid category '{category}' for type '{tx_type}'.",
                "allowed_categories": sorted(ALLOWED_CATEGORIES[tx_type]),
            }
        ), 400

    source = str(data.get("source", "web")).strip().lower()
    if source not in ALLOWED_CLIENT_SOURCES:
        source = "web"

    try:
        cleaned = {
            "type": tx_type,
            "amount": _validate_amount(data.get("amount")),
            "category": category,
            "description": str(data.get("description") or "").strip()[:300],
            "raw_transcript": str(
                data.get("raw_transcript") or data.get("transcript") or ""
            ).strip()[:2000],
            "confidence": _validate_confidence(data.get("confidence")),
            "needs_review": bool(data.get("needs_review", False)),
        }
        if data.get("transaction_date"):
            cleaned["transaction_date"] = _validate_date(data["transaction_date"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        created = save_transaction_for_user(g.user_id, cleaned, source=source)
        return jsonify({"transaction": created}), 201
    except Exception:
        return jsonify({"error": "Failed to save transaction."}), 500


@transactions_bp.route("/transactions/<tx_id>", methods=["PUT"])
@require_auth
def edit_transaction(tx_id: str):
    if not _is_valid_uuid(tx_id):
        return jsonify({"error": "Invalid transaction ID."}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON body."}), 400

    try:
        existing = get_transaction_by_id(g.user_id, tx_id)
    except Exception:
        return jsonify({"error": "Failed to look up transaction."}), 500

    if not existing:
        return jsonify({"error": "Transaction not found."}), 404

    updates = {}
    new_type = existing["type"]
    new_category = existing["category"]

    try:
        if "type" in data:
            new_type = str(data["type"]).strip().lower()
            if new_type not in ALLOWED_CATEGORIES:
                raise ValueError("type must be 'expense' or 'income'.")
            updates["type"] = new_type

        if "category" in data:
            new_category = str(data["category"]).strip()
            updates["category"] = new_category

        if new_category not in ALLOWED_CATEGORIES[new_type]:
            return jsonify(
                {
                    "error": f"Invalid category '{new_category}' for type '{new_type}'.",
                    "allowed_categories": sorted(ALLOWED_CATEGORIES[new_type]),
                }
            ), 400

        if "amount" in data:
            updates["amount"] = _validate_amount(data["amount"])

        if "description" in data:
            updates["description"] = str(data["description"] or "").strip()[:300]

        if "transaction_date" in data:
            updates["transaction_date"] = _validate_date(data["transaction_date"])

        if "needs_review" in data:
            updates["needs_review"] = bool(data["needs_review"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not updates:
        return jsonify({"error": "No valid fields provided to update."}), 400

    try:
        updated = update_transaction_for_user(g.user_id, tx_id, updates)
        if not updated:
            return jsonify({"error": "Transaction not found."}), 404
        return jsonify({"transaction": updated}), 200
    except Exception:
        return jsonify({"error": "Failed to update transaction."}), 500


@transactions_bp.route("/transactions/<tx_id>", methods=["DELETE"])
@require_auth
def remove_transaction(tx_id: str):
    if not _is_valid_uuid(tx_id):
        return jsonify({"error": "Invalid transaction ID."}), 400

    try:
        deleted = delete_transaction_for_user(g.user_id, tx_id)
        if not deleted:
            return jsonify({"error": "Transaction not found."}), 404
        return jsonify({"deleted": True, "id": tx_id}), 200
    except Exception:
        return jsonify({"error": "Failed to delete transaction."}), 500


@transactions_bp.route("/profile", methods=["GET"])
@require_auth
def get_profile():
    try:
        profile = get_profile_for_user(g.user_id)
        return jsonify({"profile": profile or {"id": g.user_id, "whatsapp_number": None}}), 200
    except Exception:
        return jsonify({"error": "Failed to load profile."}), 500


@transactions_bp.route("/profile/whatsapp", methods=["PUT"])
@require_auth
def link_whatsapp():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON body."}), 400

    raw_phone = data.get("whatsapp_number") or data.get("phone") or ""
    try:
        profile = update_whatsapp_number(g.user_id, raw_phone)
        return jsonify({"profile": profile}), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        msg = str(exc).lower()
        if "23505" in msg or "duplicate key" in msg or "unique" in msg:
            return jsonify(
                {"error": "That WhatsApp number is already linked to another account."}
            ), 409
        return jsonify({"error": "Failed to save WhatsApp number."}), 500