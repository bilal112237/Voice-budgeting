import calendar
import os
import re
from datetime import datetime, timezone
from functools import wraps
from typing import Optional

from flask import g, jsonify, request
from supabase import Client, create_client
from supabase.lib.client_options import ClientOptions

_SERVER_OPTIONS = ClientOptions(auto_refresh_token=False, persist_session=False)
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _get_env_pair(key_env: str) -> tuple[str, str]:
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get(key_env, "").strip()
    if not url or not key:
        raise RuntimeError(f"Missing SUPABASE_URL or {key_env} environment variable.")
    return url, key


def get_public_client() -> Client:
    """Client using the publishable/anon key (respects RLS)."""
    url, key = _get_env_pair("SUPABASE_ANON_KEY")
    return create_client(url, key, options=_SERVER_OPTIONS)


def get_admin_client() -> Client:
    """Trusted server-only client using the secret/service_role key (bypasses RLS)."""
    url, key = _get_env_pair("SUPABASE_SERVICE_ROLE_KEY")
    return create_client(url, key, options=_SERVER_OPTIONS)


def normalize_phone(phone: str) -> str:
    """Keep digits only so '+92 300-1234567' and '923001234567' match."""
    return re.sub(r"\D", "", phone or "")


def month_bounds(month: str) -> tuple[str, str]:
    """Validate YYYY-MM and return (first_day, last_day) ISO date strings."""
    if not _MONTH_RE.match(month or ""):
        raise ValueError("month must be in YYYY-MM format (e.g. 2026-12).")
    year, month_num = map(int, month.split("-"))
    last_day = calendar.monthrange(year, month_num)[1]
    return f"{year:04d}-{month_num:02d}-01", f"{year:04d}-{month_num:02d}-{last_day:02d}"


def require_auth(fn):
    """Flask decorator: verifies the Supabase JWT and populates g.user_id / g.user_email."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header."}), 401

        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return jsonify({"error": "Empty bearer token."}), 401

        try:
            user_resp = get_public_client().auth.get_user(token)
            if not user_resp or not user_resp.user:
                return jsonify({"error": "Invalid or expired token."}), 401
            g.user_id = str(user_resp.user.id)
            g.user_email = user_resp.user.email
        except Exception:
            return jsonify({"error": "Unauthorized."}), 401

        return fn(*args, **kwargs)

    return wrapper


def get_profile_for_user(user_id: str) -> Optional[dict]:
    res = (
        get_admin_client()
        .table("profiles")
        .select("id, full_name, whatsapp_number, created_at, updated_at")
        .eq("id", user_id)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def update_whatsapp_number(user_id: str, phone: str) -> dict:
    digits = normalize_phone(phone)
    if not (10 <= len(digits) <= 15):
        raise ValueError(
            "Enter country code + number, digits only (10 to 15 digits, e.g. 923001234567)."
        )

    payload = {
        "id": user_id,
        "whatsapp_number": digits,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    res = get_admin_client().table("profiles").upsert(payload).execute()
    return res.data[0]


def get_transaction_by_id(user_id: str, tx_id: str) -> Optional[dict]:
    res = (
        get_admin_client()
        .table("transactions")
        .select("*")
        .eq("id", tx_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def list_transactions_for_user(
    user_id: str,
    month: Optional[str] = None,
    tx_type: Optional[str] = None,
) -> list[dict]:
    query = (
        get_admin_client()
        .table("transactions")
        .select("*")
        .eq("user_id", user_id)
    )
    if tx_type:
        query = query.eq("type", tx_type)
    if month:
        start_date, end_date = month_bounds(month)
        query = query.gte("transaction_date", start_date).lte("transaction_date", end_date)

    res = (
        query.order("transaction_date", desc=True)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data


def save_transaction_for_user(user_id: str, data: dict, source: str = "web") -> dict:
    row = {
        "user_id": user_id,  # always from verified JWT or phone lookup
        "type": data["type"],
        "amount": float(data["amount"]),
        "category": data["category"],
        "description": data.get("description") or "",
        "raw_transcript": data.get("raw_transcript") or data.get("transcript") or "",
        "source": source,
        "confidence": data.get("confidence"),
        "needs_review": bool(data.get("needs_review", False)),
        "transaction_date": data.get("transaction_date"),
    }
    # Drop None keys so Postgres defaults (e.g. current_date) apply
    row = {k: v for k, v in row.items() if v is not None}
    res = get_admin_client().table("transactions").insert(row).execute()
    return res.data[0]


def update_transaction_for_user(user_id: str, tx_id: str, updates: dict) -> Optional[dict]:
    res = (
        get_admin_client()
        .table("transactions")
        .update(updates)
        .eq("id", tx_id)
        .eq("user_id", user_id)  # enforce ownership even on admin client
        .select("*")
        .execute()
    )
    return res.data[0] if res.data else None


def delete_transaction_for_user(user_id: str, tx_id: str) -> bool:
    res = (
        get_admin_client()
        .table("transactions")
        .delete()
        .eq("id", tx_id)
        .eq("user_id", user_id)  # enforce ownership even on admin client
        .select("id")
        .execute()
    )
    return len(res.data) > 0


def save_whatsapp_transaction_by_phone(sender_phone: str, parsed: dict) -> Optional[dict]:
    """Called by the Meta WhatsApp webhook (no browser JWT)."""
    digits = normalize_phone(sender_phone)
    if not digits:
        return None

    profile_res = (
        get_admin_client()
        .table("profiles")
        .select("id")
        .eq("whatsapp_number", digits)
        .limit(1)
        .execute()
    )
    if not profile_res.data:
        return None  # user hasn't linked this WhatsApp number on the dashboard yet

    user_id = profile_res.data[0]["id"]
    return save_transaction_for_user(user_id, parsed, source="whatsapp")