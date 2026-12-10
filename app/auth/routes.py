"""Authentication, profile and password routes."""
from __future__ import annotations

import time

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import User, utcnow
from ..services.activity import log_activity
from ..services.utils import is_safe_redirect
from . import bp
from .forms import ChangePasswordForm, LoginForm, ProfileForm

# A real hash used for constant-work password checks when the account does not
# exist, reducing the timing difference between valid and invalid emails.
_DUMMY_HASH = generate_password_hash("dummy-password-for-timing-only")
_ATTEMPT_WINDOW_SECONDS = 15 * 60
_MAX_ATTEMPTS = 6


def _attempts() -> list[float]:
    now = time.time()
    attempts = [value for value in session.get("login_attempts", []) if now - value < _ATTEMPT_WINDOW_SECONDS]
    session["login_attempts"] = attempts
    return attempts


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = LoginForm()
    next_url = request.args.get("next") or request.form.get("next")

    if form.validate_on_submit():
        if len(_attempts()) >= _MAX_ATTEMPTS:
            flash("Too many failed sign-in attempts. Please wait 15 minutes and try again.", "danger")
            return render_template("auth/login.html", form=form, next_url=next_url), 429

        email = form.email.data.strip().lower()
        password = form.password.data
        user = User.query.filter(User.email.ilike(email)).first()
        password_ok = check_password_hash(user.password_hash, password) if user else check_password_hash(
            _DUMMY_HASH, password
        )

        if user and password_ok and user.is_active:
            session.pop("login_attempts", None)
            login_user(user, remember=form.remember.data)
            session.permanent = True
            user.last_login_at = utcnow()
            user.last_login_ip = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr)
            log_activity("login", f"{user.full_name} signed in.", entity_type="user", entity_id=user.id, user=user)
            db.session.commit()
            flash(f"Welcome back, {user.first_name}.", "success")
            if is_safe_redirect(next_url):
                return redirect(next_url)
            return redirect(url_for("main.dashboard"))

        attempts = _attempts()
        attempts.append(time.time())
        session["login_attempts"] = attempts
        reason = "account inactive" if user and not user.is_active else "invalid credentials"
        log_activity("login_failed", f"Failed sign-in for {email} ({reason}).", commit=True)
        flash("Invalid email address or password.", "danger")

    return render_template("auth/login.html", form=form, next_url=next_url)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    log_activity(
        "logout",
        f"{current_user.full_name} signed out.",
        entity_type="user",
        entity_id=current_user.id,
        commit=True,
    )
    logout_user()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    profile_form = ProfileForm(obj=current_user)
    password_form = ChangePasswordForm()

    if profile_form.submit.data and profile_form.validate_on_submit():
        email = profile_form.email.data.strip().lower()
        existing = User.query.filter(User.email.ilike(email), User.id != current_user.id).first()
        if existing:
            profile_form.email.errors.append("That email address is already in use.")
        else:
            current_user.first_name = profile_form.first_name.data.strip()
            current_user.last_name = profile_form.last_name.data.strip()
            current_user.email = email
            log_activity("profile.update", "Updated their profile details.", entity_type="user", entity_id=current_user.id)
            db.session.commit()
            flash("Your profile has been updated.", "success")
            return redirect(url_for("auth.profile"))

    if password_form.submit.data and password_form.validate_on_submit():
        if not current_user.check_password(password_form.current_password.data):
            password_form.current_password.errors.append("Current password is incorrect.")
        else:
            current_user.set_password(password_form.new_password.data)
            log_activity("password.change", "Changed their password.", entity_type="user", entity_id=current_user.id)
            db.session.commit()
            flash("Your password has been updated.", "success")
            return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", profile_form=profile_form, password_form=password_form)
