from collections import defaultdict
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from flask import Blueprint, g, jsonify, request

from services.supabase_client import list_transactions_for_user, require_auth

reports_bp = Blueprint("reports", __name__)

_TWO_PLACES = Decimal("0.01")


def _to_money(value: Decimal) -> float:
    return float(value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


@reports_bp.route("/summary", methods=["GET"])
@require_auth
def get_summary():
    month = request.args.get("month", "").strip() or datetime.now(timezone.utc).strftime(
        "%Y-%m"
    )

    try:
        rows = list_transactions_for_user(g.user_id, month=month)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "Failed to generate report summary."}), 500

    total_income = Decimal("0.00")
    total_expense = Decimal("0.00")
    expense_by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    income_by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    daily_map: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"income": Decimal("0.00"), "expense": Decimal("0.00")}
    )

    for row in rows:
        amount = Decimal(str(row.get("amount", 0)))
        tx_type = row.get("type")
        category = row.get("category") or "Other"
        tx_date = str(row.get("transaction_date", ""))

        if tx_type == "income":
            total_income += amount
            income_by_category[category] += amount
            if tx_date:
                daily_map[tx_date]["income"] += amount
        elif tx_type == "expense":
            total_expense += amount
            expense_by_category[category] += amount
            if tx_date:
                daily_map[tx_date]["expense"] += amount

    sorted_expense_cats = {
        k: _to_money(v)
        for k, v in sorted(expense_by_category.items(), key=lambda item: item[1], reverse=True)
    }
    sorted_income_cats = {
        k: _to_money(v)
        for k, v in sorted(income_by_category.items(), key=lambda item: item[1], reverse=True)
    }
    daily_totals = [
        {
            "date": day,
            "income": _to_money(vals["income"]),
            "expense": _to_money(vals["expense"]),
        }
        for day, vals in sorted(daily_map.items())
    ]

    return (
        jsonify(
            {
                "month": month,
                "total_income": _to_money(total_income),
                "total_expense": _to_money(total_expense),
                "net_balance": _to_money(total_income - total_expense),
                "expense_by_category": sorted_expense_cats,
                "income_by_category": sorted_income_cats,
                "daily_totals": daily_totals,
            }
        ),
        200,
    )