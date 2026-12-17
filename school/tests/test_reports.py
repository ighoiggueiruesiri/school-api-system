from datetime import date

from rest_framework.test import APITestCase
from rest_framework import status
from django.contrib.auth import get_user_model
from django.urls import reverse

from school.models import AcademicReport, SubjectScore, Student, Term, ClassRoom

User = get_user_model()


class AcademicReportViewSetTestBase(APITestCase):
    """Shared fixtures for all AcademicReport endpoint tests."""

    def setUp(self):
        self.admin_user = User.objects.create_user(
            email="admin@example.com", password="Password123", role="admin"
        )
        self.teacher_user = User.objects.create_user(
            email="teacher@example.com", password="Password123", role="teacher"
        )
        self.other_teacher_user = User.objects.create_user(
            email="other_teacher@example.com", password="Password123", role="teacher"
        )
        self.parent_user = User.objects.create_user(
            email="parent@example.com", password="Password123", role="parent"
        )
        self.other_parent_user = User.objects.create_user(
            email="other_parent@example.com", password="Password123", role="parent"
        )

        self.term = Term.objects.create(
            name="first",
            academic_year="2026/2027",
            start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 15),
        )

        self.classroom = ClassRoom.objects.create(name="Primary 1", level=1, teacher=self.teacher_user)
        self.other_classroom = ClassRoom.objects.create(name="Primary 2", level=2, teacher=self.other_teacher_user)

        self.student = Student.objects.create(
            admission_number="ADM-0001",
            first_name="Child", last_name="One",
            date_of_birth=date(2018, 4, 12), gender="male",
            is_active=True, current_class=self.classroom,
        )
        self.student.parents.add(self.parent_user)

        self.other_student = Student.objects.create(
            admission_number="ADM-0002",
            first_name="Other", last_name="Kid",
            date_of_birth=date(2018, 9, 3), gender="female",
            is_active=True, current_class=self.other_classroom,
        )
        self.other_student.parents.add(self.other_parent_user)

        self.report = AcademicReport.objects.create(
            student=self.student,
            term=self.term,
            written_by=self.admin_user,
            report_type="elementary",
            teacher_comment="Doing well.",
            is_published=False,
        )

        self.other_report = AcademicReport.objects.create(
            student=self.other_student,
            term=self.term,
            written_by=self.admin_user,
            report_type="elementary",
            teacher_comment="Needs improvement.",
            is_published=True,
        )

        self.report_list_url = reverse("reports-list")
        self.report_detail_url = reverse("reports-detail", kwargs={"pk": self.report.id})
        self.report_publish_url = reverse("reports-publish", kwargs={"pk": self.report.id})


class VisibilityTests(AcademicReportViewSetTestBase):
    """Who can see which reports."""

    def test_parent_cannot_see_unpublished_reports(self):
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 0)

    def test_parent_can_see_published_reports(self):
        self.report.is_published = True
        self.report.save()

        self.client.force_authenticate(user=self.parent_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_parent_cannot_see_other_students_reports(self):
        """A parent should never see a report belonging to a child that isn't theirs,
        even if that report is published."""
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = {r["id"] for r in response.data["results"]}
        self.assertNotIn(self.other_report.id, returned_ids)

    def test_teacher_only_sees_their_classroom_students(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = {r["id"] for r in response.data["results"]}
        self.assertIn(self.report.id, returned_ids)
        self.assertNotIn(self.other_report.id, returned_ids)

    def test_admin_sees_all_reports(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 2)

    def test_unauthenticated_user_is_rejected(self):
        response = self.client.get(self.report_list_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class FilteringTests(AcademicReportViewSetTestBase):
    def test_filter_by_student(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"student": self.student.id})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {r["id"] for r in response.data["results"]}
        self.assertEqual(ids, {self.report.id})

    def test_filter_by_term(self):
        other_term = Term.objects.create(
            name="second",
            academic_year="2026/2027",
            start_date=date(2027, 1, 5),
            end_date=date(2027, 4, 10),
        )
        AcademicReport.objects.create(
            student=self.student, term=other_term, written_by=self.admin_user,
            report_type="elementary", teacher_comment="x",
        )

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"term": self.term.id})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for r in response.data["results"]:
            self.assertEqual(r["term"], self.term.id)

    def test_filter_by_is_published(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"is_published": "true"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {r["id"] for r in response.data["results"]}
        self.assertEqual(ids, {self.other_report.id})

    def test_filter_by_classroom(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"classroom": self.classroom.id})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {r["id"] for r in response.data["results"]}
        self.assertEqual(ids, {self.report.id})

    def test_filter_by_report_type(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"report_type": "elementary"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(len(response.data["results"]) >= 1)
        for r in response.data["results"]:
            self.assertEqual(r["report_type"], "elementary")

    def test_search_by_teacher_comment(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url, {"search": "improvement"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {r["id"] for r in response.data["results"]}
        self.assertIn(self.other_report.id, ids)


class CreateTests(AcademicReportViewSetTestBase):
    def _payload(self):
        new_term = Term.objects.create(
            name="first",
            academic_year="2027/2028",
            start_date=date(2027, 9, 1),
            end_date=date(2027, 12, 15),
        )
        return {
            "student": self.student.id,
            "term": new_term.id,
            "report_type": "elementary",
            "teacher_comment": "New report comment.",
            "subject_scores": [
                {
                    "subject": "MATH",
                    "cat_score": 30,
                    "exam_score": 60,
                    "wh_behaviour": "MS",
                    "wh_listens": "MS",
                    "wh_completes_work": "LS",
                    "wh_contributes": "LS",
                    "wh_homework": "MS",
                }
            ],
        }

    def test_admin_can_create_report_with_nested_subject_scores(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(self.report_list_url, self._payload(), format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        created = AcademicReport.objects.get(id=response.data["id"])
        self.assertEqual(created.written_by, self.admin_user)
        self.assertEqual(created.subject_scores.count(), 1)
        score = created.subject_scores.first()
        self.assertEqual(score.total_score, 90)
        self.assertEqual(score.grade, "A")

    def test_parent_cannot_create_report(self):
        """Non-staff create attempts must be rejected with 403, not raise an
        unhandled server error."""
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.post(self.report_list_url, self._payload(), format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_cannot_create_report(self):
        response = self.client.post(self.report_list_url, self._payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class UpdateTests(AcademicReportViewSetTestBase):
    def test_admin_can_update_report(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.patch(
            self.report_detail_url, {"teacher_comment": "Updated comment."}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.report.refresh_from_db()
        self.assertEqual(self.report.teacher_comment, "Updated comment.")

    def test_update_fully_replaces_subject_scores(self):
        SubjectScore.objects.create(
            report=self.report, subject="MATH", cat_score=10, exam_score=10
        )
        self.assertEqual(self.report.subject_scores.count(), 1)

        self.client.force_authenticate(user=self.admin_user)
        payload = {
            "subject_scores": [
                {"subject": "ENGLISH", "cat_score": 40, "exam_score": 50},
            ]
        }
        response = self.client.patch(self.report_detail_url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.report.refresh_from_db()
        self.assertEqual(self.report.subject_scores.count(), 1)
        self.assertEqual(self.report.subject_scores.first().subject, "ENGLISH")

    def test_parent_cannot_update_report(self):
        self.report.is_published = True
        self.report.save()

        self.client.force_authenticate(user=self.parent_user)
        response = self.client.patch(
            self.report_detail_url, {"teacher_comment": "Hacked."}, format="json"
        )

        # Parents' queryset is scoped to is_published=True so the object is
        # visible, but they should not be able to modify it.
        self.assertIn(
            response.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )
        self.report.refresh_from_db()
        self.assertNotEqual(self.report.teacher_comment, "Hacked.")


class DeleteTests(AcademicReportViewSetTestBase):
    def test_admin_can_delete_report(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.delete(self.report_detail_url)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AcademicReport.objects.filter(id=self.report.id).exists())

    def test_non_admin_cannot_delete_report(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.delete(self.report_detail_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(AcademicReport.objects.filter(id=self.report.id).exists())


class PublishActionTests(AcademicReportViewSetTestBase):
    def test_admin_can_publish_report(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(self.report_publish_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.report.refresh_from_db()
        self.assertTrue(self.report.is_published)

    def test_publishing_already_published_report_is_idempotent(self):
        self.report.is_published = True
        self.report.save()

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(self.report_publish_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["message"], "Already published.")

    def test_parent_cannot_publish_report(self):
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.post(self.report_publish_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_teacher_cannot_publish_report(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.post(self.report_publish_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class SerializerSelectionTests(AcademicReportViewSetTestBase):
    def test_list_uses_lightweight_serializer(self):
        """List responses should not include heavy preschool/elementary detail fields."""
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = response.data["results"][0]
        self.assertNotIn("subject_scores", result)
        self.assertNotIn("lit_speaks_clearly", result)

    def test_retrieve_uses_full_serializer(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.report_detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("subject_scores", response.data)
        self.assertIn("lit_speaks_clearly", response.data)

# ---------------------------------------------------------------------------
# PDF reports — a teacher can upload a PDF instead of filling in the form
# ---------------------------------------------------------------------------

import io

import pikepdf
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from unittest import mock


def _make_pdf(name="report.pdf"):
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(200, 200))
    buf = io.BytesIO()
    pdf.save(buf)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="application/pdf")


class PdfReportTestBase(AcademicReportViewSetTestBase):
    """Fixtures for PDF tests: memory storage instead of Supabase."""

    def setUp(self):
        super().setUp()
        # the real field talks to Supabase; swap in memory storage for tests
        field = AcademicReport._meta.get_field("pdf")
        patcher = mock.patch.object(field, "storage", InMemoryStorage())
        patcher.start()
        self.addCleanup(patcher.stop)

        self.new_term = Term.objects.create(
            name="second", academic_year="2026/2027",
            start_date=date(2027, 1, 5), end_date=date(2027, 4, 1),
        )

    def _form(self, **extra):
        data = {
            "student": self.student.id,
            "term": self.new_term.id,
            "report_type": "elementary",
            "pdf": _make_pdf(),
        }
        data.update(extra)
        return data



class PdfReportTests(PdfReportTestBase):
    def test_teacher_can_create_report_from_pdf_without_comment(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.post(self.report_list_url, self._form(), format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(response.data["has_pdf"])
        self.assertTrue(response.data["pdf_only"])
        self.assertEqual(response.data["pdf_name"], "report.pdf")
        self.assertTrue(response.data["download_url"].endswith(f"/reports/{response.data['id']}/download/"))
        self.assertNotIn("pdf", response.data)  # write-only

    def test_report_without_pdf_or_comment_is_rejected(self):
        self.client.force_authenticate(user=self.teacher_user)
        data = self._form()
        del data["pdf"]
        response = self.client.post(self.report_list_url, data, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("teacher_comment", response.data)

    def test_non_pdf_upload_is_rejected(self):
        self.client.force_authenticate(user=self.teacher_user)
        bad = SimpleUploadedFile("x.pdf", b"not a pdf", content_type="application/pdf")
        response = self.client.post(self.report_list_url, self._form(pdf=bad), format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("pdf", response.data)

    def test_parent_cannot_upload_pdf_report(self):
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.post(self.report_list_url, self._form(), format="multipart")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_report_with_pdf_and_scores_is_not_pdf_only(self):
        self.client.force_authenticate(user=self.admin_user)
        payload = self._form(teacher_comment="Good term.")
        response = self.client.post(self.report_list_url, payload, format="multipart")
        report = AcademicReport.objects.get(id=response.data["id"])
        SubjectScore.objects.create(report=report, subject="MATH", cat_score=20, exam_score=50)

        detail = self.client.get(reverse("reports-detail", kwargs={"pk": report.id}))
        self.assertTrue(detail.data["has_pdf"])
        self.assertFalse(detail.data["pdf_only"])

    def test_can_attach_pdf_to_existing_report_with_patch(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.patch(
            self.report_detail_url, {"pdf": _make_pdf("term1.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.report.refresh_from_db()
        self.assertTrue(self.report.pdf)
        self.assertEqual(self.report.pdf_name, "term1.pdf")
        self.assertEqual(self.report.teacher_comment, "Doing well.")  # untouched

    def test_remove_pdf_deletes_file(self):
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        self.report.refresh_from_db()
        stored = self.report.pdf.name

        response = self.client.patch(self.report_detail_url, {"remove_pdf": "true"}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.report.refresh_from_db()
        self.assertFalse(self.report.pdf)
        self.assertEqual(self.report.pdf_name, "")
        self.assertFalse(AcademicReport._meta.get_field("pdf").storage.exists(stored))

    def test_cannot_remove_pdf_if_report_has_no_comment(self):
        self.client.force_authenticate(user=self.teacher_user)
        created = self.client.post(self.report_list_url, self._form(), format="multipart")
        url = reverse("reports-detail", kwargs={"pk": created.data["id"]})

        response = self.client.patch(url, {"remove_pdf": "true"}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_parent_downloads_published_pdf_for_own_child(self):
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        url = reverse("reports-download", kwargs={"pk": self.report.id})

        self.client.force_authenticate(user=self.parent_user)
        self.assertEqual(self.client.get(url, HTTP_ACCEPT="application/pdf").status_code, 404)  # draft

        self.client.force_authenticate(user=self.admin_user)
        self.client.post(self.report_publish_url)

        self.client.force_authenticate(user=self.parent_user)
        response = self.client.get(url, HTTP_ACCEPT="application/pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF-"))

    def test_other_parent_cannot_download(self):
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(self.report_detail_url, {"pdf": _make_pdf(), "is_published": "true"}, format="multipart")
        url = reverse("reports-download", kwargs={"pk": self.report.id})

        self.client.force_authenticate(user=self.other_parent_user)
        self.assertEqual(self.client.get(url, HTTP_ACCEPT="application/pdf").status_code, 404)

    def test_other_teacher_cannot_download(self):
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        url = reverse("reports-download", kwargs={"pk": self.report.id})

        self.client.force_authenticate(user=self.other_teacher_user)
        self.assertEqual(self.client.get(url, HTTP_ACCEPT="application/pdf").status_code, 404)

    def test_download_without_pdf_is_404(self):
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("reports-download", kwargs={"pk": self.report.id})
        self.assertEqual(self.client.get(url, HTTP_ACCEPT="application/pdf").status_code, 404)

    def test_deleting_report_removes_pdf_from_storage(self):
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        self.report.refresh_from_db()
        stored = self.report.pdf.name
        self.client.delete(self.report_detail_url)
        self.assertFalse(AcademicReport._meta.get_field("pdf").storage.exists(stored))


# ---------------------------------------------------------------------------
# Role rules for writing reports (PDF or form)
# ---------------------------------------------------------------------------

class ReportWriteRulesTests(PdfReportTestBase):
    """Teacher: own class only, cannot publish. Parent: read-only. Admin: publishes."""

    def test_teacher_can_upload_pdf_report_for_student_in_own_class(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.post(self.report_list_url, self._form(), format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertFalse(response.data["is_published"])           # stays a draft
        self.assertEqual(response.data["written_by"], self.teacher_user.id)

    def test_teacher_cannot_write_report_for_student_in_another_class(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.post(
            self.report_list_url, self._form(student=self.other_student.id), format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(AcademicReport.objects.filter(student=self.other_student, term=self.new_term).exists())

    def test_teacher_cannot_move_report_to_another_classes_student(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.patch(
            self.report_detail_url,
            {"student": self.other_student.id, "term": self.new_term.id}, format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.report.refresh_from_db()
        self.assertEqual(self.report.student_id, self.student.id)

    def test_teacher_cannot_edit_report_of_another_class(self):
        self.client.force_authenticate(user=self.other_teacher_user)
        response = self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_teacher_cannot_publish_on_create(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.post(
            self.report_list_url, self._form(is_published="true"), format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_teacher_cannot_publish_via_patch(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.patch(self.report_detail_url, {"is_published": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.report.refresh_from_db()
        self.assertFalse(self.report.is_published)

    def test_teacher_cannot_publish_via_publish_endpoint(self):
        self.client.force_authenticate(user=self.teacher_user)
        self.assertEqual(self.client.post(self.report_publish_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_teacher_resending_unchanged_publish_state_is_fine(self):
        """The teacher form sends is_published back as-is when editing."""
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.patch(
            self.report_detail_url, {"is_published": "false", "teacher_comment": "Updated."}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_teacher_cannot_change_head_teacher_comment(self):
        self.client.force_authenticate(user=self.teacher_user)
        response = self.client.patch(self.report_detail_url, {"head_teacher_comment": "Hacked"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_parent_cannot_edit_or_attach_pdf(self):
        self.report.is_published = True
        self.report.save()
        self.client.force_authenticate(user=self.parent_user)
        response = self.client.patch(self.report_detail_url, {"pdf": _make_pdf()}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.report.refresh_from_db()
        self.assertFalse(self.report.pdf)

    def test_parent_cannot_remove_pdf_or_delete(self):
        self.report.is_published = True
        self.report.save()
        self.client.force_authenticate(user=self.parent_user)
        self.assertEqual(
            self.client.patch(self.report_detail_url, {"remove_pdf": True}, format="json").status_code, 403
        )
        self.assertEqual(self.client.delete(self.report_detail_url).status_code, 403)

    def test_parent_cannot_publish(self):
        self.client.force_authenticate(user=self.parent_user)
        self.assertIn(self.client.post(self.report_publish_url).status_code, (403, 404))
        self.report.refresh_from_db()
        self.assertFalse(self.report.is_published)

    def test_parent_list_exposes_only_own_childs_published_pdf_reports(self):
        self.client.force_authenticate(user=self.admin_user)
        for r in (self.report, self.other_report):
            self.client.patch(reverse("reports-detail", kwargs={"pk": r.id}),
                              {"pdf": _make_pdf(), "is_published": "true"}, format="multipart")
        self.client.force_authenticate(user=self.parent_user)
        results = self.client.get(self.report_list_url).data["results"]
        self.assertEqual([r["id"] for r in results], [self.report.id])
        self.assertTrue(results[0]["has_pdf"])

    def test_admin_can_see_all_and_publish_a_teachers_pdf_report(self):
        self.client.force_authenticate(user=self.teacher_user)
        created = self.client.post(self.report_list_url, self._form(), format="multipart").data

        self.client.force_authenticate(user=self.admin_user)
        ids = {r["id"] for r in self.client.get(self.report_list_url).data["results"]}
        self.assertIn(created["id"], ids)
        self.assertIn(self.other_report.id, ids)

        publish = self.client.post(reverse("reports-publish", kwargs={"pk": created["id"]}))
        self.assertEqual(publish.status_code, 200)

        self.client.force_authenticate(user=self.parent_user)
        got = self.client.get(reverse("reports-detail", kwargs={"pk": created["id"]}))
        self.assertEqual(got.status_code, 200)
        self.assertTrue(got.data["pdf_only"])
        dl = self.client.get(reverse("reports-download", kwargs={"pk": created["id"]}), HTTP_ACCEPT="application/pdf")
        self.assertEqual(dl.status_code, 200)

    def test_admin_can_publish_on_create(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(self.report_list_url, self._form(is_published="true"), format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["is_published"])
