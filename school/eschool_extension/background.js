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

// تعمل داخل صفحة الإيسكول، لذلك لا تعتمد على أي متغير من خارجها
async function collect() {
  const say = (text) => chrome.runtime.sendMessage({type: 'progress', text});
  const load = async (params) => {
    const url = 'index.php?' + new URLSearchParams(params);
    const response = await fetch(url, {credentials: 'same-origin'});
    if (!response.ok) throw new Error('خطأ من الإيسكول ' + response.status);
    await new Promise((r) => setTimeout(r, 200)); // لا نرهق خادم الوزارة
    return new DOMParser().parseFromString(await response.text(), 'text/html');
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
    const form = await load({module: 'reports', page: 'generateReport'});
    const schoolId = form.getElementById('school_id');
    const grades = form.getElementById('absent_report_grade');
    const years = form.getElementById('absent_report_select_year');
    if (!schoolId || !grades || !years) return {error: 'سجّل الدخول إلى الإيسكول بحساب المدرسة ثم أعد المحاولة.'};

    const header = (form.body.textContent.match(/السنة الدراسية\s*:\s*(\d{4}-\d{4})/) || [])[1];
    const options = [...years.options];
    const year = options.find((o) => clean(o) === header) || options.find((o) => /\d{4}-\d{4}/.test(o.text));
    const list = [...grades.options].filter((o) => Number(o.value) > 0);
    const result = {version: 1, school_year: clean(year), classes: [], errors: []};

    for (let i = 0; i < list.length; i++) {
      const name = clean(list[i]);
      say(`قراءة ${name} (${i + 1} من ${list.length})...`);
      const base = {
        module: 'reports', school_id: schoolId.value, grade_id: list[i].value,
        start_date: '', end_date: '', school_year: year.value,
      };
      const summary = await load({...base, page: 'absentReport_PopUp', student_id: '0'});
      if (!/تقرير الغياب/.test(summary.body.textContent)) throw new Error('انتهت جلسة الإيسكول أو تغيّرت الصفحة');
      const rows = rowsUnder(summary, 'اسم الطالب') || [];
      const students = [];
      for (const row of rows) {
        const student = clean(row.cells[1]);
        const count = Number(clean(row.cells[4]));
        const link = row.cells[row.cells.length - 1].innerHTML.replace(/&amp;/g, '&');
        const id = (link.match(/student_id=(\d+)/) || [])[1]
          || (link.match(/\d{6,}/g) || []).filter((n) => n !== schoolId.value).pop();
        if (!id) { result.errors.push(`${name} - ${student}: تعذر فتح تفاصيل الغياب`); continue; }
        const detail = await load({
          ...base, page: 'getAbsenceDetail', link: 'absentReport_PopUp', student_id: id, teacher_id: '',
        });
        const absences = (rowsUnder(detail, 'تاريخ الغياب') || []).map((r) => {
          const m = clean(r.cells[1]).match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
          return {
            date: m ? `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}` : clean(r.cells[1]),
            note: clean(r.cells[2]),
            reason: clean(r.cells[3]),
          };
        });
        students.push({name: student, count, absences});
      }
      result.classes.push({name, students});
    }
    return {data: result};
  } catch (e) {
    return {error: 'تعذرت القراءة: ' + e.message};
  }
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== 'sync') return;
  port.onMessage.addListener(async () => {
    let tab, created = false;
    const relay = (m) => { if (m.type === 'progress') port.postMessage(m); };
    try {
      [tab] = await chrome.tabs.query({url: ORIGIN + '*'});
      if (!tab) {
        tab = await chrome.tabs.create({url: REPORTS, active: false});
        created = true;
      }
      await loaded(tab.id);
      chrome.runtime.onMessage.addListener(relay);
      const [{result}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, func: collect});
      port.postMessage(result.error ? {type: 'error', text: result.error} : {type: 'done', data: result.data});
    } catch (e) {
      port.postMessage({type: 'error', text: 'تعذرت القراءة: ' + e.message});
    } finally {
      chrome.runtime.onMessage.removeListener(relay);
      if (created && tab) chrome.tabs.remove(tab.id).catch(() => {});
    }
  });
});
