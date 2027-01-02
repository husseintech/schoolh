from django.urls import path
from django.views.generic import TemplateView
from . import views, certificate_views
from . import visit_drive_views
from . import student_assistant_views
from . import curriculum_assistant_views
from . import curriculum_lessons_views
from . import social_committee_views
from . import attendance_followup
from . import eschool_sync, birthdays, student_report, marks, marks_reports, results_sheet, marks_teachers, student_certificates, marks_reminder, marks_register, preschool_certificates, certificate_signature
from . import registers_views
from . import exam_writer_views
from . import level_analytics_views
from . import lateness_reports
from . import kindergarten_visit_views
from . import support_education_views
from . import pwa_views
from . import attention
from . import directorate_reports
from . import parent_messages
from . import exam_halls
from . import online_exams

urlpatterns = [
    path('privacy/', TemplateView.as_view(template_name='school/privacy.html'), name='privacy_policy'),
    path('', views.home, name='home'),
    path('parent-messages/send/', parent_messages.send, name='parent_message_send'),
    path('parent-messages/manage/', parent_messages.manage, name='parent_messages_manage'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/attention/', attention.attention_report, name='attention_report'),
    path('support-education/', support_education_views.support_dashboard, name='support_dashboard'),
    path('support-education/attendance/', support_education_views.support_teacher_attendance, name='support_teacher_attendance'),
    path('support-education/admin-attendance/', support_education_views.admin_support_teacher_attendance, name='admin_support_teacher_attendance'),
    path('support-education/admin-attendance/full/', support_education_views.admin_support_teacher_attendance_full, name='admin_support_teacher_attendance_full'),
    path('support-education/manage/', support_education_views.support_teacher_manage, name='support_teacher_manage'),
    path('support-education/manage/<int:teacher_id>/edit/', support_education_views.support_teacher_edit, name='support_teacher_edit'),
    path('support-education/manage/<int:teacher_id>/delete/', support_education_views.support_teacher_delete, name='support_teacher_delete'),
    path('support-education/assignments/', support_education_views.support_assignment_list, name='support_assignment_list'),
    path('support-education/reports/', support_education_views.support_reports, name='support_reports'),
    path('online-exams/', online_exams.home, name='etest_home'),
    path('online-exams/new/', online_exams.edit, name='etest_new'),
    path('online-exams/<int:exam_id>/edit/', online_exams.edit, name='etest_edit'),
    path('online-exams/<int:exam_id>/preview/', online_exams.preview, name='etest_preview'),
    path('online-exams/<int:exam_id>/preview/step/', online_exams.preview_step, name='etest_preview_step'),
    path('online-exams/<int:exam_id>/delete/', online_exams.delete, name='etest_delete'),
    path('online-exams/<int:exam_id>/results/', online_exams.results, name='etest_results'),
    path('online-exams/<int:exam_id>/results/excel/', online_exams.export, name='etest_export'),
    path('online-exams/<int:exam_id>/results/<int:attempt_id>/', online_exams.answers, name='etest_answers'),
    path('online-exams/<int:exam_id>/results/<int:attempt_id>/reset/', online_exams.reset, name='etest_reset'),
    path('online-exams/<int:exam_id>/take/', online_exams.take, name='etest_take'),
    path('online-exams/<int:exam_id>/step/', online_exams.step, name='etest_step'),
    path('exams/write/', exam_writer_views.exam_writer, name='exam_writer'),
    path('exams/write/bank/', exam_writer_views.exam_question_bank, name='exam_question_bank'),
    path('exams/write/<int:paper_id>/duplicate/', exam_writer_views.exam_paper_duplicate, name='exam_paper_duplicate'),
    path('exams/fonts/upload/', exam_writer_views.exam_font_upload, name='exam_font_upload'),
    path('exams/write/<int:paper_id>/edit/', exam_writer_views.exam_writer_edit, name='exam_writer_edit'),
    path('exams/write/<int:paper_id>/delete/', exam_writer_views.exam_paper_delete, name='exam_paper_delete'),
    path('exams/write/<int:paper_id>/print/', exam_writer_views.exam_paper_print, name='exam_paper_print'),
    path('registers/', registers_views.registers_home, name='registers_home'),
    path('registers/library/', registers_views.library_register, name='library_register'),
    path('registers/library/<int:loan_id>/return/', registers_views.library_return, name='library_return'),
    path('registers/library/<int:loan_id>/delete/', registers_views.library_delete, name='library_delete'),
    path('registers/library/report/<str:report_type>/', registers_views.library_report, name='library_report'),
    path('registers/lab/<str:register_type>/', registers_views.lab_register, name='lab_register'),
    path('registers/lab/entry/<int:entry_id>/delete/', registers_views.lab_register_delete, name='lab_register_delete'),
    path('health-committee/', views.health_committee_dashboard, name='health_committee_dashboard'),
    path('health-committee/forms/', views.health_committee_official_forms, name='health_committee_official_forms'),
    path('health-committee/forms/<slug:form_key>/records/', views.health_committee_official_form_records, name='health_committee_official_form_records'),
    path('health-committee/forms/record/<int:entry_id>/files/upload/', views.health_committee_official_form_file_upload, name='health_committee_official_form_file_upload'),
    path('health-committee/forms/<slug:form_key>/plan/upload/', views.health_committee_plan_upload, name='health_committee_plan_upload'),
    path('health-committee/forms/plan/<int:plan_id>/open/', views.health_committee_plan_open, name='health_committee_plan_open'),
    path('health-committee/forms/files/<int:file_id>/open/', views.health_committee_official_form_file_open, name='health_committee_official_form_file_open'),
    path('health-committee/forms/<slug:form_key>/add/', views.health_committee_official_form_add, name='health_committee_official_form_add'),
    path('health-committee/forms/record/<int:entry_id>/edit/', views.health_committee_official_form_edit, name='health_committee_official_form_edit'),
    path('health-committee/forms/signatures/', views.health_committee_signature_settings, name='health_committee_signature_settings'),
    path('health-committee/add/', views.health_committee_record_add, name='health_committee_record_add'),
    path('health-committee/<int:record_id>/edit/', views.health_committee_record_edit, name='health_committee_record_edit'),
    path('health-committee/<int:record_id>/delete/', views.health_committee_record_delete, name='health_committee_record_delete'),
    path('student-assistant/ask/', student_assistant_views.student_assistant_ask, name='student_assistant_ask'),
    path('student-assistant/admin/', student_assistant_views.student_assistant_admin, name='student_assistant_admin'),
    path('curriculum-assistant/', curriculum_assistant_views.curriculum_assistant_home, name='curriculum_assistant'),
    path('curriculum-assistant/ask/', curriculum_assistant_views.curriculum_assistant_ask, name='curriculum_assistant_ask'),
    path('curriculum-assistant/conversations/<int:conversation_id>/', curriculum_assistant_views.curriculum_conversation, name='curriculum_conversation'),
    path('curriculum-assistant/pages/<int:page_id>/', curriculum_assistant_views.curriculum_source_page, name='curriculum_source_page'),
    path('curriculum-assistant/manage/', curriculum_assistant_views.curriculum_assistant_manage, name='curriculum_assistant_manage'),
    path('curriculum-assistant/admin/', curriculum_assistant_views.curriculum_assistant_admin, name='curriculum_assistant_admin'),
    path('curriculum-assistant/admin/lessons/<int:lesson_id>/content/publish/', curriculum_assistant_views.curriculum_content_publish, name='curriculum_content_publish'),
    path('curriculum-assistant/admin/lessons/<int:lesson_id>/', curriculum_assistant_views.curriculum_lesson_admin, name='curriculum_lesson_admin'),
    path('curriculum-assistant/lessons/', curriculum_lessons_views.curriculum_lessons_hub, name='curriculum_lessons_hub'),
    path('curriculum-assistant/lessons/<int:lesson_id>/', curriculum_lessons_views.curriculum_lesson_student, name='curriculum_lesson_student'),
    path('curriculum-assistant/worksheets/', curriculum_lessons_views.curriculum_worksheets_manage, name='curriculum_worksheets_manage'),
    path('curriculum-assistant/worksheets/<int:worksheet_id>/', curriculum_lessons_views.curriculum_worksheet_detail, name='curriculum_worksheet_detail'),
    path('curriculum-assistant/worksheets/<int:worksheet_id>/submit/', curriculum_lessons_views.curriculum_worksheet_submit, name='curriculum_worksheet_submit'),
    path('curriculum-assistant/worksheets/<int:worksheet_id>/file/', curriculum_lessons_views.curriculum_worksheet_file, name='curriculum_worksheet_file'),
    path('curriculum-assistant/submissions/<int:submission_id>/file/', curriculum_lessons_views.curriculum_submission_file, name='curriculum_submission_file'),
    path('curriculum-assistant/admin/sources/<int:source_id>/pdf/start/', curriculum_assistant_views.curriculum_pdf_upload_start, name='curriculum_pdf_upload_start'),
    path('curriculum-assistant/admin/sources/<int:source_id>/pdf/chunk/', curriculum_assistant_views.curriculum_pdf_upload_chunk, name='curriculum_pdf_upload_chunk'),
    path('login-report/', views.login_report, name='login_report'),
    path('login-report/<int:user_id>/', views.login_report_detail, name='login_report_detail'),
    path('audit-log/', views.audit_log_list, name='audit_log_list'),

    # Students
    path('students/', views.student_list, name='student_list'),
    path('students/exit-cards/', views.student_exit_cards, name='student_exit_cards'),
    path('students/exam-halls/', exam_halls.exam_halls, name='exam_halls'),
    path('students/reorder-manual/', views.reorder_students_manually, name='reorder_students_manually'),
    path('students/add/', views.add_student, name='add_student'),
    path('students/<int:student_id>/edit/', views.edit_student, name='edit_student'),
    path('students/<int:student_id>/delete/', views.delete_student, name='delete_student'),
    path('students/<int:student_id>/notes/', views.student_notes, name='student_notes'),
    path('students/<int:student_id>/detail/', views.student_detail, name='student_detail'),
    path('students/<int:student_id>/report/', views.student_report, name='student_report'),
    path('students/<int:student_id>/reset-password/', views.reset_student_password, name='reset_student_password'),

    # Student discipline (warnings & guardian summons)
    path('students/discipline/', views.student_discipline, name='student_discipline'),
    path('students/<int:student_id>/warning/add/', views.add_student_warning, name='add_student_warning'),
    path('students/<int:student_id>/summons/add/', views.add_guardian_summons, name='add_guardian_summons'),
    path('warnings/<int:warning_id>/print/', views.print_student_warning, name='print_student_warning'),
    path('summons/<int:summons_id>/print/', views.print_guardian_summons, name='print_guardian_summons'),
    path('warnings/print-all/', views.print_all_warnings, name='print_all_warnings'),
    path('summons/print-all/', views.print_all_summons, name='print_all_summons'),

    # Excel Import/Export
    path('students/download-template/', views.download_student_template, name='download_student_template'),
    path('students/import/', views.import_students, name='import_students'),
    path('students/reorder-from-excel/', views.reorder_students_from_excel, name='reorder_students_from_excel'),
    path('students/check-missing-ids/', views.check_missing_student_ids, name='check_missing_student_ids'),
    path('students/delete-missing-from-excel/', views.delete_students_missing_from_excel, name='delete_students_missing_from_excel'),
    path('students/export/', views.export_students, name='export_students'),

    # Notes
    path('notes/add/', views.add_note, name='add_note'),
    path('notes/add/<int:student_id>/', views.add_note, name='add_note_with_student'),
    path('notes/', views.note_list, name='note_list'),
    path('notes/print/', views.print_notes_report, name='print_all_notes'),
    path('notes/<int:note_id>/print/', views.print_notes_report, name='print_single_note'),
    path('students/<int:student_id>/notes/print/', views.print_notes_report, name='print_student_notes'),

    # Teachers
    path('teachers/', views.teacher_list, name='teacher_list'),
    path('teachers/template/', views.download_teacher_template, name='download_teacher_template'),
    path('teachers/import/', views.import_teachers, name='import_teachers'),
    path('teachers/add/', views.add_teacher, name='add_teacher'),
    path('teachers/<int:teacher_id>/edit/', views.edit_teacher, name='edit_teacher'),
    path('teachers/<int:teacher_id>/delete/', views.delete_teacher, name='delete_teacher'),
    path('teachers/<int:teacher_id>/notes/', views.teacher_notes, name='teacher_notes'),
    path('teachers/<int:teacher_id>/notes/add/', views.add_teacher_note, name='add_teacher_note'),
    path('teachers/<int:teacher_id>/detail/', views.teacher_detail, name='teacher_detail'),
    path('teachers/<int:teacher_id>/reset-password/', views.reset_teacher_password, name='reset_teacher_password'),
    path('teachers/report/', views.teachers_report, name='teachers_report'),
    path('teachers/cards/', views.teacher_cards_report, name='teacher_cards_report'),
    path('teachers/attendance-register/', views.attendance_register, name='attendance_register'),
    path('teachers/attendance-register/cover/', views.attendance_register_cover, name='attendance_register_cover'),
    path('teachers/attendance-register/print/', views.attendance_register_print, name='attendance_register_print'),
    path('teachers/grade-register/', views.grade_register, name='grade_register'),
    path('teachers/grade-register/cover/', views.grade_register_cover, name='grade_register_cover'),
    path('teachers/grade-register/print/', views.grade_register_print, name='grade_register_print'),
    path('teachers/grade-register/print/detailed/', views.grade_register_detailed_print, name='grade_register_detailed_print'),
    path('teachers/followup-register/', attendance_followup.followup_register, name='followup_register'),
    path('teachers/followup-register/missing-teachers/', attendance_followup.followup_register_missing_teachers, name='followup_register_missing_teachers'),
    path('teachers/social-committee/', social_committee_views.social_committee, name='social_committee'),
    path('teachers/social-committee/report/', social_committee_views.social_committee_report, name='social_committee_report'),
    path('teachers/social-committee/expenses/<int:expense_id>/', social_committee_views.social_committee_expense, name='social_committee_expense'),
    path('notes/report/', views.notes_report, name='notes_report'),

    # Classes
    path('classes/', views.class_list, name='class_list'),
    path('classes/add/', views.add_class, name='add_class'),
    path('classes/<int:class_id>/delete/', views.delete_class, name='delete_class'),

    # Subjects
    path('subjects/', views.subject_list, name='subject_list'),
    path('subjects/add/', views.add_subject, name='add_subject'),
    path('subjects/<int:subject_id>/delete/', views.delete_subject, name='delete_subject'),

    # Announcements
    path('announcements/', views.announcement_list, name='announcement_list'),
    path('ad-studio/birthdays/', birthdays.studio_birthdays, name='studio_birthdays'),
    path('students/report/', student_report.student_report, name='student_report'),
    path('students/<int:student_id>/marks/', marks.student_marks_report, name='student_marks_report'),
    path('marks/', marks_reports.marks_hub, name='marks_hub'),
    path('marks/register/', marks_register.marks_register, name='marks_register'),
    path('marks/register/<int:class_id>/save/', marks_register.marks_register_save, name='marks_register_save'),
    path('marks/teachers/', marks_teachers.marks_teachers, name='marks_teachers'),
    path('marks/remind/', marks_reminder.marks_remind, name='marks_remind'),
    path('marks/results-sheet/', results_sheet.results_sheets, name='results_sheets'),
    path('marks/results-sheet/bulk/', results_sheet.results_sheets_bulk, name='results_sheets_bulk'),
    path('marks/results-sheet/<int:class_id>/', results_sheet.results_sheet, name='results_sheet'),
    path('marks/results-sheet/<int:class_id>/save/', results_sheet.results_sheet_save, name='results_sheet_save'),
    path('marks/results-sheet/<int:class_id>/decisions/', results_sheet.results_decisions, name='results_decisions'),
    path('marks/certificates/signature/', certificate_signature.certificate_signature_save, name='certificate_signature_save'),
    path('marks/certificates/', student_certificates.certificates_hub, name='certificates_hub'),
    path('marks/certificates/<int:class_id>/<int:semester>/', student_certificates.certificates_class, name='certificates_class'),
    path('marks/certificates/<int:class_id>/<int:semester>/print/', student_certificates.certificates_print, name='certificates_print'),
    path('marks/missing/', marks.marks_missing, name='marks_missing'),
    path('my-marks/', marks.my_marks, name='my_marks'),
    path('marks/top/', marks_reports.marks_top, name='marks_top'),
    path('marks/lower/', marks_reports.marks_lower, name='marks_lower'),
    path('marks/nominate/', marks_reports.marks_nominate, name='marks_nominate'),
    path('announcements/add/', views.add_announcement, name='add_announcement'),
    path('announcements/<int:announcement_id>/delete/', views.delete_announcement, name='delete_announcement'),

    # Agenda
    path('agenda/', views.agenda_list, name='agenda_list'),
    path('agenda/add/', views.add_agenda, name='add_agenda'),
    path('agenda/<int:agenda_id>/edit/', views.edit_agenda, name='edit_agenda'),
    path('agenda/<int:agenda_id>/complete/', views.complete_agenda, name='complete_agenda'),
    path('agenda/<int:agenda_id>/uncomplete/', views.uncomplete_agenda, name='uncomplete_agenda'),
    path('agenda/<int:agenda_id>/delete/', views.delete_agenda, name='delete_agenda'),

    # Student Leave
    path('leaves/', views.leave_list, name='leave_list'),
    path('leaves/add/', views.add_leave, name='add_leave'),
    path('leaves/add/<int:student_id>/', views.add_leave, name='add_leave_with_student'),
    path('leaves/<int:leave_id>/delete/', views.delete_leave, name='delete_leave'),

    # Student Levels
    path('levels/', views.student_level_list, name='student_level_list'),
    path('levels/add/', views.add_student_level, name='add_student_level'),
    path('levels/bulk-add/', views.bulk_add_student_level, name='bulk_add_student_level'),
    path('levels/teacher-report/', views.teacher_levels_report, name='teacher_levels_report'),
    path('levels/analytics/', level_analytics_views.student_levels_analytics, name='student_levels_analytics'),
    path('levels/analytics/report/', level_analytics_views.student_levels_analytics_report, name='student_levels_analytics_report'),
    path('levels/analytics/print-all/', level_analytics_views.student_levels_print_all, name='student_levels_print_all'),
    path('levels/analytics/ai/', level_analytics_views.student_levels_ai_analysis, name='student_levels_ai_analysis'),

    # Exam Analysis
    path('exam-analysis/', views.exam_analysis_list, name='exam_analysis_list'),
    path('exam-analysis/add/', views.add_exam_analysis, name='add_exam_analysis'),
    path('exam-analysis/<int:analysis_id>/report/', views.exam_analysis_report, name='exam_analysis_report'),
    path('exam-analysis/<int:analysis_id>/delete/', views.delete_exam_analysis, name='delete_exam_analysis'),
    path('exam-analysis/teacher-batch-report/', views.exam_analysis_teacher_batch_report, name='exam_analysis_teacher_batch_report'),

    # Wardens / Janitors
    path('wardens/', views.warden_list, name='warden_list'),
    path('wardens/add/', views.warden_add, name='warden_add'),
    path('wardens/<int:warden_id>/edit/', views.warden_edit, name='warden_edit'),
    path('wardens/<int:warden_id>/delete/', views.warden_delete, name='warden_delete'),
    path('wardens/followup/', views.warden_followup_list, name='warden_followup_list'),
    path('wardens/followup/save/', views.warden_followup_save, name='warden_followup_save'),
    path('wardens/followup/delete/', views.warden_followup_delete, name='warden_followup_delete'),
    path('wardens/reports/', views.warden_followup_report, name='warden_followup_report'),
    path('wardens/messages/', views.warden_messages, name='warden_messages'),

    # Messages
    path('messages/', views.message_list, name='message_list'),
    path('messages/send/', views.send_message, name='send_message'),
    path('messages/send/<int:user_id>/', views.send_message, name='send_message_to'),
    path('messages/report/', views.messages_report, name='messages_report'),
    path('messages/sent/', views.sent_messages, name='sent_messages'),
    path('messages/<int:message_id>/read/', views.read_message, name='read_message'),
    path('messages/<int:message_id>/delete/', views.delete_message, name='delete_message'),
    path('messages/delete-all-sent/', views.delete_all_sent_messages, name='delete_all_sent_messages'),
    path('messages/delete-all-received/', views.delete_all_received_messages, name='delete_all_received_messages'),
    path('messages/delete-all/', views.delete_all_messages, name='delete_all_messages'),
    path('messages/student/', views.student_messages, name='student_messages'),
    path('student/absence-report/', views.student_absence_report, name='student_absence_report'),
    path('survey/', views.survey_form, name='survey_form'),
    path('survey/report/', views.survey_report, name='survey_report'),
    path('survey/stats/', views.survey_stats, name='survey_stats'),
    path('survey/stats/print/<str:mode>/', views.survey_stats_print, name='survey_stats_print'),
    path('survey/stats/followup/save/', views.survey_followup_save, name='survey_followup_save'),
    path('survey/stats/officer-note/save/', views.survey_officer_note_save, name='survey_officer_note_save'),
    path('survey/stats/signature/save/', views.survey_signature_save, name='survey_signature_save'),
    path('survey/<int:student_id>/', views.survey_detail, name='survey_detail'),

    # Reports
    path('reports/', views.reports, name='reports'),
    path('reports/directorate/', directorate_reports.directorate_report, name='directorate_report'),
    path('reports/overview/', views.reports_overview, name='reports_overview'),
    path('reports/class/<int:class_id>/', views.class_report, name='class_report'),
    path('reports/student-levels/', views.student_levels_report, name='student_levels_report'),

    # Account Management
    path('accounts/', views.account_list, name='account_list'),
    path('accounts/add/', views.add_account, name='add_account'),
    path('accounts/<int:user_id>/edit/', views.edit_account, name='edit_account'),
    path('accounts/<int:user_id>/delete/', views.delete_account, name='delete_account'),
    path('accounts/role-permissions/', views.role_permissions, name='role_permissions'),

    # My Account
    path('my-account/', views.my_account, name='my_account'),

    # Backup / Restore
    path('backup/', views.backup_data, name='backup_data'),

    # Reset / Flush Data
    path('reset-data/', views.reset_data, name='reset_data'),

    # WhatsApp
    path('whatsapp-settings/', views.whatsapp_settings, name='whatsapp_settings'),

    # Lesson Links
    path('lesson-links/', views.lesson_link_list, name='lesson_link_list'),
    path('lesson-links/add/', views.add_lesson_link, name='add_lesson_link'),
    path('lesson-links/<int:link_id>/delete/', views.delete_lesson_link, name='delete_lesson_link'),

    # Student Lateness
    path('lateness/', views.lateness_list, name='lateness_list'),
    path('lateness/report/', views.lateness_report, name='lateness_report'),
    path('lateness/summary-report/', lateness_reports.lateness_summary_report, name='lateness_summary_report'),
    path('lateness/student/<int:student_id>/', views.student_lateness_detail, name='student_lateness_detail'),

    # School Info
    path('school-info/', views.school_info_view, name='school_info'),

    # Meetings
    path('meetings/', views.meeting_list, name='meeting_list'),
    path('meetings/add/', views.add_meeting, name='add_meeting'),
    path('meetings/<int:meeting_id>/report/', views.meeting_report, name='meeting_report'),

    # Supervisor Visits
    path('supervisor-visits/', views.supervisor_visit_list, name='supervisor_visit_list'),
    path('supervisor-visits/<int:visit_id>/report/', views.supervisor_visit_report, name='supervisor_visit_report'),
    path('supervisor-visits/all-report/', views.supervisor_visits_report, name='supervisor_visits_report'),

    # Inspection Visits (Principal)
    path('inspection-visits/', views.inspection_visit_list, name='inspection_visit_list'),
    path('inspection-visits/<int:visit_id>/report/', views.inspection_visit_report, name='inspection_visit_report'),
    path('inspection-visits/all-report/', views.inspection_visits_all_report, name='inspection_visits_all_report'),

    # Kindergarten visit route names remain registered so the main visit-program page can render safely.
    path('visit-program/kindergarten/<int:teacher_id>/', kindergarten_visit_views.kindergarten_visit_form, name='kindergarten_visit_form'),
    path('visit-program/kindergarten/<int:teacher_id>/<int:report_id>/', kindergarten_visit_views.kindergarten_visit_edit, name='kindergarten_visit_edit'),

    # Visit Program
    path('visit-program/<int:entry_id>/', views.visit_program_entry, name='visit_program_entry'),
    path('visit-program/', views.visit_program_list, name='visit_program_list'),
    path('visit-program/files/', visit_drive_views.visit_program_files, name='visit_program_files'),
    path('visit-program/files/<int:file_id>/open/', visit_drive_views.visit_program_file_open, name='visit_program_file_open'),
    path('visit-program/files/<int:file_id>/delete/', visit_drive_views.visit_program_file_delete, name='visit_program_file_delete'),
    path('visit-program/<int:entry_id>/delete/', views.visit_program_delete, name='visit_program_delete'),
    path('visit-program/<int:entry_id>/update/', views.visit_program_update, name='visit_program_update'),
    path('visit-program/report/', views.visit_program_report, name='visit_program_report'),
    path('visit-program/report/visited/', views.visit_program_visited_report, name='visit_program_visited_report'),
    path('visit-program/report/missing-notes/', views.visit_program_missing_notes_report, name='visit_program_missing_notes_report'),

    # Notifications
    path('notifications/', views.notification_list, name='notification_list'),
    path('notifications/<int:notification_id>/read/', views.notification_read, name='notification_read'),

    # Teacher schedule (اليدوي القائم)
    path('schedule/', views.schedule_edit, name='schedule_edit'),
    path('schedule/print/cards/', views.schedule_print_cards, name='schedule_print_cards'),
    path('schedule/print/all/', views.schedule_print_all, name='schedule_print_all'),
    path('schedule/print/classes/', views.schedule_print_classes, name='schedule_print_classes'),
    path('schedule/print/admin/', views.schedule_print_admin, name='schedule_print_admin'),

    # Absence
    path('absence/', views.absence_list, name='absence_list'),
    path('absence/report/', views.absence_report, name='absence_report'),
    path('absence/eschool-sync/', eschool_sync.eschool_hub, name='eschool_sync'),
    path('absence/eschool-sync/absence/', eschool_sync.eschool_sync, {'section': 'absence'}, name='eschool_absence'),
    path('absence/eschool-sync/names/', eschool_sync.eschool_sync, {'section': 'names'}, name='eschool_names'),
    path('absence/eschool-sync/students/', eschool_sync.eschool_students, name='eschool_students'),
    path('absence/eschool-sync/marks/', marks.eschool_marks, name='eschool_marks'),
    path('absence/eschool-sync/extension.zip', eschool_sync.eschool_extension_download, name='eschool_extension_download'),
    path('absence/frequent/', attendance_followup.frequent_absence_report, name='frequent_absence_report'),

    # PWA
    path('sw.js', views.service_worker, name='service_worker'),
    path('manifest.json', views.manifest_view, name='manifest'),
    path('app/track/', pwa_views.app_track, name='app_track'),
    path('app/stats/', pwa_views.app_stats, name='app_stats'),
    path('push/subscribe/', pwa_views.push_subscribe, name='push_subscribe'),
    path('push/subscribe-app/', pwa_views.push_subscribe_native, name='push_subscribe_native'),
    path('notifications/state/', pwa_views.notification_state, name='notification_state'),
    path('notifications/read-all/', pwa_views.notification_read_all, name='notification_read_all'),
    path('notifications/send/', pwa_views.notification_broadcast, name='notification_broadcast'),

    # Guardians
    path('guardians/', views.guardian_assign, name='guardian_assign'),
    path('guardians/students/', certificate_views.guardian_students, name='guardian_students'),
    path('guardians/report/', views.guardians_report, name='guardians_report'),

    # Certificates (outstanding students)
    path('certificates/manage/', certificate_views.certificates_manage, name='certificates_manage'),
    path('certificates/<int:nomination_id>/print/', certificate_views.certificate_print, name='certificate_print'),
    path('certificates/print-all/', certificate_views.certificates_print_all, name='certificates_print_all'),
    path('certificates/preschool/', preschool_certificates.preschool_certificates, name='preschool_certificates'),
    path('certificates/preschool/print/', preschool_certificates.preschool_certificates_print, name='preschool_certificates_print'),
    path('my-certificates/<int:certificate_id>/', certificate_views.my_certificate, name='my_certificate'),
    path('certificates/export/', certificate_views.certificates_export, name='certificates_export'),

    # WhatsApp group links
    path('whatsapp-groups/', views.whatsapp_groups, name='whatsapp_groups'),
    path('whatsapp-groups/<int:group_id>/delete/', views.whatsapp_group_delete, name='whatsapp_group_delete'),

    # Secretary: Incoming / Outgoing
    path('secretary/incoming/', views.incoming_list, name='incoming_list'),
    path('secretary/incoming/<int:letter_id>/delete/', views.incoming_delete, name='incoming_delete'),
    path('secretary/outgoing/', views.outgoing_list, name='outgoing_list'),
    path('secretary/outgoing/<int:letter_id>/delete/', views.outgoing_delete, name='outgoing_delete'),

    # Secretary: No Objection (لا مانع)
    path('secretary/no-objection/', views.no_objection_list, name='no_objection_list'),
    path('secretary/no-objection/<int:obj_id>/print/', views.no_objection_print, name='no_objection_print'),
    path('secretary/no-objection/<int:obj_id>/delete/', views.no_objection_delete, name='no_objection_delete'),

    # Teacher monthly follow-up
    path('followups/', views.teacher_followups, name='teacher_followups'),
    path('followups/<int:followup_id>/delete/', views.teacher_followup_delete, name='teacher_followup_delete'),
    path('followups/report/', views.teacher_followup_report, name='teacher_followup_report'),
    path('followups/missing/', views.teacher_followup_missing, name='teacher_followup_missing'),

    # Reciprocal visits
    path('reciprocal-visits/', views.reciprocal_visit_list, name='reciprocal_visit_list'),
    path('reciprocal-visits/<int:visit_id>/print/', views.reciprocal_visit_print, name='reciprocal_visit_print'),
    path('reciprocal-visits/<int:visit_id>/report/', views.reciprocal_visit_report, name='reciprocal_visit_report'),
    path('reciprocal-visits/report/room/', views.reciprocal_visits_room_report, name='reciprocal_visits_room_report'),
    path('reciprocal-visits/<int:visit_id>/feedback/', views.reciprocal_visit_feedback, name='reciprocal_visit_feedback'),
    path('reciprocal-visits/<int:visit_id>/delete/', views.reciprocal_visit_delete, name='reciprocal_visit_delete'),
    path('reciprocal-visits/external/new/', views.external_visit_form, name='reciprocal_visit_external_new'),
    path('reciprocal-visits/external/<int:visit_id>/edit/', views.external_visit_form, name='reciprocal_visit_external_edit'),
    path('reciprocal-visits/external/<int:visit_id>/report/', views.external_visit_report, name='reciprocal_visit_external_report'),
    path('reciprocal-visits/external/<int:visit_id>/delete/', views.external_visit_delete, name='reciprocal_visit_external_delete'),
    path('teacher/visits/', views.teacher_visits, name='teacher_visits'),
]
