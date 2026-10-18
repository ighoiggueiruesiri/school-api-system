from rest_framework import serializers
from django.contrib.auth import get_user_model
# ── CHANGE: imports for password strength validation ──
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from ...models import StaffProfile
from .staff_profile import StaffProfileSerializer

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    staff_profile = StaffProfileSerializer(required=False)

    # ── CHANGE: write-only password fields. They show up in Swagger as normal
    #    request fields (PUT and PATCH) and are never returned in responses. ──
    password = serializers.CharField(
        write_only=True, required=False, trim_whitespace=False,
        style={"input_type": "password"},
        help_text="New password. Send old_password too when changing your own.",
    )
    old_password = serializers.CharField(
        write_only=True, required=False, trim_whitespace=False,
        style={"input_type": "password"},
        help_text="Current password (only needed when changing your own password).",
    )

    class Meta:
        model  = User
        fields = [
            "id", "email", "first_name", "last_name",
            "phone", "role", "profile_photo",
            "date_joined", "is_active",
            "staff_profile",
            "password", "old_password",          # ── CHANGE: added
        ]
        read_only_fields = ["id", "role", "date_joined"]

    # ── CHANGE: new method. Permission + strength checks for password updates ──
    def validate(self, attrs):
        password = attrs.get("password")
        old      = attrs.pop("old_password", None)   # never passed on to update()

        # Not a password change (or creating): nothing to check
        if password is None or self.instance is None:
            return attrs

        actor    = getattr(self.context.get("request"), "user", None)
        is_admin = bool(actor and (actor.role == "admin" or actor.is_superuser))

        if actor and actor.pk == self.instance.pk:
            # Changing your own password: must prove you know the current one
            if not old or not self.instance.check_password(old):
                raise serializers.ValidationError({"old_password": "Current password is incorrect."})
        elif not is_admin:
            # Resetting someone else's password: admins only
            raise serializers.ValidationError({"password": "Only admins can reset another user's password."})

        try:
            validate_password(password, self.instance)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})

        return attrs

    def update(self, instance, validated_data):
        profile_data = validated_data.pop("staff_profile", None)
        password     = validated_data.pop("password", None)   # ── CHANGE: pulled out so it isn't set raw

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # ── CHANGE: hash the password properly ──
        if password:
            instance.set_password(password)

        instance.save()

        if profile_data is not None and instance.role in ["teacher", "non_academic"]:
            StaffProfile.objects.update_or_create(user=instance, defaults=profile_data)

        return instance