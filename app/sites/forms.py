"""Site forms."""
from flask_wtf import FlaskForm
from wtforms import SelectMultipleField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, Length, Optional, ValidationError


class SiteForm(FlaskForm):
    name = StringField("Site name", validators=[DataRequired(), Length(max=160)])
    client_name = StringField("Client / company name", validators=[DataRequired(), Length(max=160)])
    reference_number = StringField(
        "Site reference number",
        validators=[DataRequired(), Length(max=80)],
        description="A unique reference used on reports, e.g. SITE-JHB-001.",
    )
    address = TextAreaField("Physical address", validators=[DataRequired(), Length(max=2000)])
    contact_person = StringField("Contact person", validators=[Optional(), Length(max=120)])
    contact_phone = StringField("Contact telephone", validators=[Optional(), Length(max=60)])
    contact_email = StringField("Contact email", validators=[Optional(), Email(), Length(max=255)])
    notes = TextAreaField("General site notes", validators=[Optional(), Length(max=10000)])
    assigned_user_ids = SelectMultipleField(
        "Assigned users",
        coerce=int,
        validators=[Optional()],
        description="Only assigned users (and administrators) can access this site.",
    )
    submit = SubmitField("Save site")

    def __init__(self, *args, current_site=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._current_site = current_site

    def validate_reference_number(self, field):
        from ..models import Site

        query = Site.query.filter(Site.reference_number.ilike(field.data.strip()))
        if self._current_site is not None:
            query = query.filter(Site.id != self._current_site.id)
        if query.first() is not None:
            raise ValidationError("That site reference number is already in use.")
