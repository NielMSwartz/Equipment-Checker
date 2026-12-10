"""Administration forms: users, categories and settings."""
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    IntegerField,
    PasswordField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, EqualTo, Length, NumberRange, Optional, ValidationError


class UserForm(FlaskForm):
    first_name = StringField("First name", validators=[DataRequired(), Length(max=80)])
    last_name = StringField("Last name", validators=[DataRequired(), Length(max=80)])
    email = StringField("Email address", validators=[DataRequired(), Email(), Length(max=255)])
    role_id = SelectField("Role", coerce=int, validators=[DataRequired()])
    assigned_site_ids = SelectMultipleField("Assigned sites", coerce=int, validators=[Optional()])
    can_generate_reports = BooleanField("Allow report generation")
    is_active = BooleanField("Account active", default=True)
    password = PasswordField("Password", validators=[Optional(), Length(min=10, max=128)])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[Optional(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Save user")

    def __init__(self, *args, is_create: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_create = is_create

    def validate_email(self, field):
        from ..models import User

        query = User.query.filter(User.email.ilike(field.data.strip()))
        current_id = getattr(self, "user_id", None)
        if current_id:
            query = query.filter(User.id != current_id)
        if query.first() is not None:
            raise ValidationError("An account with that email address already exists.")

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        password = (self.password.data or "").strip()
        if self.is_create and not password:
            self.password.errors.append("A password is required for a new account.")
            valid = False
        if password and len(password) < 10:
            self.password.errors.append("Use at least 10 characters.")
            valid = False
        return valid


class CategoryForm(FlaskForm):
    name = StringField("Category name", validators=[DataRequired(), Length(max=100)])
    description = StringField("Description", validators=[Optional(), Length(max=255)])
    is_active = BooleanField("Available for new equipment", default=True)
    submit = SubmitField("Save category")

    def __init__(self, *args, category_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.category_id = category_id

    def validate_name(self, field):
        from ..models import EquipmentCategory

        query = EquipmentCategory.query.filter(EquipmentCategory.name.ilike(field.data.strip()))
        if self.category_id:
            query = query.filter(EquipmentCategory.id != self.category_id)
        if query.first() is not None:
            raise ValidationError("That category already exists.")


class SettingsForm(FlaskForm):
    organisation_name = StringField("Organisation name", validators=[DataRequired(), Length(max=160)])
    report_footer = StringField("Report footer", validators=[Optional(), Length(max=255)])
    overdue_days = IntegerField(
        "Inspection validity (days)",
        validators=[DataRequired(), NumberRange(min=30, max=3650)],
        description="Used to highlight equipment whose last inspection is older than this.",
    )
    logo = FileField(
        "Company logo",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (JPG, PNG, WebP)."), Optional()],
    )
    remove_logo = BooleanField("Remove current logo")
    submit = SubmitField("Save settings")
