from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.reverse import reverse
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes

from ...models import AcademicReport, SubjectScore
from ...pdf_utils import MAX_UPLOAD_BYTES, optimize_pdf
from ..communication.announcement import PDFUploadField


class SubjectScoreSerializer(serializers.ModelSerializer):
    """
    A single subject row inside an elementary report.
    `total_score` and `grade` are computed properties on the model — read-only here.
    """
    total_score = serializers.SerializerMethodField()
    grade       = serializers.SerializerMethodField()

    class Meta:
        model  = SubjectScore
        fields = [
            "id",
            "subject",
            "cat_score",
            "exam_score",
            "total_score",
            "grade",
            "wh_behaviour",
            "wh_listens",
            "wh_completes_work",
            "wh_contributes",
            "wh_homework",
        ]
        read_only_fields = ["id", "total_score", "grade"]

    @extend_schema_field(OpenApiTypes.INT)
    def get_total_score(self, obj):
        return obj.total_score

    @extend_schema_field(OpenApiTypes.STR)
    def get_grade(self, obj):
        return obj.grade


class AcademicReportSerializer(serializers.ModelSerializer):
    """
    Full academic report.

    - `subject_scores` nested field is used only when report_type == 'elementary'.
    - Preschool section fields are used only when report_type == 'preschool'.
    - Nested subject scores are fully replaced on every update.
    """
    student_name    = serializers.SerializerMethodField()
    written_by_name = serializers.SerializerMethodField()
    term_display    = serializers.SerializerMethodField()
    subject_scores  = SubjectScoreSerializer(many=True, required=False, default=list)

    # Optional PDF report (alternative to filling in the whole form)
    pdf          = PDFUploadField(write_only=True, required=False)
    # send true on update to delete the existing PDF without uploading a new one
    remove_pdf   = serializers.BooleanField(write_only=True, required=False, default=False)
    has_pdf      = serializers.SerializerMethodField()
    pdf_only     = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model  = AcademicReport
        fields = [
            # identifiers
            "id", "student", "student_name", "term", "term_display",
            "written_by", "written_by_name",
            "report_type",

            # elementary — attendance
            "attendance_present", "attendance_total",

            # elementary — psychomotor domains
            "pm_fluent_reading", "pm_elocution", "pm_handwriting",
            "pm_sports_games", "pm_creativity",

            # elementary — subject scores (nested)
            "subject_scores",

            # preschool — literacy
            "lit_speaks_clearly", "lit_letter_sounds", "lit_phonics",
            "lit_local_pets", "lit_picture_story", "lit_comment",

            # preschool — socio-emotional
            "se_follows_routines", "se_manages_emotions", "se_says_name_age",
            "se_magic_words", "se_identifies_objects", "se_comment",

            # preschool — numeracy
            "num_count_write_20", "num_shapes_colors", "num_many_few",
            "num_match_objects", "num_count_40", "num_comment",

            # preschool — science
            "sci_sense_organs", "sci_plants", "sci_animals",
            "sci_body_parts", "sci_weather", "sci_comment",

            # preschool — practical life
            "pl_pencil_crayon", "pl_wash_hands", "pl_take_turns",
            "pl_pour_liquid", "pl_zip_button", "pl_table_manners", "pl_comment",

            # common
            "teacher_comment", "head_teacher_comment",
            "is_published", "created_at",

            # optional PDF attachment
            "pdf", "remove_pdf", "pdf_name", "pdf_size",
            "has_pdf", "pdf_only", "download_url",
        ]
        read_only_fields = ["id", "written_by", "created_at", "pdf_name", "pdf_size"]

    # ------------------------------------------------------------------
    # Computed display fields
    # ------------------------------------------------------------------

    @extend_schema_field(OpenApiTypes.STR)
    def get_student_name(self, obj):
        return obj.student.full_name

    @extend_schema_field(OpenApiTypes.STR)
    def get_written_by_name(self, obj):
        return obj.written_by.full_name if obj.written_by else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_term_display(self, obj):
        return str(obj.term)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_pdf(self, obj):
        return bool(obj.pdf)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_pdf_only(self, obj):
        """True when the report is just an uploaded PDF (no scores filled in),
        so the UI shows the PDF instead of an empty score table."""
        if not obj.pdf:
            return False
        if obj.report_type == "preschool":
            return obj.lit_speaks_clearly is None
        return not obj.subject_scores.all()

    @extend_schema_field(OpenApiTypes.STR)
    def get_download_url(self, obj):
        if not obj.pdf:
            return None
        return reverse("reports-download", args=[obj.pk], request=self.context.get("request"))

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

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

    def _check_role_rules(self, attrs):
        """Who may write what (the view only checks 'is staff').

        - A teacher can only write reports for students in their own class,
          and cannot move a report to another class's student.
        - Only an admin can publish / unpublish; head-teacher remarks are
          for admin / editor.  Unchanged values are always allowed so a
          teacher's edit form can send them back as-is.
        """
        request = self.context.get("request")
        user    = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return

        if user.role == "teacher":
            student = attrs.get("student") or (self.instance.student if self.instance else None)
            klass   = getattr(student, "current_class", None)
            if klass is None or klass.teacher_id != user.id:
                raise PermissionDenied("You can only write reports for students in your own class.")

        if user.role != "admin" and "is_published" in attrs:
            current = self.instance.is_published if self.instance else False
            if attrs["is_published"] != current:
                raise PermissionDenied("Only admins can publish or unpublish reports.")

        if user.role not in ("admin", "editor") and "head_teacher_comment" in attrs:
            current = self.instance.head_teacher_comment if self.instance else ""
            if attrs["head_teacher_comment"] != current:
                raise PermissionDenied("Only admins can edit the head teacher's comment.")

    def validate(self, attrs):
        self._check_role_rules(attrs)
        # A report needs a teacher comment unless a PDF stands in for the form.
        has_new_pdf = bool(attrs.get("pdf"))
        keeps_old   = bool(self.instance and self.instance.pdf) and not attrs.get("remove_pdf")
        if self.instance is not None and "teacher_comment" not in attrs:
            comment = self.instance.teacher_comment
        else:
            comment = attrs.get("teacher_comment", "")
        if not (comment or "").strip() and not (has_new_pdf or keeps_old):
            raise serializers.ValidationError(
                {"teacher_comment": "Write a comment or attach a PDF report."}
            )
        return attrs

    @staticmethod
    def _apply_pdf_meta(validated_data):
        pdf = validated_data.get("pdf")
        if pdf:
            validated_data["pdf_name"] = pdf.name
            validated_data["pdf_size"] = pdf.size
        elif "pdf" in validated_data:  # pdf set to None = remove file
            validated_data["pdf_name"] = ""
            validated_data["pdf_size"] = None

    # ------------------------------------------------------------------
    # Nested write: create
    # ------------------------------------------------------------------

    def create(self, validated_data):
        scores_data = validated_data.pop("subject_scores", [])
        validated_data.pop("remove_pdf", None)
        self._apply_pdf_meta(validated_data)
        report      = AcademicReport.objects.create(**validated_data)
        self._save_scores(report, scores_data)
        return report

    # ------------------------------------------------------------------
    # Nested write: update  (scores are fully replaced on each update)
    # ------------------------------------------------------------------

    def update(self, instance, validated_data):
        scores_data = validated_data.pop("subject_scores", None)
        remove = validated_data.pop("remove_pdf", False)
        if remove and "pdf" not in validated_data:
            validated_data["pdf"] = None

        old_file = instance.pdf if "pdf" in validated_data and instance.pdf else None
        old_name = old_file.name if old_file else None
        self._apply_pdf_meta(validated_data)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # drop the replaced / removed file from storage
        if old_name and old_name != (instance.pdf.name if instance.pdf else None):
            old_file.storage.delete(old_name)
        if scores_data is not None:
            instance.subject_scores.all().delete()
            self._save_scores(instance, scores_data)
        return instance

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------

    @staticmethod
    def _save_scores(report, scores_data):
        SubjectScore.objects.bulk_create([
            SubjectScore(report=report, **score)
            for score in scores_data
        ])


class AcademicReportListSerializer(serializers.ModelSerializer):
    """
    Lightweight serializer for the reports table (list view).
    Avoids sending every preschool/elementary field on paginated responses.
    """
    student_name    = serializers.SerializerMethodField()
    written_by_name = serializers.SerializerMethodField()
    term_display    = serializers.SerializerMethodField()
    has_pdf         = serializers.SerializerMethodField()

    class Meta:
        model  = AcademicReport
        fields = [
            "id", "student", "student_name",
            "term", "term_display",
            "report_type",
            "written_by", "written_by_name",
            "is_published", "created_at",
            "has_pdf", "pdf_name",
        ]

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_pdf(self, obj):
        return bool(obj.pdf)

    @extend_schema_field(OpenApiTypes.STR)
    def get_student_name(self, obj):
        return obj.student.full_name

    @extend_schema_field(OpenApiTypes.STR)
    def get_written_by_name(self, obj):
        return obj.written_by.full_name if obj.written_by else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_term_display(self, obj):
        return str(obj.term)
