import logging
from flask import Blueprint, jsonify, request
from config import Config
from services.asr_service import transcribe_audio
from services.nlu_service import extract_transaction
from services.whatsapp_service import download_media, send_text_message
from services.supabase_client import save_whatsapp_transaction_by_phone

logger = logging.getLogger(__name__)
whatsapp_bp = Blueprint("whatsapp", __name__)


def _save_whatsapp_transaction(phone_number: str, parsed: dict) -> bool:
    """
    Look up user_id in `profiles` by whatsapp_number and insert into `transactions`.
    Returns True if saved to Supabase, False if the number is unlinked or insert failed.
    """
    try:
        saved = save_whatsapp_transaction_by_phone(phone_number, parsed)
        if saved is None:
            logger.info(
                "WhatsApp number %s is not linked to any profile; skipping DB save.",
                phone_number,
            )
            return False

        logger.info(
            "Saved WhatsApp transaction %s for %s: type=%s amount=%s category=%s",
            saved.get("id"),
            phone_number,
            parsed.get("type"),
            parsed.get("amount"),
            parsed.get("category"),
        )
        return True
    except Exception:
        logger.exception("Failed to save WhatsApp transaction for %s", phone_number)
        return False


def _format_reply(parsed: dict, saved_to_db: bool) -> str:
    tx_type = parsed.get("type", "expense").capitalize()
    amount = parsed.get("amount")
    category = parsed.get("category", "Other Expense")
    description = parsed.get("description", "-")
    needs_review = parsed.get("needs_review", False)

    if amount is None:
        return (
            "Could not detect an amount from your message.\n"
            f"Heard: {parsed.get('transcript', '')}\n"
            "Please send again with the amount, e.g., '500 rupay chai'."
        )

    status_line = "Saved to your account." if saved_to_db else "Parsed (database link pending)."
    review_note = (
        "\nNote: Low confidence - please double-check and edit on the web dashboard."
        if needs_review
        else ""
    )

    return (
        f"{status_line}\n"
        f"Type: {tx_type}\n"
        f"Amount: Rs. {amount:g}\n"
        f"Category: {category}\n"
        f"Note: {description}"
        f"{review_note}"
    )


@whatsapp_bp.route("/whatsapp", methods=["GET"])
def verify_webhook():
    """Meta Cloud API webhook verification handshake."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == Config.WHATSAPP_VERIFY_TOKEN:
        logger.info("Meta WhatsApp webhook verified successfully.")
        return challenge, 200

    logger.warning("Failed WhatsApp webhook verification attempt.")
    return jsonify({"error": "Verification token mismatch"}), 403


@whatsapp_bp.route("/whatsapp", methods=["POST"])
def receive_whatsapp_message():
    """Receives incoming WhatsApp voice notes or text messages, runs AI, and replies."""
    payload = request.get_json(silent=True) or {}

    try:
        entries = payload.get("entry", [])
        for entry in entries:
            for change in entry.get("changes", []):
                value = change.get("value", {})
                messages = value.get("messages", [])

                for message in messages:
                    sender_phone = message.get("from")
                    msg_type = message.get("type")

                    if not sender_phone:
                        continue

                    if msg_type == "audio":
                        media_id = message.get("audio", {}).get("id")
                        if not media_id:
                            continue
                        audio_bytes, filename = download_media(media_id)
                        transcript = transcribe_audio(audio_bytes, filename=filename)
                        parsed = extract_transaction(transcript)

                    elif msg_type == "text":
                        text_body = message.get("text", {}).get("body", "").strip()
                        if not text_body:
                            continue
                        parsed = extract_transaction(text_body)

                    else:
                        send_text_message(
                            sender_phone,
                            "Send a voice note or text message with your expense/income, e.g. '500 rupay chai'.",
                        )
                        continue

                    parsed["source"] = "whatsapp"
                    saved_to_db = _save_whatsapp_transaction(sender_phone, parsed)
                    reply_text = _format_reply(parsed, saved_to_db)
                    send_text_message(sender_phone, reply_text)

    except Exception as err:
        logger.exception("Error processing WhatsApp webhook: %s", err)

    # Always return 200 so Meta does not keep retrying the same webhook event
    return jsonify({"status": "received"}), 200