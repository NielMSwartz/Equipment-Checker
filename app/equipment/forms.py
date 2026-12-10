"""Equipment forms."""
from datetime import date

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, MultipleFileField
from wtforms import DateField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from ..models import EquipmentStatus, InspectionResult


def equipment_status_choices(include_all: bool = False):
    if include_all:
        return [(status.value, status.value) for status in EquipmentStatus]
    return [
        (EquipmentStatus.NOT_INSPECTED.value, "Not Inspected"),
        (EquipmentStatus.PENDING_INSPECTION.value, "Pending Inspection"),
    ]


def inspection_result_choices(include_blank: bool = False):
    choices = [(result.value, result.value) for result in InspectionResult]
    if include_blank:
        choices.insert(0, ("", "Select a result"))
    return choices


class EquipmentForm(FlaskForm):
    name = StringField("Equipment name", validators=[DataRequired(), Length(max=160)])
    category_id = SelectField("Category", coerce=int, validators=[DataRequired()])
    serial_number = StringField("Serial number", validators=[Optional(), Length(max=120)])
    asset_number = StringField("Asset identification number", validators=[Optional(), Length(max=120)])
    manufacturer = StringField("Manufacturer", validators=[Optional(), Length(max=120)])
    model = StringField("Model", validators=[Optional(), Length(max=120)])
    status = SelectField("Equipment status", choices=equipment_status_choices(), validators=[DataRequired()])
    observations = TextAreaField("Additional observations", validators=[Optional(), Length(max=8000)])

    # Initial inspection (create only)
    inspection_date = DateField("Inspection date", validators=[Optional()])
    inspector_name = StringField("Inspector name", validators=[Optional(), Length(max=120)])
    initial_result = SelectField(
        "Inspection result",
        choices=inspection_result_choices(include_blank=True),
        validators=[Optional()],
    )
    initial_notes = TextAreaField("Inspection notes (initial record)", validators=[Optional(), Length(max=8000)])

    photos = MultipleFileField(
        "Photographic evidence",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (JPG, PNG, WebP)."), Optional()],
    )
    submit = SubmitField("Save equipment")

    def __init__(self, *args, categories=None, is_edit: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if categories is not None:
            self.category_id.choices = [(category.id, category.name) for category in categories]
        self.is_edit = is_edit
        self.status.choices = equipment_status_choices(include_all=is_edit)

    def validate_inspection_date(self, field):
        if field.data and field.data > date.today():
            raise ValidationError("Inspection date cannot be in the future.")

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        if self.is_edit:
            return valid
        values = [self.inspection_date.data, (self.inspector_name.data or "").strip(), self.initial_result.data]
        if any(values) and not all(values):
            if not self.inspection_date.data:
                self.inspection_date.errors.append("Provide the inspection date.")
            if not (self.inspector_name.data or "").strip():
                self.inspector_name.errors.append("Provide the inspector name.")
            if not self.initial_result.data:
                self.initial_result.errors.append("Select an inspection result.")
            valid = False
        return valid

    def validate_photos(self, field):
        if field.data:
            files = [item for item in field.data if item and item.filename]
            if len(files) > 12:
                raise ValidationError("Upload at most 12 photographs at a time.")
