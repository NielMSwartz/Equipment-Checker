"""Photograph upload forms."""
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, MultipleFileField
from wtforms import StringField, SubmitField
from wtforms.validators import Length, Optional, ValidationError


class PhotoUploadForm(FlaskForm):
    caption = StringField(
        "Caption / description",
        validators=[Optional(), Length(max=300)],
        render_kw={"placeholder": "e.g. Damaged rung on left stile"},
    )
    photos = MultipleFileField(
        "Photographs",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (JPG, PNG, WebP)."), Optional()],
    )
    submit = SubmitField("Upload photographs")

    def validate_photos(self, field):
        files = [item for item in (field.data or []) if item and item.filename]
        if not files:
            raise ValidationError("Choose at least one photograph or take a photo.")
        if len(files) > 12:
            raise ValidationError("Upload at most 12 photographs at a time.")
