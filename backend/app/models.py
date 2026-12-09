"""Domain models for the OJT Manager.

Schema is normalised to Third Normal Form (3NF):
  * every table has a single-column primary key,
  * all non-key attributes depend on the whole key and nothing but the key,
  * no repeating groups are stored; logs and submissions live in their own
    child tables linked by foreign keys.
"""
from __future__ import annotations

import os
from datetime import date

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from .validators import validate_pdf_upload

STATUS_PENDING = "PENDING"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"

STATUS_CHOICES = [
    (STATUS_PENDING, "Pending"),
    (STATUS_APPROVED, "Approved"),
    (STATUS_REJECTED, "Rejected"),
]

RISK_LOW = "low"
RISK_MEDIUM = "medium"
RISK_HIGH = "high"


class User(AbstractUser):
    """Single auth table for every role, distinguished by ``role`` (3NF)."""

    class Role(models.TextChoices):
        STUDENT = "STUDENT", "Student Trainee"
        ADVISOR = "ADVISOR", "Faculty Advisor / Industry Mentor"
        ADMIN = "ADMIN", "Administrator"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT)

    REQUIRED_FIELDS = ["email"]

    @property
    def full_name(self) -> str:
        return self.get_full_name() or self.username

    @property
    def is_student(self) -> bool:
        return self.role == self.Role.STUDENT

    @property
    def is_advisor(self) -> bool:
        return self.role == self.Role.ADVISOR

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.username} ({self.get_role_display()})"


class StudentProfile(models.Model):
    """Placement record for a student trainee. One-to-one with ``User``."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="student_profile",
        limit_choices_to={"role": "STUDENT"},
    )
    student_number = models.CharField(max_length=20, unique=True)
    program = models.CharField(max_length=120)
    company = models.CharField(max_length=150)
    industry_mentor = models.CharField(max_length=120, blank=True)
    advisor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="advisees",
        limit_choices_to={"role": "ADVISOR"},
    )
    required_hours = models.PositiveIntegerField(default=486)
    start_date = models.DateField()
    end_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student_number"]
        indexes = [
            models.Index(fields=["advisor"]),
            models.Index(fields=["start_date", "end_date"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")),
                name="profile_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(required_hours__gt=0),
                name="profile_required_hours_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.student_number} - {self.user.full_name}"

    # -- Aggregations -------------------------------------------------------
    def hours_by_status(self) -> dict[str, float]:
        """Return rendered hours grouped by review status (single query)."""
        rows = self.daily_logs.values("status").annotate(total=Sum("hours_rendered"))
        totals = {STATUS_PENDING: 0.0, STATUS_APPROVED: 0.0, STATUS_REJECTED: 0.0}
        for row in rows:
            totals[row["status"]] = float(row["total"] or 0)
        return totals

    @property
    def approved_hours(self) -> float:
        return float(self.hours_by_status()[STATUS_APPROVED])

    @property
    def pending_hours(self) -> float:
        return float(self.hours_by_status()[STATUS_PENDING])

    @property
    def rejected_hours(self) -> float:
        return float(self.hours_by_status()[STATUS_REJECTED])

    @property
    def progress_percent(self) -> float:
        if not self.required_hours:
            return 0.0
        return round(min(self.approved_hours / self.required_hours * 100, 100.0), 2)

    @property
    def remaining_hours(self) -> float:
        return max(float(self.required_hours) - self.approved_hours, 0.0)

    def expected_hours_to_date(self, today: date | None = None) -> float:
        """Linear target of hours the trainee should have rendered by today."""
        today = today or date.today()
        if today <= self.start_date:
            return 0.0
        if today >= self.end_date:
            return float(self.required_hours)
        span = (self.end_date - self.start_date).days
        if span <= 0:
            return float(self.required_hours)
        elapsed = (today - self.start_date).days
        return round(self.required_hours * elapsed / span, 2)

    def risk_status(
        self,
        approved_hours: float | None = None,
        pending_logs: int | None = None,
        rejected_submissions: int | None = None,
    ) -> str:
        """Derive a LOW / MEDIUM / HIGH risk flag for advisor dashboards."""
        if approved_hours is None:
            approved_hours = self.approved_hours
        if pending_logs is None:
            pending_logs = self.daily_logs.filter(status=STATUS_PENDING).count()
        if rejected_submissions is None:
            rejected_submissions = self.submissions.filter(status=STATUS_REJECTED).count()

        expected = self.expected_hours_to_date()
        if expected <= 0:
            return RISK_LOW
        ratio = approved_hours / expected

        if ratio < 0.6 or pending_logs >= 6 or rejected_submissions >= 2:
            return RISK_HIGH
        if ratio < 0.9 or pending_logs >= 3 or rejected_submissions >= 1:
            return RISK_MEDIUM
        return RISK_LOW

    def get_absolute_url(self) -> str:
        return reverse("student_dashboard")


def submission_upload_path(instance: "Submission", filename: str) -> str:
    """Store uploads under a per-student folder with a sanitised filename."""
    from django.utils.text import get_valid_filename

    safe_name = get_valid_filename(os.path.basename(filename))
    return f"submissions/{instance.student.student_number}/{timezone.now():%Y/%m}/{safe_name}"


class DailyLog(models.Model):
    """A single day of rendered OJT hours plus the trainee's task narrative."""

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name="daily_logs",
    )
    work_date = models.DateField()
    clock_in = models.DateTimeField()
    clock_out = models.DateTimeField()
    hours_rendered = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        editable=False,
        validators=[MinValueValidator(0)],
    )
    tasks = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    remarks = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_logs",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "-clock_in"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "work_date"],
                name="uniq_log_per_student_per_day",
            ),
            models.CheckConstraint(
                condition=models.Q(clock_out__gt=models.F("clock_in")),
                name="log_clock_out_after_clock_in",
            ),
        ]
        indexes = [
            models.Index(fields=["student", "status"]),
            models.Index(fields=["student", "work_date"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"{self.student.student_number} {self.work_date} ({self.hours_rendered}h)"

    def compute_hours(self) -> float:
        if not self.clock_in or not self.clock_out:
            return 0.0
        seconds = (self.clock_out - self.clock_in).total_seconds()
        return round(seconds / 3600, 2)

    def save(self, *args, **kwargs):
        # Automated hour calculation lives in the ORM layer (never trusted
        # from the client). Clock values are authoritative.
        self.hours_rendered = self.compute_hours()
        super().save(*args, **kwargs)

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.clock_in and self.clock_out and self.clock_out <= self.clock_in:
            errors["clock_out"] = "Clock-out must be later than clock-in."
        if (
            self.clock_in
            and self.clock_out
            and (self.clock_out - self.clock_in).total_seconds() > 16 * 3600
        ):
            errors["clock_out"] = "A single log may not exceed 16 hours."
        if self.work_date and self.student_id:
            if not (self.student.start_date <= self.work_date <= self.student.end_date):
                errors["work_date"] = "Work date must fall inside the OJT placement period."
        if errors:
            raise ValidationError(errors)

    @property
    def can_be_reviewed(self) -> bool:
        return self.status == STATUS_PENDING


class Submission(models.Model):
    """Weekly PDF reports and capstone milestone submissions, with grading."""

    class Kind(models.TextChoices):
        WEEKLY = "WEEKLY", "Weekly PDF Report"
        MILESTONE = "MILESTONE", "Capstone Milestone"

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.WEEKLY)
    week_number = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Required for weekly reports; leave blank for milestones.",
    )
    title = models.CharField(max_length=150)
    file = models.FileField(
        upload_to=submission_upload_path,
        validators=[validate_pdf_upload],
    )
    file_size = models.PositiveIntegerField(default=0, editable=False)
    mime_type = models.CharField(max_length=100, blank=True, editable=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Grade from 0 to 100.",
    )
    feedback = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_submissions",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            # MySQL treats NULL week_numbers as distinct, so multiple milestones
            # (week_number = NULL) remain allowed while duplicate weekly reports
            # for the same week are blocked.
            models.UniqueConstraint(
                fields=["student", "kind", "week_number"],
                name="uniq_submission_week",
            ),
        ]
        indexes = [
            models.Index(fields=["student", "status"]),
            models.Index(fields=["kind", "status"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"{self.student.student_number} - {self.title}"

    def save(self, *args, **kwargs):
        if self.file and hasattr(self.file, "size"):
            self.file_size = self.file.size or 0
        if not self.mime_type:
            self.mime_type = "application/pdf"
        super().save(*args, **kwargs)

    @property
    def is_weekly(self) -> bool:
        return self.kind == self.Kind.WEEKLY

    @property
    def file_size_display(self) -> str:
        size = self.file_size or 0
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.2f} MB"

    def get_download_url(self) -> str:
        return reverse("submission_download", args=[self.pk])


class AuditLog(models.Model):
    """Immutable security audit trail for privileged administrative actions.

    Records who performed what action, on which path, from which IP, and when.
    Append-only by design: there are no update/delete pathways on this model.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    action = models.CharField(max_length=10)  # POST / PUT / DELETE / PATCH
    path = models.CharField(max_length=300)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.action} {self.path} @ {self.created_at}"


def compute_risk(profile: StudentProfile, approved_hours: float, pending_logs: int,
                 rejected_submissions: int = 0) -> str:
    return profile.risk_status(
        approved_hours=approved_hours,
        pending_logs=pending_logs,
        rejected_submissions=rejected_submissions,
    )
