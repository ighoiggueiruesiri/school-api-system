from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.reverse import reverse

from ...models import Announcement
from ...pdf_utils import MAX_UPLOAD_BYTES, optimize_pdf


@extend_schema_field(OpenApiTypes.BINARY)
class PDFUploadField(serializers.FileField):
    """Tells Swagger this is a file upload (shows a Choose File button)."""


class AnnouncementSerializer(serializers.ModelSerializer):
    author_name  = serializers.SerializerMethodField()
    has_pdf      = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    pdf          = PDFUploadField(write_only=True, required=False)
    # send true on update to delete the existing PDF without uploading a new one
    remove_pdf   = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model            = Announcement
        fields           = [
            "id", "title", "body", "audience", "author", "author_name", "created_at",
            "pdf", "remove_pdf", "pdf_name", "pdf_size", "has_pdf", "download_url",
        ]
        read_only_fields = ["author", "created_at", "pdf_name", "pdf_size"]

    @extend_schema_field(OpenApiTypes.STR)
    def get_author_name(self, obj):
        return obj.author.full_name if obj.author else "School"

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_pdf(self, obj):
        return bool(obj.pdf)

    @extend_schema_field(OpenApiTypes.STR)
    def get_download_url(self, obj):
        if not obj.pdf:
            return None
        return reverse("announcements-download", args=[obj.pk], request=self.context.get("request"))

    def validate_pdf(self, value):
        if value.size > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(
                f"PDF too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)."
            )
        if not value.name.lower().endswith(".pdf"):
            raise serializers.ValidationError("Only .pdf files are allowed.")
        try:
            return optimize_pdf(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        if self.instance is None and not attrs.get("body") and not attrs.get("pdf"):
            raise serializers.ValidationError("Provide either a message body or a PDF.")
        return attrs

    def _apply_pdf_meta(self, validated_data):
        pdf = validated_data.get("pdf")
        if pdf:
            validated_data["pdf_name"] = pdf.name
            validated_data["pdf_size"] = pdf.size
        elif "pdf" in validated_data:  # pdf set to None = remove file
            validated_data["pdf_name"] = ""
            validated_data["pdf_size"] = None

    def create(self, validated_data):
        validated_data.pop("remove_pdf", None)
        self._apply_pdf_meta(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        remove = validated_data.pop("remove_pdf", False)
        if remove and "pdf" not in validated_data:
            validated_data["pdf"] = None

        old_file = instance.pdf if "pdf" in validated_data and instance.pdf else None
        old_name = old_file.name if old_file else None
        self._apply_pdf_meta(validated_data)
        instance = super().update(instance, validated_data)
        if old_name and old_name != (instance.pdf.name if instance.pdf else None):
            old_file.storage.delete(old_name)
        return instance