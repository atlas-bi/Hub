"""Reveal or copy one stored secret on demand."""

import re
import sys
from pathlib import Path
from typing import Any

from flask import Blueprint, jsonify, request
from flask import current_app as app
from flask_login import current_user, login_required
from werkzeug import Response

from web import db
from web.model import (
    ConnectionDatabase,
    ConnectionFtp,
    ConnectionGpg,
    ConnectionSftp,
    ConnectionSmb,
    ConnectionSsh,
    ProjectParam,
    TaskLog,
    TaskParam,
)

sys.path.append(str(Path(__file__).parents[2]) + "/scripts")
from scripts.crypto import em_decrypt

reveal_bp = Blueprint("reveal_bp", __name__)

SECRETS: dict[str, tuple[Any, set[str], str]] = {
    "database": (ConnectionDatabase, {"connection_string"}, "database connection"),
    "sftp": (ConnectionSftp, {"password", "key_password", "key"}, "SFTP connection"),
    "ftp": (ConnectionFtp, {"password"}, "FTP connection"),
    "smb": (ConnectionSmb, {"password"}, "SMB connection"),
    "ssh": (ConnectionSsh, {"password"}, "SSH connection"),
    "gpg": (ConnectionGpg, {"key"}, "GPG connection"),
    "project_param": (ProjectParam, {"value"}, "project parameter"),
    "task_param": (TaskParam, {"value"}, "task parameter"),
}

ACTIONS = {"reveal": "Revealed", "copy": "Copied"}

PASSWORD_PATTERN = re.compile(r"(?i)\b(pwd|password)(\s*=\s*)([^;\s]*)")
URL_PASSWORD_PATTERN = re.compile(r"(://[^:/@\s]+:)([^@/\s]+)(@)")


@reveal_bp.app_template_filter("mask_connection_string")
def mask_connection_string(value: str) -> str:
    """Hide the password in a connection string and keep the rest readable."""
    masked = PASSWORD_PATTERN.sub(lambda m: m.group(1) + m.group(2) + "********", value or "")
    return URL_PASSWORD_PATTERN.sub(lambda m: m.group(1) + "********" + m.group(3), masked)


@reveal_bp.route("/secret/<kind>/<int:item_id>/<field>", methods=["POST"])
@login_required
def reveal(kind: str, item_id: int, field: str) -> Response:
    """Return one decrypted secret and record who saw it."""
    if kind not in SECRETS or field not in SECRETS[kind][1]:
        return _no_store(jsonify({"error": "Unknown secret."}), 404)

    action = request.form.get("action", "reveal")
    if action not in ACTIONS:
        return _no_store(jsonify({"error": "Unknown action."}), 400)

    model, _, label = SECRETS[kind]
    item = db.session.get(model, item_id)
    if item is None:
        return _no_store(jsonify({"error": "Secret not found."}), 404)

    stored = getattr(item, field)
    value = em_decrypt(stored, app.config["PASS_KEY"]) if stored else ""

    name = (item.key if kind.endswith("_param") else item.name) or str(item_id)
    db.session.add(
        TaskLog(
            status_id=7,
            error=0,
            message=f"{current_user.full_name or 'none'}: {ACTIONS[action]} {field.replace('_', ' ')} for {label} {name} ({item_id}).",
        )  # type: ignore[call-arg]
    )
    db.session.commit()

    return _no_store(jsonify({"value": value}), 200)


def _no_store(response: Response, status: int) -> Response:
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return response
