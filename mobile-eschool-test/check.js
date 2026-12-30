// يشغّل قارئ الإضافة نفسه (readStep) داخل الإيسكول ويكتب ملخصاً فقط: لا أسماء ولا حفظ
window.__schoolCheck = '';
(async () => {
  try {
    const info = await readStep(null, null, false, '', '', {});
    if (info.error) return 'وصلنا إلى الإيسكول لكن: ' + info.error;
    const lines = ['✓ نجح الدخول. السنة ' + info.yearText + '، والصفوف ' + info.grades.length];
    const grade = info.grades.find((g) => /^الثالث.*أ$/.test(g.name)) || info.grades[0];
    const step = await readStep(info, grade, false, '', 'marks', {semester: '1', full: false});
    if (step.error) lines.push('✗ علامات ' + grade.name + ': ' + step.error);
    else {
      const rows = step.marks.students.flatMap((s) => s.rows);
      lines.push('✓ نجحت القراءة: ' + grade.name + '، ' + step.marks.students.length + ' طالباً، ' + rows.length + ' علامة');
    }
    return lines.join('\n');
  } catch (e) { return '✗ خطأ: ' + e.message; }
})().then((text) => { window.__schoolCheck = text; });
