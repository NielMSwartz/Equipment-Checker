"""Inspection forms."""
from datetime import date

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, MultipleFileField
from wtforms import DateField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from ..equipment.forms import inspection_result_choices


class InspectionForm(FlaskForm):
    inspection_date = DateField("Inspection date", validators=[DataRequired()], default=date.today)
    inspector_name = StringField("Inspector name", validators=[DataRequired(), Length(max=120)])
    result = SelectField(
        "Inspection result",
        choices=inspection_result_choices(),
        validators=[DataRequired()],
    )
    notes = TextAreaField("Inspection notes", validators=[Optional(), Length(max=8000)])
    observations = TextAreaField("Additional observations", validators=[Optional(), Length(max=8000)])
    photos = MultipleFileField(
        "Photographic evidence",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (JPG, PNG, WebP)."), Optional()],
    )
    submit = SubmitField("Record inspection")

    def validate_inspection_date(self, field):
        if field.data and field.data > date.today():
            raise ValidationError("Inspection date cannot be in the future.")

    def validate_photos(self, field):
        if field.data:
            files = [item for item in field.data if item and item.filename]
            if len(files) > 12:
                raise ValidationError("Upload at most 12 photographs at a time.")
