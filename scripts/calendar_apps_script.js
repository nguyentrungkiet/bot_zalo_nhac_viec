/**
 * Đồng bộ việc của bot nhắc việc Zalo sang Google Calendar, và dọn lịch cũ có xem trước.
 *
 * Cài đặt (chi tiết trong README, mục "Đồng bộ Google Calendar"):
 *   1. https://script.google.com > New project, dán toàn bộ tệp này vào Code.gs.
 *   2. Bên trái bấm "Services" (+) > chọn "Google Tasks API" > Add (cần cho phần dọn Google Tasks).
 *   3. Project Settings > Script Properties: CALENDAR_SECRET = giá trị giống trên Vercel
 *      (nếu Vercel chưa đặt CALENDAR_SECRET thì dùng giá trị của GMAIL_SECRET).
 *   4. Chạy hàm setup và cấp quyền. Việc sẽ hiện trong lịch "Nhắc việc Zalo", 15 phút cập nhật một lần.
 *
 * Dọn lịch cũ (không bắt buộc, KHÔNG tự chạy):
 *   - Chạy xemTruocXoa: liệt kê những gì sẽ bị xoá và gửi danh sách qua Zalo. Chưa xoá gì.
 *   - Kiểm tra danh sách. Đồng ý thì chạy xacNhanXoa trong 24 giờ. Script sao lưu ra Google Drive rồi mới xoá.
 */

const CONFIG = {
  BOT_URL: 'https://bot-zalo-nhac-viec.vercel.app/api/calendar',
  CALENDAR_NAME: 'Nhắc việc Zalo',
  EVENT_MINUTES: 30,          // độ dài sự kiện cho việc có giờ
  CLEANUP_DAYS_AHEAD: 365,    // dọn sự kiện từ hôm nay đến 365 ngày tới
  CLEANUP_COMPLETED_TASKS: false, // true: xoá cả việc đã hoàn thành trong Google Tasks
};

const TAG = 'nhacviec_id';
const PREVIEW_KEY = 'CLEANUP_PREVIEW';

function secret_() {
  const s = PropertiesService.getScriptProperties().getProperty('CALENDAR_SECRET');
  if (!s) throw new Error('Chưa đặt CALENDAR_SECRET trong Script Properties.');
  return s;
}

function call_(path, method, body) {
  const opts = { method: method, headers: { 'X-Calendar-Secret': secret_() }, muteHttpExceptions: true };
  if (body) {
    opts.contentType = 'application/json';
    opts.payload = JSON.stringify(body);
  }
  const res = UrlFetchApp.fetch(CONFIG.BOT_URL + path, opts);
  if (res.getResponseCode() !== 200) throw new Error('Bot trả lỗi ' + res.getResponseCode() + ': ' + res.getContentText());
  return JSON.parse(res.getContentText());
}

function botCalendar_() {
  const found = CalendarApp.getCalendarsByName(CONFIG.CALENDAR_NAME);
  if (found.length) return found[0];
  return CalendarApp.createCalendar(CONFIG.CALENDAR_NAME, { color: CalendarApp.Color.TEAL });
}

// ---------------- Đồng bộ ----------------

function dongBo() {
  const data = call_('', 'get');
  const cal = botCalendar_();
  const now = new Date();
  const from = new Date(now.getTime() - 30 * 86400000);
  const to = new Date(now.getTime() + 800 * 86400000);
  const existing = {};
  cal.getEvents(from, to).forEach(function (e) {
    const id = e.getTag(TAG);
    if (!id) return;                                  // sự kiện anh tự thêm vào lịch này: giữ nguyên
    if (existing[id]) { e.deleteEvent(); return; }    // bản trùng do script tạo
    existing[id] = e;
  });

  const keep = {};
  data.tasks.forEach(function (t) {
    const id = String(t.id);
    keep[id] = true;
    const start = new Date(t.start);
    const end = new Date(start.getTime() + CONFIG.EVENT_MINUTES * 60000);
    const day = new Date(t.date + 'T00:00:00');
    const desc = 'Từ bot nhắc việc Zalo' + (t.repeat ? ' · lặp lại ' + t.repeat : '') + '. Xong thì nhắn bot: xong ' + id;
    let e = existing[id];
    if (e && (e.isAllDayEvent() !== t.all_day)) { e.deleteEvent(); e = null; }
    if (!e) {
      e = t.all_day ? cal.createAllDayEvent(t.title, day) : cal.createEvent(t.title, start, end);
      e.setTag(TAG, id);
      e.removeAllReminders();   // bot đã nhắc qua Zalo
    } else {
      if (e.getTitle() !== t.title) e.setTitle(t.title);
      if (t.all_day) {
        if (e.getAllDayStartDate().getTime() !== day.getTime()) e.setAllDayDate(day);
      } else if (e.getStartTime().getTime() !== start.getTime()) {
        e.setTime(start, end);
      }
    }
    if (e.getDescription() !== desc) e.setDescription(desc);
  });
  Object.keys(existing).forEach(function (id) {
    if (!keep[id]) existing[id].deleteEvent();   // việc đã xong hoặc đã xoá trên bot
  });
}

function setup() {
  teardown();
  ScriptApp.newTrigger('dongBo').timeBased().everyMinutes(15).create();
  dongBo();
  console.log('Đã đồng bộ vào lịch "' + CONFIG.CALENDAR_NAME + '".');
}

function teardown() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'dongBo') ScriptApp.deleteTrigger(t);
  });
}

// ---------------- Dọn lịch cũ ----------------

function fmt_(d) {
  return Utilities.formatDate(d, Session.getScriptTimeZone(), 'dd/MM/yyyy HH:mm');
}

function cleanupTargets_() {
  const from = new Date();
  from.setHours(0, 0, 0, 0);
  const to = new Date(from.getTime() + CONFIG.CLEANUP_DAYS_AHEAD * 86400000);
  const events = [];
  let skipped = 0;
  CalendarApp.getDefaultCalendar().getEvents(from, to).forEach(function (e) {
    // Chỉ sự kiện anh tự tạo và không mời ai: xoá lời mời của người khác hoặc họp có khách
    // sẽ gửi thư huỷ cho người khác, nên giữ lại.
    if (e.isOwnedByMe() && e.getGuestList().length === 0) events.push(e);
    else skipped++;
  });
  const tasks = [];
  const lists = (Tasks.Tasklists.list({ maxResults: 100 }).items) || [];
  lists.forEach(function (list) {
    let token;
    do {
      const page = Tasks.Tasks.list(list.id, {
        maxResults: 100, pageToken: token,
        showCompleted: CONFIG.CLEANUP_COMPLETED_TASKS, showHidden: CONFIG.CLEANUP_COMPLETED_TASKS,
      });
      (page.items || []).forEach(function (t) { tasks.push({ list: list, task: t }); });
      token = page.nextPageToken;
    } while (token);
  });
  return { from: from, to: to, events: events, tasks: tasks, skipped: skipped };
}

function fingerprint_(x) {
  const parts = x.events.map(function (e) { return e.getId() + '@' + e.getStartTime().getTime(); })
    .concat(x.tasks.map(function (t) { return t.list.id + '/' + t.task.id; }));
  parts.sort();
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, parts.join('|'));
  return Utilities.base64Encode(digest);
}

function xemTruocXoa() {
  const x = cleanupTargets_();
  const lines = ['🗑 XEM TRƯỚC dọn Google Calendar (chưa xoá gì):'];
  lines.push('Sự kiện anh tự tạo trong lịch chính, từ ' + fmt_(x.from).slice(0, 10) + ' đến ' +
             fmt_(x.to).slice(0, 10) + ': ' + x.events.length);
  x.events.slice(0, 40).forEach(function (e) {
    lines.push('• ' + (e.isAllDayEvent() ? fmt_(e.getAllDayStartDate()).slice(0, 10) : fmt_(e.getStartTime())) +
               ' ' + e.getTitle() + (e.isRecurringEvent() ? ' (một lần của chuỗi lặp lại)' : ''));
  });
  if (x.events.length > 40) lines.push('… và ' + (x.events.length - 40) + ' sự kiện nữa (xem Execution log).');
  lines.push('Việc trong Google Tasks' + (CONFIG.CLEANUP_COMPLETED_TASKS ? '' : ' chưa hoàn thành') + ': ' + x.tasks.length);
  x.tasks.slice(0, 40).forEach(function (t) { lines.push('• [' + t.list.title + '] ' + (t.task.title || '(không tên)')); });
  if (x.tasks.length > 40) lines.push('… và ' + (x.tasks.length - 40) + ' việc nữa.');
  lines.push('Giữ lại ' + x.skipped + ' sự kiện là lời mời của người khác hoặc có khách mời.');
  lines.push('Đồng ý thì mở Apps Script, chạy hàm xacNhanXoa trong 24 giờ. Script sẽ sao lưu ra Google Drive trước khi xoá.');
  const text = lines.join('\n');
  console.log(text);
  x.events.slice(40).forEach(function (e) { console.log('• ' + fmt_(e.getStartTime()) + ' ' + e.getTitle()); });
  PropertiesService.getUserProperties().setProperty(PREVIEW_KEY,
    JSON.stringify({ at: Date.now(), fp: fingerprint_(x), events: x.events.length, tasks: x.tasks.length }));
  call_('/report', 'post', { text: text });
}

function xacNhanXoa() {
  const store = PropertiesService.getUserProperties();
  const saved = JSON.parse(store.getProperty(PREVIEW_KEY) || 'null');
  if (!saved || Date.now() - saved.at > 24 * 3600000) {
    throw new Error('Chưa xem trước hoặc bản xem trước đã quá 24 giờ. Chạy xemTruocXoa trước.');
  }
  const x = cleanupTargets_();
  if (fingerprint_(x) !== saved.fp) {
    throw new Error('Lịch đã thay đổi so với lúc xem trước. Chạy lại xemTruocXoa để xem danh sách mới.');
  }
  const backup = {
    created: new Date().toISOString(),
    events: x.events.map(function (e) {
      return { title: e.getTitle(), allDay: e.isAllDayEvent(), start: e.getStartTime().toISOString(),
               end: e.getEndTime().toISOString(), location: e.getLocation(), description: e.getDescription(),
               recurring: e.isRecurringEvent() };
    }),
    tasks: x.tasks.map(function (t) { return { list: t.list.title, task: t.task }; }),
  };
  const file = DriveApp.createFile('nhacviec-sao-luu-calendar-' + Date.now() + '.json',
                                   JSON.stringify(backup, null, 2), 'application/json');
  x.events.forEach(function (e, i) { e.deleteEvent(); if (i % 20 === 19) Utilities.sleep(1000); });
  x.tasks.forEach(function (t, i) { Tasks.Tasks.remove(t.list.id, t.task.id); if (i % 20 === 19) Utilities.sleep(1000); });
  store.deleteProperty(PREVIEW_KEY);
  const text = '✅ Đã dọn Google Calendar: xoá ' + x.events.length + ' sự kiện và ' + x.tasks.length +
    ' việc Google Tasks.\nSao lưu: ' + file.getUrl() +
    '\nSự kiện khôi phục được từ Thùng rác của Google Calendar trong 30 ngày. Việc Google Tasks không có thùng rác, xem lại trong tệp sao lưu.';
  console.log(text);
  call_('/report', 'post', { text: text });
}
