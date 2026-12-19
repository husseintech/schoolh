from django.core.management.base import BaseCommand

from school.curriculum_content_data import CONTENT
from school.models import CurriculumLesson, CurriculumLessonContent, CurriculumQuizQuestion


class Command(BaseCommand):
    help = 'تحميل محتوى الدروس المُعدّ (شرح وأسئلة) إلى قاعدة البيانات، غير منشور افتراضيًا.'

    def add_arguments(self, parser):
        parser.add_argument('--publish', action='store_true')

    def handle(self, *args, **opts):
        for (subject, order), data in CONTENT.items():
            lesson = CurriculumLesson.objects.filter(
                source__subject_code=subject, source__grade_level=4, lesson_order=order,
            ).first()
            if not lesson:
                self.stderr.write(f'لم يوجد الدرس {subject}/{order}')
                continue
            CurriculumLessonContent.objects.update_or_create(lesson=lesson, defaults={
                'explanation': data['explanation'], 'key_points': data['key_points'],
                'examples': data['examples'], 'practice_items': data['practice_items'],
                **({'is_published': True} if opts['publish'] else {}),
            })
            lesson.quiz_questions.all().delete()
            for pos, (text, options, correct, expl) in enumerate(data['quiz'], start=1):
                CurriculumQuizQuestion.objects.create(
                    lesson=lesson, position=pos, text=text, options=options,
                    correct_index=correct, explanation=expl)
            self.stdout.write(f'تم تحميل: {lesson.title}')
