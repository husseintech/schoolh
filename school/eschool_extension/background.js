// يقرأ غياب الطلاب من الإيسكول داخل جلسة المدير نفسها (طلبات قراءة فقط).
const ORIGIN = 'https://eschool.edu.ps/';
const REPORTS = ORIGIN + 'index.php?module=reports&page=generateReport';

function loaded(tabId) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => done(reject, new Error('الإيسكول لم يستجب')), 45000);
    const listener = (id, info) => { if (id === tabId && info.status === 'complete') done(resolve); };
    function done(fn, value) {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(listener);
      fn(value);
    }
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(tabId).then((tab) => { if (tab.status === 'complete') done(resolve); });
  });
}

// تعمل داخل صفحة الإيسكول، لذلك لا تعتمد على أي متغير من خارجها.
// كل استدعاء قصير: إما قائمة الصفوف (grade = null) أو غياب صف واحد.
async function readStep(info, grade, namesOnly, day, mode, opts) {
  opts = opts || {};
  // كل طلب يمر من هنا: مهلة قصيرة بين الطلبات، وعند رفض الإيسكول بسبب كثرة الطلبات (429)
  // أو انشغاله (502/503/504) ننتظر ثم نعيد المحاولة بدل إيقاف القراءة كلها.
  // تبويب القراءة مخفي، وكروم يبطئ مؤقتات التبويبات المخفية حتى دقيقة كاملة لكل مؤقت.
  // لذلك لا نستعمل setTimeout هنا: ننتظر برسائل MessageChannel التي لا تُبطَّأ.
  const pause = (ms) => new Promise((resolve) => {
    const until = Date.now() + ms;
    const channel = new MessageChannel();
    channel.port1.onmessage = () => {
      if (Date.now() >= until) { channel.port1.close(); resolve(); } else channel.port2.postMessage(0);
    };
    channel.port2.postMessage(0);
  });
  // ما الذي كنا نقرؤه عند الفشل: يظهر في رسالة الخطأ ليُعرف التقرير المعطّل في الإيسكول
  const LABELS = {
    generateReport: 'صفحة التقارير', studentInClass_PopUpReport: 'قائمة طلاب الصف',
    absentReport_PopUp: 'ملخص الغياب', getAbsenceDetail: 'تفاصيل غياب طالب',
    bookMarkReport_PopUp: 'دفتر العلامات', studentMarks_PopUp: 'كشف علامات طالب',
    GetSubjectsBySchoolAndGrade: 'قائمة المباحث', getStudentsByGrade: 'قائمة الطلاب',
    annualSchoolMarksReport_PopUp: 'جدول العلامات المدرسية',
  };
  const request = async (url, options, what) => {
    const waits = [3, 6, 12, 20, 30, 45];          // ثوانٍ، نحو دقيقتين كحد أقصى
    for (let attempt = 0; ; attempt++) {
      // التوازي محدود (3 صفوف، وطلبات كل صف متتالية)، فلا حاجة لمهلة بين الطلبات
      let response = null;
      try { response = await fetch(url, options); } catch (e) { response = null; }
      if (response && response.ok) return response.text();
      const status = response ? response.status : 0;
      const busy = !response || status === 429 || status === 502 || status === 503 || status === 504;
      // 500 خلل داخلي في الإيسكول: قد يكون عابراً فنعيد ثلاث مرات فقط (نحو 20 ثانية)
      const retries = busy ? waits.length : (status === 500 ? 3 : 0);
      if (attempt >= retries) {
        throw new Error('خطأ من الإيسكول ' + (status || 'في الاتصال') + (LABELS[what] ? ' عند قراءة ' + LABELS[what] : ''));
      }
      const asked = Number(response && response.headers.get('Retry-After'));
      await pause(1000 * (asked > 0 && asked <= 120 ? asked : waits[attempt]));
    }
  };
  const load = async (params) => {
    const url = '/index.php?' + new URLSearchParams(params);
    const text = await request(url, {credentials: 'same-origin'}, params.page);
    return new DOMParser().parseFromString(text, 'text/html');
  };
  const clean = (node) => (node ? node.textContent : '').replace(/\s+/g, ' ').trim();
  // صفوف الجدول الذي يحتوي عنوانه على النص المطلوب
  const rowsUnder = (doc, header) => {
    for (const table of doc.querySelectorAll('table')) {
      const rows = [...table.rows];
      const at = rows.findIndex((r) => [...r.cells].some((c) => clean(c) === header));
      if (at >= 0) return rows.slice(at + 1).filter((r) => /^\d+$/.test(clean(r.cells[0])));
    }
    return null;
  };

  try {
    if (!grade) {
      const form = await load({module: 'reports', page: 'generateReport'});
      const schoolId = form.getElementById('school_id');
      const grades = form.getElementById('absent_report_grade');
      const years = form.getElementById('absent_report_select_year');
      if (!schoolId || !grades || !years) return {error: 'سجّل الدخول إلى الإيسكول بحساب المدرسة ثم أعد المحاولة.'};
      const header = (form.body.textContent.match(/السنة الدراسية\s*:\s*(\d{4}-\d{4})/) || [])[1];
      const options = [...years.options];
      const year = options.find((o) => clean(o) === header) || options.find((o) => /\d{4}-\d{4}/.test(o.text));
      const listYears = form.getElementById('select_year');
      const listYear = listYears && [...listYears.options].find((o) => clean(o) === clean(year));
      const markYears = form.getElementById('markBook_schoolYear');
      const markYear = markYears && [...markYears.options].find((o) => clean(o) === clean(year));
      return {
        schoolId: schoolId.value, year: year.value, yearText: clean(year),
        markYear: markYear ? markYear.value : year.value,
        listYear: listYear ? listYear.value : '',
        grades: [...grades.options].filter((o) => Number(o.value) > 0).map((o) => ({id: o.value, name: clean(o)})),
      };
    }

    if (mode === 'marks') {
      // علامات صف كاملة: المباحث وأنواع امتحاناتها من دفتر العلامات، والعلامات المُدخلة من كشف كل طالب
      const post = (params) => request('/index.php', {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: new URLSearchParams(params),
      }, params.handlerType);
      const subjects = [];
      // القراءة السريعة: العلامات من دفتر كل مبحث مباشرة (سطر لكل طالب وعمود لكل امتحان)
      // بدل كشف كل طالب. الصفر في الدفتر يعني «غير مُدخل» أو صفراً حقيقياً، فلا نأخذه.
      const fast = !opts.full;
      const semesters = opts.semester === 'both' ? ['1', '2'] : [opts.semester === '2' ? '2' : '1'];
      // الصفوف 1-4: العلامة الدقيقة في الجدول المدرسي الرسمي فقط، والدفتر يعرض تقديرها
      const parseCsv = (text) => {
        const lines = [[]];
        let cell = '', quoted = false;
        const end = () => { lines[lines.length - 1].push(cell.replace(/\s+/g, ' ').trim()); cell = ''; };
        const body = text.replace(/^\ufeff/, '');
        for (let i = 0; i < body.length; i++) {
          const c = body[i];
          if (quoted) {
            if (c !== '"') cell += c; else if (body[i + 1] === '"') { cell += c; i++; } else quoted = false;
          } else if (c === '"') quoted = true;
          else if (c === ',') end();
          else if (c === '\n') { end(); lines.push([]); } else cell += c;
        }
        end();
        return lines.filter((l) => l.some(Boolean));
      };
      const lower = /^(الأول|الاول|الثاني|الثالث|الرابع)(\s|$)/.test(grade.name);
      const fromBooks = {};          // اسم الطالب ← علاماته من الدفاتر
      let needReports = !fast;
      const brokenBooks = [];        // مباحث تعذر فتح دفترها في الإيسكول
      const issues = [];             // ما لم يُقرأ من هذا الصف: يظهر في ملخص الصفوف المتعطلة
      for (const semester of semesters) {
        const listed = await post({
          module: 'reports', page: 'reportsHandler', handlerType: 'GetSubjectsBySchoolAndGrade',
          year: info.markYear, school: info.schoolId, grade: grade.id, semester,
        });
        let list = [];
        try { list = JSON.parse(listed); } catch (e) { list = []; }
        if (lower) {
          for (const subject of Array.isArray(list) ? list : []) {
            subjects.push({id: subject.subject_id, semester: Number(semester), subject: clean({textContent: subject.subject_name_ar}), exam_types: [], averages: []});
          }
          continue;
        }
        for (const subject of Array.isArray(list) ? list : []) {
          let book;
          try {
            book = await load({
              module: 'reports', page: 'bookMarkReport_PopUp', year: info.markYear, semester,
              grade: grade.id, subject: subject.subject_id, school: info.schoolId, subSubject: '0',
            });
          } catch (e) {
            // دفتر معطّل في الإيسكول نفسه: نأخذ علامات الصف من كشوف الطلاب، ولا نوقف قراءة المدرسة
            needReports = true;
            const broken = {semester: Number(semester), subject: subject.subject_name_ar, exam_types: [], averages: []};
            subjects.push(broken);
            brokenBooks.push({item: broken, reason: e.message});
            continue;
          }
          const tables = [...book.querySelectorAll('table')];
          const header = tables.reverse().map((t) => [...t.rows].find((r) => clean(r.cells[0]) === 'الرقم')).find(Boolean);
          const types = header
            ? [...header.cells].slice(2).map(clean).filter((t) => t && t !== 'ملاحظات' && !t.startsWith('معدل'))
            : [];
          // معدل الفصل لكل طالب كما يحسبه الإيسكول (لتقدير الأهل وترتيب الأوائل)
          const averages = [];
          const bookTable = tables.find((t) => [...t.rows].some((r) => clean(r.cells[0]) === 'الرقم'));
          if (header && bookTable) {
            const cells = [...header.cells].map(clean);
            const at = cells.findIndex((t) => t.startsWith('معدل'));
            if (at >= 0) {
              for (const row of [...bookTable.rows]) {
                if (/^\d+$/.test(clean(row.cells[0])) && row.cells.length > at) {
                  averages.push({name: clean(row.cells[1]), value: clean(row.cells[at])});
                }
              }
            }
          }
          subjects.push({semester: Number(semester), subject: subject.subject_name_ar, exam_types: types, averages});
          if (fast && header && bookTable) {
            const cells = [...header.cells].map(clean);
            const columns = [];
            cells.forEach((t, i) => { if (i >= 2 && t && t !== 'ملاحظات' && !t.startsWith('معدل')) columns.push([i, t]); });
            // امتحانان من النوع نفسه في دفتر واحد: لا نعرف أيهما أيهما، فنقرأ كشوف هذا الصف كاملة
            if (new Set(columns.map((c) => c[1])).size !== columns.length) needReports = true;
            for (const row of [...bookTable.rows]) {
              if (!/^\d+$/.test(clean(row.cells[0]))) continue;
              const name = clean(row.cells[1]);
              for (const [at, exam] of columns) {
                const value = clean(row.cells[at]);
                if (!value || value === '0' || value === '-') continue;
                (fromBooks[name] = fromBooks[name] || []).push({
                  semester: Number(semester), subject: subject.subject_name_ar, exam_type: exam, exam_name: '', mark: value,
                });
              }
            }
          }
        }
      }
      const listText = await post({
        module: 'reports', page: 'reportsHandler', handlerType: 'getStudentsByGrade',
        school_id: info.schoolId, grade_id: grade.id, year: info.markYear,
      });
      let pupils = [];
      try { pupils = JSON.parse(listText); } catch (e) { return {error: grade.name + ': تعذرت قراءة قائمة الطلاب'}; }
      if (lower) {
        const found = {};
        const names = pupils.map((p) => clean({textContent: p.name_ar}));
        for (const semester of semesters) {
          const label = semester === '2' ? 'الفصل الثاني' : 'الفصل الأول';
          const exam = semester === '2' ? 'نهائي فصل ثاني' : 'نهائي فصل أول';
          // 1) الجدول المدرسي الرسمي: علامة المعلم الدقيقة من 100. يُفتح في الإيسكول قرب نهاية الفصل
          let sheet = null;
          try {
            sheet = await load({
              module: 'reports', page: 'annualSchoolMarksReport_PopUp', year: info.markYear,
              grade: grade.id, school: info.schoolId, semester,
            });
          } catch (e) { sheet = null; }
          const tables = sheet ? [...sheet.querySelectorAll('table')]
            .filter((t) => t.rows.length && clean(t.rows[0].cells[0]) === 'الرقم المتسلسل') : [];
          const exact = new Set();       // «الطالب|المبحث» الذي وصلت علامته الدقيقة
          for (const table of tables) {
            // موضع كل مبحث من عرض خانات الرأس: ثلاثة أعمدة (الأول، الثاني، السنوي)
            const columns = [];
            let at = 0;
            for (const cell of table.rows[0].cells) {
              if (cell.colSpan === 3) columns.push([at + (semester === '2' ? 1 : 0), clean(cell)]);
              at += cell.colSpan;
            }
            for (const row of table.rows) {
              const name = clean(row.cells[1]);
              if (!/^\d+$/.test(clean(row.cells[0])) || !/[\u0621-\u064a]/.test(name) || row.cells.length < at) continue;
              for (const [column, subject] of columns) {
                const mark = clean(row.cells[column]);
                if (!/^\d+(\.\d+)?$/.test(mark) || Number(mark) === 0) continue;
                (found[name] = found[name] || []).push({semester: Number(semester), subject, exam_type: exam, exam_name: '', mark});
                const item = subjects.find((s) => s.semester === Number(semester) && s.subject === subject);
                if (item) item.exam_types = [exam];
                exact.add(name + '|' + subject);
              }
            }
          }
          // 2) ما لم تصل علامته الدقيقة: تقدير المعلم من دفتر المبحث، ومعه ربع العلامة المقرّب
          //    من تصدير الجدول المدرسي، ومنهما تحسب المنصة رقماً تقريبياً
          const pending = subjects.filter((s) => s.semester === Number(semester)
            && !names.every((n) => exact.has(n + '|' + s.subject)));
          let quarters = null;           // «الطالب|المبحث» ← الربع. تُطلب مرة واحدة وعند الحاجة فقط
          const loadQuarters = async () => {
            quarters = {};
            try {
              const text = await request('/index.php?' + new URLSearchParams({
                module: 'reports', page: 'exportDataToExcel', report: 'annualSchoolMarksReport', school: info.schoolId,
                year: info.markYear, grade: grade.id, optional_subject: '', semester,
              }), {credentials: 'same-origin'}, 'exportDataToExcel');
              const lines = parseCsv(text);
              const head = lines[0] || [], under = lines[1] || [];
              const column = {};
              head.forEach((title, i) => {
                // اسم المبحث فوق العمود الأوسط من ثلاثة: الأول، الثاني، المعدل
                if (title && under[i - 1] === 'الفصل الأول' && under[i] === 'الفصل الثاني') {
                  column[title] = semester === '2' ? i : i - 1;
                }
              });
              for (const line of lines.slice(2)) {
                for (const [subject, at] of Object.entries(column)) {
                  if (/^\d+$/.test(line[at] || '')) quarters[line[0] + '|' + subject] = line[at];
                }
              }
            } catch (e) { /* التقادير وحدها تكفي للشهادات */ }
          };
          for (const item of pending) {
            let book;
            try {
              book = await load({
                module: 'reports', page: 'bookMarkReport_PopUp', year: info.markYear, semester,
                grade: grade.id, subject: item.id, school: info.schoolId, subSubject: '0',
              });
            } catch (e) { issues.push({what: item.subject + ' (' + label + ')', reason: e.message}); continue; }
            const bookTable = [...book.querySelectorAll('table')].reverse()
              .find((t) => [...t.rows].some((r) => clean(r.cells[0]) === 'الرقم'));
            if (!bookTable) { issues.push({what: item.subject + ' (' + label + ')', reason: 'لم أجد جدول الدفتر'}); continue; }
            const cells = [...[...bookTable.rows].find((r) => clean(r.cells[0]) === 'الرقم').cells].map(clean);
            const columns = [];
            cells.forEach((t, i) => { if (i >= 2 && t && t !== 'ملاحظات' && !t.startsWith('معدل')) columns.push([i, t]); });
            if (!item.exam_types.length) item.exam_types = columns.map((c) => c[1]);
            for (const row of bookTable.rows) {
              if (!/^\d+$/.test(clean(row.cells[0]))) continue;
              const name = clean(row.cells[1]);
              if (exact.has(name + '|' + item.subject)) continue;
              for (const [at, type] of columns) {
                const value = clean(row.cells[at]);
                if (!value || value === '-' || Number(value) === 0) continue;
                const mark = {semester: Number(semester), subject: item.subject, exam_type: type, exam_name: '', mark: value};
                if (columns.length === 1 && !/^\d/.test(value)) {
                  if (!quarters) await loadQuarters();
                  const quarter = quarters[name + '|' + item.subject];
                  if (quarter) mark.quarter = quarter;
                }
                (found[name] = found[name] || []).push(mark);
              }
            }
          }
        }
        subjects.forEach((s) => { delete s.id; });
        const extra = Object.keys(found).filter((n) => !names.includes(n));
        return {students: [], errors: [], issues, roster: [], marks: {
          subjects, source: 'lower', semesters: semesters.map(Number),
          students: [...names, ...extra].map((name) => ({name, rows: found[name] || []})),
        }};
      }
      const marksOf = async (pupil) => {
        const doc = await load({
          module: 'reports', page: 'studentMarks_PopUp', year: info.markYear,
          school_id: info.schoolId, grade_id: grade.id, student_id: pupil.student_id,
        });
        const table = [...doc.querySelectorAll('table')].reverse().find((t) => [...t.rows].some((r) => clean(r.cells[0]) === 'الرقم'));
        const rows = table ? [...table.rows].filter((r) => /^\d+$/.test(clean(r.cells[0])) && r.cells.length >= 8) : [];
        return {
          name: clean({textContent: pupil.name_ar}),
          rows: rows.map((r) => ({
            semester: /الثاني/.test(clean(r.cells[1])) ? 2 : 1, subject: clean(r.cells[4]),
            exam_type: clean(r.cells[5]), exam_name: clean(r.cells[6]), mark: clean(r.cells[7]),
          })),
        };
      };
      const students = [];
      if (needReports) {
        // القراءة الكاملة: كشف كل طالب (أبطأ، لكنه يميّز الصفر الحقيقي ويحفظ اسم الامتحان)
        try {
          for (let i = 0; i < pupils.length; i += 3) {
            students.push(...await Promise.all(pupils.slice(i, i + 3).map(marksOf)));
          }
        } catch (e) {
          // تعذرت الكشوف أيضاً: نكتفي بالدفاتر التي فُتحت إن وُجدت، ونذكر ما لم يُقرأ
          if (!fast || brokenBooks.length === subjects.length) throw e;
          needReports = false;
          students.length = 0;
          if (!brokenBooks.length) issues.push({what: 'كشوف الطلاب', reason: e.message});
        }
      }
      if (needReports) {
        const wanted = new Set(semesters.map(Number));
        students.forEach((st) => { st.rows = st.rows.filter((r) => wanted.has(r.semester)); });
      } else {
        for (const pupil of pupils) {
          const name = clean({textContent: pupil.name_ar});
          students.push({name, rows: fromBooks[name] || []});
        }
      }
      for (const {item: broken, reason} of brokenBooks) {
        const same = (r) => r.semester === broken.semester && clean({textContent: r.subject}) === clean({textContent: broken.subject});
        broken.exam_types = [...new Set(students.flatMap((st) => st.rows.filter(same).map((r) => r.exam_type)))].filter(Boolean);
        const got = students.filter((st) => st.rows.some(same)).length;
        const term = semesters.length > 1 ? (broken.semester === 2 ? ' (الفصل الثاني)' : ' (الفصل الأول)') : '';
        issues.push({what: broken.subject + term, reason: reason + (needReports
          ? `، فأُخذت علاماته من كشوف الطلاب (${got} من ${students.length})` : '، ولم تُقرأ علاماته')});
      }
      return {students: [], errors: [], issues, roster: [], marks: {subjects, students, source: needReports ? 'reports' : 'books',
                                                             semesters: semesters.map(Number)}};
    }

    const base = {
      module: 'reports', school_id: info.schoolId, grade_id: grade.id,
      start_date: day || '', end_date: day || '', school_year: info.year,
    };
    const students = [], errors = [];

    // قائمة طلاب الصف مع أرقام الهوية. تعذرها لا يوقف قراءة الغياب
    const roster = [];
    let list;
    try {
      list = await load({
        module: 'reports', page: 'studentInClass_PopUpReport',
        school_id: info.schoolId, grade_id: grade.id, year: info.listYear,
      });
    } catch (e) {
      if (namesOnly) throw e;
      errors.push(`${grade.name}: ${e.message}`);
      list = document.implementation.createHTMLDocument('');
    }
    // أعمدة التقرير تُقرأ بأسمائها لا بمواضعها، وتخرج البيانات الإضافية مع كل طالب
    let columns = {};
    for (const table of list.querySelectorAll('table')) {
      const head = [...table.rows].find((r) => [...r.cells].some((c) => clean(c) === 'رقم هوية الطالب'));
      if (head) { [...head.cells].forEach((c, i) => { if (!(clean(c) in columns)) columns[clean(c)] = i; }); break; }
    }
    const field = (row, title, fallback) => {
      const at = title in columns ? columns[title] : fallback;
      return at === undefined ? '' : clean(row.cells[at]);
    };
    for (const row of rowsUnder(list, 'رقم هوية الطالب') || []) {
      roster.push({
        name: field(row, 'اسم الطالب', 1), national_id: field(row, 'رقم هوية الطالب', 2),
        gender: field(row, 'الجنس'), birth_date: field(row, 'تاريخ الميلاد'),
        guardian: field(row, 'ولي الأمر'), guardian_id: field(row, 'رقم هوية ولي الأمر'),
        birth_place: field(row, 'مكان الولادة'), address: field(row, 'مكان السكن الحالي'),
      });
    }
    if (!roster.length) errors.push(`${grade.name}: لم أتمكن من قراءة أرقام الهوية، وستكون المطابقة بالاسم`);
    if (namesOnly) {
      // في المقارنة، غياب قائمة الصف يعني تقريراً خاطئاً فنوقف القراءة
      if (!roster.length) return {error: 'لم أتمكن من قراءة قائمة طلاب الصف.'};
      return {students, errors, roster};
    }
    const summary = await load({...base, page: 'absentReport_PopUp', student_id: '0'});
    if (!/تقرير الغياب/.test(summary.body.textContent)) return {error: 'انتهت جلسة الإيسكول أو تغيّرت الصفحة.'};
    const readStudent = async (row) => {
      const student = clean(row.cells[1]);
      const count = Number(clean(row.cells[4])); // الملخص يحسب الغياب بغير عذر فقط
      const link = row.cells[row.cells.length - 1].innerHTML.replace(/&amp;/g, '&');
      const id = (link.match(/student_id=(\d+)/) || [])[1]
        || (link.match(/\d{6,}/g) || []).filter((n) => n !== info.schoolId).pop();
      if (!id) { errors.push(`${grade.name} - ${student}: تعذر فتح تفاصيل الغياب`); return null; }
      let detail;
      try {
        detail = await load({
          ...base, start_date: '', end_date: '', page: 'getAbsenceDetail',
          link: 'absentReport_PopUp', student_id: id, teacher_id: '',
        });
      } catch (e) {
        // تعطّل تفاصيل طالب واحد لا يضيّع غياب المدرسة كلها: نذكره باسمه ليُراجع يدوياً
        errors.push(`${grade.name} - ${student}: لم يُقرأ غيابه (${e.message})، راجعه في الإيسكول`);
        return null;
      }
      const absences = (rowsUnder(detail, 'تاريخ الغياب') || []).map((r) => {
        const m = clean(r.cells[1]).match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
        return {
          date: m ? `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}` : clean(r.cells[1]),
          note: clean(r.cells[2]),
          reason: clean(r.cells[3]),
        };
      });
      const same = roster.filter((s) => s.name === student);
      return {name: student, national_id: same.length === 1 ? same[0].national_id : '', count, absences};
    };
    // أربعة طلاب معاً: أسرع من واحد واحد دون إرهاق خادم الوزارة
    const rows = rowsUnder(summary, 'اسم الطالب') || [];
    for (let i = 0; i < rows.length; i += 4) {
      const group = await Promise.all(rows.slice(i, i + 4).map(readStudent));
      students.push(...group.filter(Boolean));
    }
    return {students, errors, roster};
  } catch (e) {
    return {error: e.message};
  }
}

// ينفذ خطوة واحدة في التبويب الخاص بالإضافة، مع محاولة ثانية إن لم تصل نتيجة
async function runStep(tabId, info, grade, namesOnly, day = '', mode = '', opts = {}) {
  let problem = 'لم تصل نتيجة من صفحة الإيسكول';
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      await loaded(tabId);
      const [frame] = await chrome.scripting.executeScript({
        target: {tabId}, func: readStep, args: [info, grade, namesOnly, day, mode, opts],
      });
      if (frame && frame.result) return frame.result;
      if (frame && frame.error) problem = frame.error.message || String(frame.error);
    } catch (e) {
      problem = e.message;
    }
    await chrome.tabs.update(tabId, {url: REPORTS});
    await new Promise((r) => setTimeout(r, 1500));
  }
  return {error: problem};
}

async function readAll(say, namesOnly, day, mode, opts = {}) {
  // تبويب خاص بالإضافة حتى لا يقطع تصفّح المدير القراءة
  const tab = await chrome.tabs.create({url: REPORTS, active: false});
  try {
    const info = await runStep(tab.id, null, null, namesOnly, day, '', {});
    if (info.error) throw new Error(info.error);
    const result = {version: 1, mode: mode || (namesOnly ? 'names' : 'absence'), school_year: info.yearText, day, classes: [], errors: [], failed: []};
    // صفوف محددة فقط (من صفحة العلامات)؛ المقارنة بالاسم دون مسافات
    const squash = (t) => String(t || '').replace(/\s+/g, '').replace(/[أإآ]/g, 'ا');
    if (mode === 'marks' && Array.isArray(opts.classes) && opts.classes.length) {
      const wanted = new Set(opts.classes.map(squash));
      info.grades = info.grades.filter((g) => wanted.has(squash(g.name)));
      if (!info.grades.length) throw new Error('لم أجد الصف المختار في الإيسكول');
    }
    // في المقارنة وبيانات الطلاب كل صف طلب واحد، فنقرأ عدة صفوف معاً (الغياب يوازي داخل الصف نفسه)
    const parallel = mode === 'marks' ? (opts.full ? 2 : 3) : (namesOnly ? 5 : 1);   // السريعة أخف على الإيسكول
    const steps = new Array(info.grades.length);
    // صف يتعطل لا يوقف البقية: يُسجَّل سببه في failures ويظهر في ملخص التقرير
    const failures = new Array(info.grades.length);
    let next = 0, finished = 0, inRow = 0;
    const worker = async () => {
      while (inRow < 4 && next < info.grades.length) {
        const i = next++;
        const grade = info.grades[i];
        if (!namesOnly && mode !== 'marks') say(`قراءة ${grade.name} (${i + 1} من ${info.grades.length})...`);
        const step = await runStep(tab.id, info, grade, namesOnly, day, mode, opts);
        if (step.error) {
          failures[i] = step.error;
          inRow++;                       // فشل متتالٍ لصفوف كثيرة يعني انتهاء الجلسة أو توقف الإيسكول
          say(`تعذرت قراءة ${grade.name}، وأكمل بقية الصفوف...`);
          continue;
        }
        inRow = 0;
        steps[i] = step;
        finished++;
        if (namesOnly || mode === 'marks') say(`تمت قراءة ${finished} من ${info.grades.length} صفاً...`);
      }
    };
    await Promise.all(Array.from({length: parallel}, worker));
    // محاولة أخيرة للصفوف القليلة التي تعطلت، فقد يكون الخلل عابراً
    const again = failures.map((reason, i) => (reason ? i : -1)).filter((i) => i >= 0);
    if (inRow < 4 && again.length <= 3 && finished) {
      for (const i of again) {
        say(`إعادة محاولة ${info.grades[i].name}...`);
        const step = await runStep(tab.id, info, info.grades[i], namesOnly, day, mode, opts);
        if (step.error) failures[i] = step.error; else { steps[i] = step; failures[i] = undefined; }
      }
    }
    if (!steps.some(Boolean)) throw new Error(failures.find(Boolean) || 'لم أتمكن من قراءة أي صف');
    info.grades.forEach((grade, i) => {
      if (!steps[i]) {
        result.failed.push({name: grade.name, whole: true, what: 'الصف كاملاً',
          reason: failures[i] || 'توقفت القراءة قبل الوصول إليه بعد تعطل عدة صفوف متتالية؛ ربما انتهت جلسة الإيسكول'});
        return;
      }
      for (const issue of steps[i].issues || []) result.failed.push({name: grade.name, whole: false, ...issue});
      result.classes.push({name: grade.name, students: steps[i].students, roster: steps[i].roster, marks: steps[i].marks});
      result.errors.push(...steps[i].errors);
    });
    return result;
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {});
  }
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== 'sync') return;
  let open = true;
  port.onDisconnect.addListener(() => { open = false; });
  const send = (m) => { if (open) port.postMessage(m); };
  port.onMessage.addListener(async (message) => {
    try {
      const data = await readAll(
        (text) => send({type: 'progress', text}),
        Boolean(message && (message.mode === 'names' || message.mode === 'students')),
        (message && message.mode !== 'names' && message.mode !== 'students' && message.day) || '',
        (message && message.mode) || '',
        (message && typeof message.options === 'object' && message.options) || {});
      send({type: 'done', data});
    } catch (e) {
      send({type: 'error', text: 'تعذرت القراءة: ' + e.message});
    }
  });
});
