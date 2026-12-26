import fcntl
import os
import re
from datetime import datetime, timezone
from typing import NamedTuple

from flask import Flask, Response, render_template, request, send_from_directory, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from rating import estimate_rating


class Field(NamedTuple):
    label: str
    parse: type
    maximum: float
    step: float


max_games = 10
fields = {
    "partner_rating": Field("partner rating", float, 9.99, 0.01),
    "opponent1_rating": Field("first opponent rating", float, 9.99, 0.01),
    "opponent2_rating": Field("second opponent rating", float, 9.99, 0.01),
    "points_ours": Field("our points", int, 50, 1),
    "points_theirs": Field("their points", int, 50, 1),
}

# Optional rating-update inputs. Shown only when the player fills both.
update_fields = {
    "old_rating": Field("old rating", float, 9.99, 0.01),
    "half_life": Field("half-life", float, 9.99, 0.01),
}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set FLASK_SECRET_KEY to a persistent random secret before starting the app.")

# Harden the session cookie. Secure keeps it off plain HTTP (localhost counts as a
# secure context, so the dev server still works); SameSite=Lax blocks it from
# cross-site POSTs. Set SESSION_COOKIE_SECURE=0 only to serve over LAN HTTP.
app.config.update(
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "1") != "0",
    SESSION_COOKIE_SAMESITE="Lax",
)

# --- Contact form: messages are stored server-side (read them with the host's
# file tools), with lightweight spam defenses and no outbound email. ---
contact_signer = URLSafeTimedSerializer(app.secret_key, salt="contact-form")

MESSAGES_PATH = os.path.join(app.instance_path, "messages.txt")
MAX_FILE_BYTES = 1_000_000     # past this, the oldest messages are trimmed away
MAX_MESSAGE_CHARS = 2000
MIN_FILL_SECONDS = 3           # a form returned faster than this is a bot
MAX_FORM_AGE = 7200            # a form token older than 2 hours is rejected
RATE_LIMIT = 5                 # stored messages allowed per IP ...
RATE_WINDOW = 3600             # ... within this many seconds
RECORD_SEP = "\n" + "=" * 72 + "\n"


def _client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or request.remote_addr or "unknown"


def _recent_count(existing, ip, now):
    """How many stored messages from this IP fall inside the rate-limit window."""
    count = 0
    for record in existing.split(RECORD_SEP):
        header_lines = record.split("\n\n", 1)[0].splitlines()
        if not header_lines or f"ip: {ip}" not in header_lines:
            continue
        try:
            when = datetime.strptime(header_lines[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if (now - when).total_seconds() <= RATE_WINDOW:
            count += 1
    return count


def _store_message(name, email, message, ip, user_agent):
    """Append a message under a file lock, rate-limited per IP and size-capped by
    trimming the oldest records. Returns False if the IP is over the rate limit."""
    now = datetime.now(timezone.utc)
    body = message.replace("\x00", "").replace("=" * 72, "=" * 10)  # don't let a body forge the record separator
    record = (
        f"{now.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"name: {name or '(none)'}\n"
        f"email: {email or '(none)'}\n"
        f"ip: {ip}\n"
        f"ua: {user_agent[:200]}\n"
        f"\n{body}"
    )
    os.makedirs(os.path.dirname(MESSAGES_PATH), exist_ok=True)
    with open(MESSAGES_PATH, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            handle.seek(0)
            existing = handle.read()
            if _recent_count(existing, ip, now) >= RATE_LIMIT:
                return False
            records = existing.split(RECORD_SEP) if existing else []
            records.append(record)
            content = RECORD_SEP.join(records)
            while len(content.encode("utf-8")) > MAX_FILE_BYTES and len(records) > 1:
                records.pop(0)                       # auto-trim the oldest
                content = RECORD_SEP.join(records)
            handle.seek(0)
            handle.truncate()
            handle.write(content)
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    return True


@app.route("/", methods=["GET", "POST"])
def adder_page():
    source = request.form if request.method == "POST" else session
    rows = [
        {name: source.get(f"game{i}_{name}", "") for name in fields}
        for i in range(max_games)
    ]
    update = {name: source.get(name, "") for name in update_fields}
    errors = []
    invalid = []
    if request.method == "POST":
        parsed = {name: {} for name in fields}
        for i, row in enumerate(rows):
            if not any(row.values()):
                continue
            for name, field in fields.items():
                if not row[name].strip():
                    errors.append(f"Game {i + 1} is missing {field.label}.")
                    invalid.append(f"game{i}_{name}")
                    continue
                try:
                    value = field.parse(row[name])
                    if not 0 <= value <= field.maximum:
                        raise ValueError
                except ValueError:
                    kind = "a whole number" if field.parse is int else "a number"
                    errors.append(f"Game {i + 1}: enter {kind} from 0 to {field.maximum} for {field.label}.")
                    invalid.append(f"game{i}_{name}")
                    continue
                if field.parse is float and round(value, 2) != value:
                    errors.append(f"Game {i + 1}: use at most two decimal places for {field.label}.")
                    invalid.append(f"game{i}_{name}")
                    continue
                parsed[name][i] = value

        # Optional rating update: old rating and half-life, both or neither.
        update_values = {}
        entered_fields = [name for name in update_fields if update[name].strip()]
        if entered_fields and len(entered_fields) < len(update_fields):
            missing_name = next(name for name in update_fields if not update[name].strip())
            errors.append(f"To see your rating change, also enter the {update_fields[missing_name].label}.")
            invalid.append(missing_name)
        elif entered_fields:
            for name, field in update_fields.items():
                try:
                    value = field.parse(update[name])
                    if not 0 <= value <= field.maximum:
                        raise ValueError
                except ValueError:
                    errors.append(f"Enter a number from 0 to {field.maximum} for the {field.label}.")
                    invalid.append(name)
                    continue
                if round(value, 2) != value:
                    errors.append(f"Use at most two decimal places for the {field.label}.")
                    invalid.append(name)
                    continue
                update_values[name] = value

        if not errors:
            try:
                partner, opponent, team, estimate, estimate_sd, game_count = estimate_rating(
                    partner_ratings=parsed["partner_rating"],
                    opponent1_ratings=parsed["opponent1_rating"],
                    opponent2_ratings=parsed["opponent2_rating"],
                    points_ours=parsed["points_ours"],
                    points_theirs=parsed["points_theirs"],
                )
            except ValueError as error:
                errors.append(str(error))
            else:
                margin = 1.96 * estimate_sd                      # ~95% reliability range
                estimate_low = max(0.0, round(estimate - margin, 1))
                estimate_high = round(estimate + margin, 1)

                old = new_rating = rating_change = None
                if len(update_values) == len(update_fields):
                    old = update_values["old_rating"]
                    half_life = update_values["half_life"]
                    new_rating = round(
                        (half_life * old + game_count * estimate) / (half_life + game_count), 1
                    )
                    rating_change = round(new_rating - old, 1)

                session.permanent = True
                for i in range(max_games):
                    for name in fields:
                        session[f"game{i}_{name}"] = parsed[name].get(i, "")
                for name in update_fields:
                    session[name] = update_values.get(name, "")
                return render_template(
                    "result.html",
                    average_partner_rating=partner,
                    average_opponent_rating=opponent,
                    team_performance_rating=team,
                    estimated_rating=estimate,
                    games=game_count,
                    estimate_low=estimate_low,
                    estimate_high=estimate_high,
                    old_rating=old,
                    new_rating=new_rating,
                    rating_change=rating_change,
                )

    return render_template("form.html", rows=rows, fields=fields, update=update, errors=errors, invalid=invalid)


@app.route("/robots.txt")
def robots_txt():
    sitemap = url_for("sitemap_xml", _external=True)
    body = f"User-agent: *\nAllow: /\nSitemap: {sitemap}\n"
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    home = url_for("adder_page", _external=True)
    contact = url_for("contact", _external=True)
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{home}</loc></url>\n"
        f"  <url><loc>{contact}</loc></url>\n"
        "</urlset>\n"
    )
    return Response(body, mimetype="application/xml")


@app.route("/og-image.webp")
def og_image():
    # Serve the social share image with an explicit image/webp type. The static
    # handler labels .webp as application/octet-stream, which some link-preview
    # scrapers reject, so the Open Graph tags point here instead.
    return send_from_directory(app.static_folder, "court.webp", mimetype="image/webp")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    token = contact_signer.dumps("contact")
    if request.method == "GET":
        empty = {"name": "", "email": "", "message": ""}
        return render_template("contact.html", token=token, values=empty, errors=[])

    values = {key: request.form.get(key, "").strip() for key in ("name", "email", "message")}

    # Honeypot: a hidden field only a bot fills -> look successful, store nothing.
    if request.form.get("website", "").strip():
        return render_template("contact.html", sent=True)

    # Signed time-trap: the token proves when the form was served, and can't be forged.
    try:
        _, issued = contact_signer.loads(request.form.get("t", ""), max_age=MAX_FORM_AGE, return_timestamp=True)
    except SignatureExpired:
        return render_template("contact.html", token=token, values=values,
                               errors=["This form expired. Please send your message again."])
    except BadSignature:
        return render_template("contact.html", token=token, values=values,
                               errors=["Could not verify the form. Please reload the page and try again."])
    if (datetime.now(timezone.utc) - issued).total_seconds() < MIN_FILL_SECONDS:
        return render_template("contact.html", sent=True)   # implausibly fast -> bot

    errors = []
    if not values["message"]:
        errors.append("Please enter a message.")
    elif len(values["message"]) > MAX_MESSAGE_CHARS:
        errors.append(f"Message is too long (limit {MAX_MESSAGE_CHARS} characters).")
    if len(values["name"]) > 100:
        errors.append("Name is too long (limit 100 characters).")
    if values["email"] and (len(values["email"]) > 200
                            or not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+$", values["email"])):
        errors.append("Please enter a valid email address, or leave it blank.")
    if errors:
        return render_template("contact.html", token=token, values=values, errors=errors)

    # Link-stuffing is a strong spam signal -> look successful, store nothing.
    if len(re.findall(r"https?://|www\.", values["message"], re.I)) >= 3:
        return render_template("contact.html", sent=True)

    if not _store_message(values["name"], values["email"], values["message"],
                          _client_ip(), request.headers.get("User-Agent", "")):
        return render_template("contact.html", token=token, values=values,
                               errors=["You've sent several messages recently. Please try again later."])
    return render_template("contact.html", sent=True)
