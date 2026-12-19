import os
import re
from functools import wraps
from flask import request, jsonify, g
from supabase import create_client, Client
from supabase.lib.client_options import ClientOptions

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
# Accepts either the new sb_publishable_/sb_secret_ keys or legacy anon/service_role keys
SUPABASE_PUBLISHABLE_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

_server_opts = ClientOptions(auto_refresh_token=False, persist_session=False)


def get_public_client() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, options=_server_opts)


def get_admin_client() -> Client:
    # Use ONLY on trusted server code — bypasses RLS
    return create_client(SUPABASE_URL, SUPABASE_SECRET_KEY, options=_server_opts)


def normalize_phone(phone: str) -> str:
    """Strip '+', spaces, dashes so +92 300 1234567 and 923001234567 match."""
    return re.sub(r"\D", "", phone or "")


def require_auth(fn):
    """Flask decorator: verifies the Supabase JWT and sets g.user_id."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401

        token = auth_header.split(" ", 1)[1].strip()
        try:
            user_resp = get_public_client().auth.get_user(token)
            if not user_resp or not user_resp.user:
                return jsonify({"error": "Invalid or expired token"}), 401
            g.user_id = str(user_resp.user.id)
            g.user_email = user_resp.user.email
        except Exception:
            return jsonify({"error": "Unauthorized"}), 401

        return fn(*args, **kwargs)
    return wrapper


def save_transaction_for_user(user_id: str, data: dict, source: str = "web") -> dict:
    row = {
        "user_id": user_id,  # always from verified JWT or phone lookup, never request body
        "type": data["type"],
        "amount": float(data["amount"]),
        "category": data["category"],
        "description": data.get("description") or "",
        "raw_transcript": data.get("transcript") or data.get("raw_transcript") or "",
        "source": source,
        "confidence": data.get("confidence"),
        "needs_review": bool(data.get("needs_review", False)),
        "transaction_date": data.get("transaction_date"),
    }
    # Remove None keys so Postgres defaults (like transaction_date = current_date) apply
    row = {k: v for k, v in row.items() if v is not None}
    res = get_admin_client().table("transactions").insert(row).execute()
    return res.data[0]


def list_transactions_for_user(user_id: str) -> list:
    res = (
        get_admin_client()
        .table("transactions")
        .select("*")
        .eq("user_id", user_id)
        .order("transaction_date", desc=True)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data


def delete_transaction_for_user(user_id: str, tx_id: str) -> bool:
    res = (
        get_admin_client()
        .table("transactions")
        .delete()
        .eq("id", tx_id)
        .eq("user_id", user_id)  # enforces ownership even on admin client
        .execute()
    )
    return len(res.data) > 0


def update_whatsapp_number(user_id: str, phone: str) -> dict:
    digits = normalize_phone(phone)
    if len(digits) < 10:
        raise ValueError("Enter country code + number, digits only (e.g. 923001234567)")
    res = (
        get_admin_client()
        .table("profiles")
        .update({"whatsapp_number": digits})
        .eq("id", user_id)
        .execute()
    )
    return res.data[0]


def save_whatsapp_transaction_by_phone(sender_phone: str, parsed: dict) -> dict | None:
    """Called by Meta WhatsApp webhook (no browser JWT)."""
    digits = normalize_phone(sender_phone)
    profile_res = (
        get_admin_client()
        .table("profiles")
        .select("id")
        .eq("whatsapp_number", digits)
        .limit(1)
        .execute()
    )
    if not profile_res.data:
        return None  # sender hasn't linked this WhatsApp number in the web app yet
    user_id = profile_res.data[0]["id"]
    return save_transaction_for_user(user_id, parsed, source="whatsapp")