"""Local dashboard: SQL-backed charts, cleaning evidence and the retained incident workflow."""

import html
import inspect
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import plotly.graph_objects as go
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from plotly.offline import get_plotlyjs

from cleaning import clean_chunk
from database import IncidentDesk
from notifications import email_settings, send_incident_email
from pipeline import open_database, summary


def valid_date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Dates must use YYYY-MM-DD")
    return date.fromisoformat(value).isoformat()


def create_app(run):
    database = Path(run).resolve() / "desk.db"
    with closing(open_database(database)) as connection:
        report = json.loads(connection.execute("SELECT report FROM pipeline_report WHERE id=1").fetchone()[0])
        first, last = connection.execute("SELECT MIN(day_utc), MAX(day_utc) FROM requests").fetchone()
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    app.config.update(MAX_CONTENT_LENGTH=16384, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_HTTPONLY=True, TRUSTED_HOSTS=["127.0.0.1", "localhost"])

    @app.before_request
    def protect_forms():
        session.setdefault("csrf", secrets.token_urlsafe(32))
        if request.method == "POST" and not secrets.compare_digest(session["csrf"], request.form.get("csrf", "")):
            abort(400, "Form expired. Reload the page and try again")

    @app.after_request
    def protect_response(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/assets/plotly.js")
    def plotly_bundle():
        return app.response_class(get_plotlyjs(), mimetype="application/javascript")

    @app.get("/")
    def dashboard():
        try:
            start = valid_date(request.args.get("start", first))
            end = valid_date(request.args.get("end", last))
            if start > end or (date.fromisoformat(end) - date.fromisoformat(start)).days > 366:
                raise ValueError("Choose an ordered date range of at most 367 days")
            with closing(open_database(database)) as connection:
                daily, paths, codes = summary(connection, start, end)
                signals = [dict(row) for row in connection.execute("SELECT * FROM error_minutes WHERE substr(minute_utc,1,10) BETWEEN ? AND ? ORDER BY server_errors DESC, minute_utc LIMIT 10", (start, end))]
            total = int(daily["requests"].sum())
            errors = int(daily["client_errors"].sum() + daily["server_errors"].sum())
            known = int(daily["known_sizes"].sum())
            # Reindex missing calendar days to null: an unobserved day is not zero traffic.
            import pandas as pd
            axis = pd.date_range(start, end).strftime("%Y-%m-%d")
            timeline = daily.set_index("day_utc").reindex(axis)
            volume = go.Figure(go.Scatter(x=axis, y=timeline["requests"].tolist(), mode="lines+markers",
                                          line=dict(color="#2858c7", width=2), name="Recorded requests", connectgaps=False))
            volume.update_layout(yaxis_title="Requests", title="Recorded traffic by UTC day")
            rates = go.Figure()
            rates.add_trace(go.Scatter(x=axis, y=timeline["client_rate"].tolist(), name="4xx client responses",
                                      mode="lines+markers", line=dict(color="#a35b18"), connectgaps=False))
            rates.add_trace(go.Scatter(x=axis, y=timeline["server_rate"].tolist(), name="5xx server responses",
                                      mode="lines+markers", line=dict(color="#b23649"), connectgaps=False))
            rates.update_layout(yaxis_title="Share of recorded requests (%)", title="Failure signals, adjusted for traffic")
            missing = go.Figure(go.Bar(x=paths["requests"].tolist(), y=paths["path"].map(html.escape).tolist(),
                                      orientation="h", marker_color="#2858c7"))
            missing.update_layout(title="Most requested missing routes (404)", xaxis_title="404 responses", yaxis=dict(autorange="reversed"))
            distribution = go.Figure(go.Bar(x=codes["status"].astype(str).tolist(), y=codes["requests"].tolist(), marker_color="#357b6a"))
            distribution.update_layout(title="Response codes in the selected period", xaxis_title="HTTP status", yaxis_title="Recorded requests")
            charts = []
            for identifier, figure in [("volume", volume), ("rates", rates), ("missing", missing), ("codes", distribution)]:
                figure.update_layout(template="plotly_white", font=dict(family="Arial", size=12, color="#29384c"),
                                      margin=dict(l=55, r=20, t=60, b=55), height=320,
                                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                      legend=dict(orientation="h", y=-0.25), title_font_size=16)
                charts.append({"id": identifier, "figure": json.loads(figure.to_json())})
            insight = "No recorded requests in this date range. This does not establish an outage."
            if total:
                peak = daily.loc[daily["client_rate"].idxmax()]
                insight = f"The highest recorded 4xx share is {peak['client_rate']:.2f}% on {peak['day_utc']}. Compare the rate with traffic volume before prioritizing missing routes."
            return render_template("dashboard.html", active="dashboard", charts=charts, start=start, end=end,
                                   total=total, error_rate=100 * errors / total if total else None,
                                   known=known, known_bytes=int(daily["known_bytes"].sum()), insight=insight,
                                   source=report["source"], signals=signals)
        except (ValueError, OSError, sqlite3.Error) as error:
            return render_template("error.html", message=str(error)), 400

    @app.get("/pipeline")
    def pipeline_view():
        with closing(open_database(database)) as connection:
            preview = [dict(row) for row in connection.execute("SELECT source_line, timestamp_utc, method, path, status, bytes FROM requests ORDER BY source_line LIMIT 6")]
            tables = [dict(row) for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return render_template("pipeline.html", active="pipeline", report=report, preview=preview,
                               tables=tables, code=inspect.getsource(clean_chunk))

    @app.get("/incidents")
    def incidents():
        with closing(IncidentDesk(database)) as desk:
            return render_template("incidents.html", active="incidents", monitors=desk.monitors(), records=desk.incidents())

    @app.post("/monitors")
    def add_monitor():
        try:
            with closing(IncidentDesk(database)) as desk:
                item = desk.add_monitor(request.form.get("name", ""), request.form.get("url", ""), int(request.form.get("failures", "2")))
            flash(f"Monitor {item} created. Checks run only when requested.")
        except (ValueError, OSError, sqlite3.Error) as error:
            flash(f"Could not add monitor: {error}")
        return redirect(url_for("incidents"))

    @app.post("/check/<int:monitor_id>")
    def check_monitor(monitor_id):
        try:
            settings = email_settings() if request.form.get("email") == "yes" else None
            with closing(IncidentDesk(database)) as desk:
                result = desk.check(monitor_id, 5)
                flash(f"{result['event']}; incident: {result['incident_action']}.")
                if settings and result["incident_action"] in ("OPENED", "RESOLVED"):
                    send_incident_email(desk.incidents(result["incident_id"])[0], settings)
                    flash("Email accepted by SMTP server. Inbox delivery is not confirmed by this message.")
        except (ValueError, OSError, sqlite3.Error) as error:
            flash(f"Check or email failed: {error}. Any committed check remains saved.")
        return redirect(url_for("incidents"))

    @app.post("/ack/<int:incident_id>")
    def acknowledge(incident_id):
        try:
            with closing(IncidentDesk(database)) as desk:
                desk.acknowledge(incident_id, request.form.get("note", ""))
            flash("Investigation note saved. A healthy check is still needed to resolve the incident.")
        except (ValueError, OSError, sqlite3.Error) as error:
            flash(f"Could not acknowledge: {error}")
        return redirect(url_for("incidents"))

    return app
