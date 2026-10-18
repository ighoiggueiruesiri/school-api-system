from django.http import FileResponse, HttpResponseRedirect
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter, OpenApiTypes
from rest_framework import viewsets, filters
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, NotFound
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response

from ...models import Announcement
from ...serializers import AnnouncementSerializer
from ..base import DynamicPageSizePagination, VersionedCacheMixin, is_admin, is_parent, is_staff

_MULTIPART = {"multipart/form-data": AnnouncementSerializer}


class PDFRenderer(BaseRenderer):
    """Lets the download endpoint accept 'Accept: application/pdf'.
    The PDF itself is returned as a FileResponse, so this only handles errors."""
    media_type   = "application/pdf"
    format       = "pdf"
    charset      = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (bytes, bytearray)):
            return data
        # error responses (404 etc.) still come out as readable JSON
        return JSONRenderer().render(data, accepted_media_type, renderer_context)


@extend_schema(tags=["Announcements"])
@extend_schema_view(
    list=extend_schema(
        summary="List announcements",
        parameters=[OpenApiParameter(name="page_size", description="Results per page", required=False, type=OpenApiTypes.INT)]
    ),
    create=extend_schema(
        summary="Post an announcement, text and/or PDF (Staff only)",
        request=_MULTIPART,
        responses={201: AnnouncementSerializer},
    ),
    update=extend_schema(
        summary="Update an announcement (Staff only)",
        request=_MULTIPART,
        responses={200: AnnouncementSerializer},
    ),
    partial_update=extend_schema(
        summary="Partially update an announcement (Staff only)",
        request=_MULTIPART,
        responses={200: AnnouncementSerializer},
    ),
    destroy=extend_schema(summary="Delete an announcement (Admin only)"),
)
class AnnouncementViewSet(VersionedCacheMixin, viewsets.ModelViewSet):
    cache_resource     = "announcements"
    queryset           = Announcement.objects.none()
    serializer_class   = AnnouncementSerializer
    permission_classes = [IsAuthenticated]
    pagination_class   = DynamicPageSizePagination
    parser_classes     = [MultiPartParser, FormParser, JSONParser]
    filter_backends    = [filters.SearchFilter]
    search_fields      = ["title", "body"]

    def _cache_discriminator(self, request) -> str:
        return "parent" if is_parent(request.user) else "staff"

    def get_queryset(self):
        user = self.request.user
        qs   = Announcement.objects.select_related("author")
        if is_parent(user):
            qs = qs.filter(audience__in=["all", "parents"])
        return qs.order_by('-id')

    def create(self, request, *args, **kwargs):
        # check permission BEFORE the PDF is validated / optimised
        if not is_staff(request.user):
            raise PermissionDenied("Staff access required.")
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        if not is_staff(self.request.user):
            raise PermissionDenied("Staff access required.")
        serializer.save(author=self.request.user)

    def update(self, request, *args, **kwargs):
        if not is_staff(request.user):
            raise PermissionDenied("Staff access required.")
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not is_admin(request.user):
            return Response({"error": "Only admins can delete announcements."}, status=403)
        return super().destroy(request, *args, **kwargs)

    @extend_schema(
        summary="Download the announcement PDF",
        responses={(200, "application/pdf"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"], url_path="download",
            renderer_classes=[PDFRenderer, JSONRenderer])
    def download(self, request, pk=None):
        # get_object() uses get_queryset(), so the audience filter applies:
        # a parent cannot download a teachers-only PDF (404).
        obj = self.get_object()
        if not obj.pdf:
            raise NotFound("This announcement has no PDF.")
        try:
            file_obj = obj.pdf.open("rb")
        except NotImplementedError:
            # storage package can't read files back: send the browser to the
            # (public-bucket) file URL instead
            return HttpResponseRedirect(obj.pdf.url)
        return FileResponse(
            file_obj,
            as_attachment=True,
            filename=obj.pdf_name or f"announcement-{obj.pk}.pdf",
            content_type="application/pdf",
        )