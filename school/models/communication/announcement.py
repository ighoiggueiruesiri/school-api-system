import uuid

from django.contrib.postgres.indexes import GinIndex
from django.core.files.storage import storages
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.functional import LazyObject


class _LazySupabaseStorage(LazyObject):
    """Created on first real use, so makemigrations/tests don't need Supabase."""
    def _setup(self):
        self._wrapped = storages["supabase"]


_supabase_storage = _LazySupabaseStorage()


def get_supabase_storage():
    return _supabase_storage


def announcement_pdf_path(instance, filename):
    return f"announcements/{uuid.uuid4().hex}.pdf"


class Announcement(models.Model):
    """School notice sent to parents or teachers. Text, a PDF, or both."""
    AUDIENCE = [
        ("all",      "Everyone"),
        ("parents",  "All Parents"),
        ("teachers", "All Teachers"),
    ]
    title      = models.CharField(max_length=200)
    body       = models.TextField(blank=True, default="")
    pdf        = models.FileField(
        upload_to=announcement_pdf_path,
        storage=get_supabase_storage,
        null=True, blank=True,
    )
    pdf_name   = models.CharField(max_length=255, blank=True, default="")
    pdf_size   = models.PositiveIntegerField(null=True, blank=True)
    audience   = models.CharField(max_length=10, choices=AUDIENCE, default="all")
    author     = models.ForeignKey("school.User", on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "announcements"
        ordering = ["-created_at"]
        indexes  = [
            GinIndex(
                name="announce_search_idx",
                fields=["title", "body"],
                opclasses=["gin_trgm_ops", "gin_trgm_ops"],
            )
        ]

    def __str__(self):
        return self.title


@receiver(post_delete, sender=Announcement)
def delete_pdf_from_storage(sender, instance, **kwargs):
    """Remove the file from Supabase when the row is deleted."""
    if instance.pdf:
        instance.pdf.delete(save=False)