import os
from typing import NamedTuple

from flask import Flask, Response, render_template, request, send_from_directory, session, url_for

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


@app.route("/", methods=["GET", "POST"])
def adder_page():
    source = request.form if request.method == "POST" else session
    rows = [
        {name: source.get(f"game{i}_{name}", "") for name in fields}
        for i in range(max_games)
    ]
    errors = []
    if request.method == "POST":
        parsed = {name: {} for name in fields}
        for i, row in enumerate(rows):
            if not any(row.values()):
                continue
            for name, field in fields.items():
                if not row[name].strip():
                    errors.append(f"Game {i + 1} is missing {field.label}.")
                    continue
                try:
                    value = field.parse(row[name])
                    if not 0 <= value <= field.maximum:
                        raise ValueError
                except ValueError:
                    kind = "a whole number" if field.parse is int else "a number"
                    errors.append(f"Game {i + 1}: enter {kind} from 0 to {field.maximum} for {field.label}.")
                    continue
                if field.parse is float and round(value, 2) != value:
                    errors.append(f"Game {i + 1}: use at most two decimal places for {field.label}.")
                    continue
                parsed[name][i] = value

        if not errors:
            try:
                partner, opponents, team, estimate = estimate_rating(**parsed)
            except ValueError as error:
                errors.append(str(error))
            else:
                session.permanent = True
                for i in range(max_games):
                    for name in fields:
                        session[f"game{i}_{name}"] = parsed[name].get(i, "")
                return render_template(
                    "result.html",
                    average_partner_rating=partner,
                    average_opponent_rating=opponents,
                    team_performance_rating=team,
                    estimated_rating=estimate,
                )

    return render_template("form.html", rows=rows, fields=fields, errors=errors)


@app.route("/robots.txt")
def robots_txt():
    sitemap = url_for("sitemap_xml", _external=True)
    body = f"User-agent: *\nAllow: /\nSitemap: {sitemap}\n"
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    home = url_for("adder_page", _external=True)
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{home}</loc></url>\n"
        "</urlset>\n"
    )
    return Response(body, mimetype="application/xml")


@app.route("/og-image.webp")
def og_image():
    # Serve the social share image with an explicit image/webp type. The static
    # handler labels .webp as application/octet-stream, which some link-preview
    # scrapers reject, so the Open Graph tags point here instead.
    return send_from_directory(app.static_folder, "court.webp", mimetype="image/webp")
