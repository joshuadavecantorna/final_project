from django.urls import path

from . import views
from . import reporting

urlpatterns = [
    # Public / auth
    path("", views.home, name="home"),
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("health/", views.health, name="health"),

    # Student pages
    path("student/", views.student_dashboard, name="student_dashboard"),
    path("student/logs/", views.student_logs, name="student_logs"),
    path("student/submissions/", views.student_submissions, name="student_submissions"),
    path("student/profile/", views.student_profile, name="student_profile"),

    # Student JSON APIs (fetch targets)
    path("student/api/dashboard/", views.student_dashboard_api, name="student_dashboard_api"),
    path("student/api/logs/", views.student_logs_api, name="student_logs_api"),
    path(
        "student/api/logs/<int:pk>/delete/",
        views.student_log_delete_api,
        name="student_log_delete_api",
    ),
    path(
        "student/api/submissions/<int:pk>/delete/",
        views.student_submission_delete_api,
        name="student_submission_delete_api",
    ),

    # Advisor pages
    path("advisor/", views.advisor_dashboard, name="advisor_dashboard"),
    path("advisor/students/", views.advisor_students, name="advisor_students"),
    path("advisor/logs/", views.advisor_logs, name="advisor_logs"),
    path("advisor/submissions/", views.advisor_submissions, name="advisor_submissions"),

    # Advisor JSON APIs (fetch targets)
    path("advisor/api/dashboard/", views.advisor_dashboard_api, name="advisor_dashboard_api"),
    path("advisor/api/students/", views.advisor_students_api, name="advisor_students_api"),
    path(
        "advisor/api/logs/<int:pk>/review/",
        views.advisor_log_review_api,
        name="advisor_log_review_api",
    ),
    path(
        "advisor/api/submissions/<int:pk>/grade/",
        views.advisor_submission_grade_api,
        name="advisor_submission_grade_api",
    ),

    # Shared, ownership-checked submission endpoints
    path(
        "submissions/<int:pk>/detail/",
        views.submission_detail_api,
        name="submission_detail_api",
    ),
    path(
        "submissions/<int:pk>/download/",
        views.submission_download,
        name="submission_download",
    ),

    # Advisor reporting engine (PDF / CSV exports)
    path(
        "advisor/reports/<int:pk>/csv/",
        reporting.student_report_csv,
        name="student_report_csv",
    ),
    path(
        "advisor/reports/<int:pk>/pdf/",
        reporting.student_report_pdf,
        name="student_report_pdf",
    ),
]
