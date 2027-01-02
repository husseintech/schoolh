from django.apps import AppConfig


class SchoolConfig(AppConfig):
    name = 'school'

    def ready(self):
        # Register optional models kept outside the legacy large models module.
        from . import public_models  # noqa: F401
        from . import teacher_records_models  # noqa: F401
        from . import supervisor_followup_models  # noqa: F401
        from . import app_models  # noqa: F401
        from . import online_exam_models  # noqa: F401
        from . import push  # noqa: F401  (connects the notification push signal)

        # Keep existing URL names while extending selected legacy views safely.
        from . import views
        from .public_views import school_info_view
        from .academic_report_views import academic_achievement_report
        from .supervisor_followup_views import (
            supervisor_visit_list,
            supervisor_visit_report,
            supervisor_visits_report,
        )
        views.school_info_view = school_info_view
        views.academic_achievement_report = academic_achievement_report
        views.supervisor_visit_list = supervisor_visit_list
        views.supervisor_visit_report = supervisor_visit_report
        views.supervisor_visits_report = supervisor_visits_report
