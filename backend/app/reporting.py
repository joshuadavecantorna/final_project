"""Downloadable PDF / CSV reports for advisor dashboards.

Generates a per-student OJT hour summary (PDF via ReportLab, or CSV fallback)
from the same ORM aggregations used by the dashboard APIs.
"""
from __future__ import annotations

import csv
from io import BytesIO, StringIO

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404

from .models import STATUS_APPROVED, StudentProfile


def _advisor_can_access(request, profile: StudentProfile) -> bool:
    user = request.user
    if user.is_superuser or getattr(user, "role", None) == "ADMIN":
        return True
    if getattr(user, "role", None) == "ADVISOR":
        return profile.advisor_id == user.pk
    return False


@login_required
def student_report_csv(request, pk: int):
    profile = get_object_or_404(StudentProfile, pk=pk)
    if not _advisor_can_access(request, profile):
        return HttpResponseForbidden("You cannot export this student's report.")

    logs = profile.daily_logs.filter(status=STATUS_APPROVED).order_by("work_date")

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Student Number", "Name", "Program", "Company", "Work Date",
         "Clock In", "Clock Out", "Hours", "Tasks"]
    )
    for log in logs:
        writer.writerow(
            [
                profile.student_number,
                profile.user.full_name,
                profile.program,
                profile.company,
                log.work_date.isoformat(),
                log.clock_in.strftime("%H:%M"),
                log.clock_out.strftime("%H:%M"),
                float(log.hours_rendered),
                log.tasks,
            ]
        )
    writer.writerow([])
    writer.writerow(["TOTAL APPROVED HOURS", round(profile.approved_hours, 2)])
    writer.writerow(["REQUIRED HOURS", profile.required_hours])
    writer.writerow(["REMAINING HOURS", round(profile.remaining_hours, 2)])
    writer.writerow(["PROGRESS PERCENT", f"{profile.progress_percent}%"])
    writer.writerow(["RISK STATUS", profile.risk_status().upper()])

    response = HttpResponse(buf.getvalue(), content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="ojt_report_{profile.student_number}.csv"'
    )
    return response


@login_required
def student_report_pdf(request, pk: int):
    profile = get_object_or_404(StudentProfile, pk=pk)
    if not _advisor_can_access(request, profile):
        return HttpResponseForbidden("You cannot export this student's report.")

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas
    except ImportError:
        return HttpResponse(
            "ReportLab not installed. Run: pip install reportlab",
            status=501,
        )

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    # Header
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, height - 20 * mm, "OJT Hours Report")
    c.setFont("Helvetica", 10)
    c.drawString(
        20 * mm,
        height - 30 * mm,
        f"Student: {profile.user.full_name} ({profile.student_number})",
    )
    c.drawString(
        20 * mm,
        height - 38 * mm,
        f"Program: {profile.program} | Company: {profile.company}",
    )
    c.drawString(
        20 * mm,
        height - 46 * mm,
        f"Advisor: {profile.advisor.full_name}",
    )
    c.drawString(
        20 * mm,
        height - 54 * mm,
        f"Placement: {profile.start_date} to {profile.end_date}",
    )
    c.drawString(
        20 * mm,
        height - 62 * mm,
        f"Generated: {__import__('django.utils.timezone', fromlist=['now']).now().date().isoformat()}",
    )

    # Approved daily logs
    y = height - 80 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Approved Daily Logs")
    y -= 8 * mm
    c.setFont("Helvetica", 8)
    logs = profile.daily_logs.filter(status=STATUS_APPROVED).order_by("work_date")
    for log in logs:
        c.drawString(
            20 * mm,
            y,
            f"{log.work_date}  {log.clock_in:%H:%M}-{log.clock_out:%H:%M}  "
            f"{log.hours_rendered}h  {log.tasks[:60]}",
        )
        y -= 5.5 * mm
        if y < 20 * mm:
            c.showPage()
            y = height - 20 * mm
            c.setFont("Helvetica", 8)

    y -= 4 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Summary")
    y -= 7 * mm
    c.setFont("Helvetica", 10)
    c.drawString(
        20 * mm,
        y,
        f"Approved hours: {profile.approved_hours} / {profile.required_hours}",
    )
    y -= 6 * mm
    c.drawString(
        20 * mm,
        y,
        f"Remaining: {profile.remaining_hours}h  |  Progress: {profile.progress_percent}%  "
        f"|  Risk: {profile.risk_status().upper()}",
    )

    c.showPage()
    c.save()
    buf.seek(0)

    response = FileResponse(
        buf,
        as_attachment=True,
        filename=f"ojt_report_{profile.student_number}.pdf",
        content_type="application/pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; object-src 'none'"
    return response
