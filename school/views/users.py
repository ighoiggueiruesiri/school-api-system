from rest_framework import viewsets, filters, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter, OpenApiTypes, inline_serializer
from rest_framework import serializers as drf_serializers
# ── CHANGE: keeps session-auth users logged in after changing their own password ──
from django.contrib.auth import update_session_auth_hash

from ..models import User
from ..serializers import UserSerializer
from .base import DynamicPageSizePagination, is_admin, is_admin_or_editor

@extend_schema(tags=["User Management"])
@extend_schema_view(
    list=extend_schema(
        summary="List all users",
        parameters=[
            OpenApiParameter(name="role", description="Filter by role: admin | editor | teacher | non_academic | parent", required=False, type=OpenApiTypes.STR),
            OpenApiParameter(name="page_size", description="Results per page (default 10, max 200)", required=False, type=OpenApiTypes.INT),
        ]
    ),
    retrieve=extend_schema(summary="Retrieve a specific user profile"),
    # ── CHANGE: simple one-line note only. password / old_password appear as
    #    normal fields in the request body automatically (from UserSerializer). ──
    update=extend_schema(
        summary="Completely update a user account",
        description="Include `password` to set a new one (own account also needs `old_password`; admins can reset anyone's).",
    ),
    partial_update=extend_schema(
        summary="Partially update user details",
        description="Include `password` to set a new one (own account also needs `old_password`; admins can reset anyone's).",
    ),
    destroy=extend_schema(summary="Deactivate a user account (Admin only)"),
)
class UserViewSet(viewsets.ModelViewSet):
    """
    /api/users/
    - Admin creates admin/editor/teacher/non_academic accounts here.
    - Parents register via /api/register/ instead.
    - Editor role: view + edit only; destroy is admin-only.
    """
    queryset           = User.objects.none()
    serializer_class   = UserSerializer
    permission_classes = [IsAuthenticated]
    pagination_class   = DynamicPageSizePagination
    filter_backends    = [filters.SearchFilter, filters.OrderingFilter]
    search_fields      = ["first_name", "last_name", "email"]
    # ?ordering=first_name,last_name gives dropdowns an alphabetical list
    ordering_fields    = ["first_name", "last_name", "email", "id"]

    def get_queryset(self):
        qs = User.objects.select_related("staff_profile")

        if not is_admin_or_editor(self.request.user):
            # Non-admin/editor roles (teacher, non_academic, parent) may only
            # ever see their own record through this endpoint.
            qs = qs.filter(id=self.request.user.id)

        role = self.request.query_params.get("role")
        if role:
            qs = qs.filter(role=role)
        return qs.order_by('-id')

    # NOTE: get_queryset() above already scopes non-admin/editor users to
    # their own record, so retrieve/update/partial_update on someone else's
    # id will 404 via DRF's default get_object() — we don't leak existence
    # of other users' ids to non-privileged callers.

    # ── CHANGE: new method. Session-auth only: without this, users get logged
    #    out right after changing their own password. Harmless with JWT. ──
    def perform_update(self, serializer):
        instance = serializer.save()
        if (
            "password" in serializer.validated_data
            and instance.pk == self.request.user.pk
            and hasattr(self.request, "session")
        ):
            update_session_auth_hash(self.request, instance)

    @extend_schema(
        summary="Create an Admin, Editor, Teacher, or Non-Academic account (Admin only)",
        request=inline_serializer(
            name="AdminCreateUserRequest",
            fields={
                "email":      drf_serializers.EmailField(),
                "first_name": drf_serializers.CharField(),
                "last_name":  drf_serializers.CharField(),
                "phone":      drf_serializers.CharField(required=False),
                "role":       drf_serializers.ChoiceField(choices=["admin", "editor", "teacher", "non_academic"]),
                "password":   drf_serializers.CharField(required=False),
                "staff_profile": drf_serializers.DictField(required=False, help_text="Nested HR data for staff")
            }
        ),
        responses={201: UserSerializer}
    )
    def create(self, request, *args, **kwargs):
        if not is_admin(request.user):
            return Response({"error": "Only admins can create user accounts."}, status=403)

        data = request.data.copy()
        password     = data.pop("password", "ChangeMe123")
        profile_data = data.pop("staff_profile", None)

        user = User.objects.create_user(password=password, **data)

        if profile_data and user.role in ["teacher", "non_academic"]:
            from ..models import StaffProfile
            StaffProfile.objects.create(user=user, **profile_data)

        return Response(UserSerializer(user).data, status=201)

    def destroy(self, request, *args, **kwargs):
        if not is_admin(request.user):
            return Response({"error": "Only admins can deactivate accounts."}, status=403)
        obj           = self.get_object()
        obj.is_active = False
        obj.save(update_fields=["is_active"])
        return Response({"message": "User deactivated."})