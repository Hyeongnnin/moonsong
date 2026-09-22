# accounts/models.py
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from datetime import timedelta
import secrets
import uuid
import os


def _profile_image_upload_to(instance, filename):
    """Generate a unique path for uploaded profile images."""
    ext = os.path.splitext(filename)[1]
    return f"profile_images/{uuid.uuid4().hex}{ext}"


class User(AbstractUser):
    STATUS_CHOICES = (
        ("active", "Active"),
        ("withdrawn", "Withdrawn"),
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")

    # 닉네임 (화면에 표시되는 이름)
    nickname = models.CharField(max_length=50, null=True, blank=True)

    # 프로필 이미지: media/profile_images/ 아래에 저장
    profile_image = models.ImageField(upload_to=_profile_image_upload_to, null=True, blank=True)

    # 전화번호
    phone_number = models.CharField(max_length=20, null=True, blank=True)

    # ERD의 CreatedAt은 AbstractUser의 date_joined 그대로 사용
    # PasswordHash는 Django가 password 필드 + 해시로 관리

    def __str__(self):
        return self.nickname or self.username


class PasswordResetCode(models.Model):
    """비밀번호 재설정용 이메일 인증 코드.

    기존에는 username+email+nickname 일치만으로 비밀번호를 바꿀 수 있어
    본인 확인 없이 계정 탈취가 가능했다. 이제는 등록된 이메일로 발송한
    일회용 코드를 추가로 검증해야 재설정할 수 있다.
    """
    CODE_TTL_MINUTES = 10

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="password_reset_codes")
    code = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "code"])]

    @staticmethod
    def generate_code() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    def is_valid(self) -> bool:
        if self.used_at is not None:
            return False
        expires_at = self.created_at + timedelta(minutes=self.CODE_TTL_MINUTES)
        return timezone.now() <= expires_at

    def mark_used(self):
        self.used_at = timezone.now()
        self.save(update_fields=["used_at"])

    def __str__(self):
        return f"{self.user.username} - {self.created_at:%Y-%m-%d %H:%M}"
