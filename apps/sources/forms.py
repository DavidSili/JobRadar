from django import forms

from apps.sources.models import Source


class JSONEditorWidget(forms.Textarea):
    def __init__(self):
        super().__init__(attrs={"data-json-editor": ""})

    class Media:
        css = {
            "all": (
                "vendor/jsoneditor/jsoneditor.min.css",
                "sources/json-editor.css",
            )
        }
        js = (
            "vendor/jsoneditor/jsoneditor.min.js",
            "sources/json-editor.js",
        )


class SourceForm(forms.ModelForm):
    class Meta:
        model = Source
        fields = "__all__"
        widgets = {"options": JSONEditorWidget}
        help_texts = {
            "options": (
                "CSS selektori za podatke o poslu u listing ili detail: "
                "location, shift, employment_type, work_mode, flexible_hours."
            )
        }