/**
 * Nhắc thư Gmail mới qua bot Zalo.
 *
 * Cách cài (chi tiết trong README, mục "Nhắc thư Gmail"):
 *   1. Mở https://script.google.com bằng tài khoản Gmail cần theo dõi, tạo dự án mới,
 *      dán toàn bộ tệp này vào Code.gs.
 *   2. Project Settings > Script Properties: thêm GMAIL_SECRET = giá trị giống biến
 *      GMAIL_SECRET trên Vercel.
 *   3. Sửa CONFIG bên dưới cho đúng ý, chọn hàm setup rồi bấm Run và cấp quyền.
 *
 * Script chỉ gửi mã thư, người gửi, tiêu đề và giờ nhận. Không gửi nội dung thư.
 */

const CONFIG = {
  BOT_URL: 'https://bot-zalo-nhac-viec.vercel.app/api/gmail',
  // Người gửi quan trọng: thư của họ luôn được nhắc, ở bất kỳ mục nào của Gmail.
  IMPORTANT_SENDERS: [
    // 'sep@congty.vn',
    // 'truong.edu.vn',    // cả một tên miền
  ],
  // Thư có nhãn này luôn được nhắc. Tạo bộ lọc trong Gmail để tự gắn nhãn.
  LABEL: 'NhacZalo',
  // Thư trong hộp Chính có tiêu đề chứa một trong các từ này thì được nhắc.
  // Gmail không tự bỏ dấu, nên thêm cả dạng không dấu nếu cần.
  KEYWORDS: ['họp', 'hop', 'gấp', 'gap', 'hạn', 'deadline', 'khẩn'],
  // Người gửi không bao giờ nhắc (ngân hàng, mạng xã hội...).
  SKIP_SENDERS: [
    // 'no-reply@vietcombank.com.vn',
  ],
  // Đặt true để nhắc mọi thư chưa đọc trong hộp Chính, bỏ qua KEYWORDS.
  ALL_PRIMARY: false,
  EVERY_MINUTES: 5,
};

const SENT_KEY = 'SENT_IDS';
const SENT_KEEP = 300;

function quoteTerm_(t) {
  return /[\s()"]/.test(t) ? '"' + t.replace(/"/g, '') + '"' : t;
}

function buildQuery_() {
  const parts = [];
  if (CONFIG.IMPORTANT_SENDERS.length) {
    parts.push('from:(' + CONFIG.IMPORTANT_SENDERS.map(quoteTerm_).join(' OR ') + ')');
  }
  if (CONFIG.LABEL) parts.push('label:' + quoteTerm_(CONFIG.LABEL));
  if (CONFIG.ALL_PRIMARY) {
    parts.push('category:primary');
  } else if (CONFIG.KEYWORDS.length) {
    parts.push('(category:primary subject:(' + CONFIG.KEYWORDS.map(quoteTerm_).join(' OR ') + '))');
  }
  if (!parts.length) throw new Error('CONFIG chưa có điều kiện nào để nhắc.');
  let q = 'is:unread newer_than:1d -in:chats (' + parts.join(' OR ') + ')';
  if (CONFIG.SKIP_SENDERS.length) {
    q += ' -from:(' + CONFIG.SKIP_SENDERS.map(quoteTerm_).join(' OR ') + ')';
  }
  return q;
}

function checkMail() {
  const secret = PropertiesService.getScriptProperties().getProperty('GMAIL_SECRET');
  if (!secret) throw new Error('Chưa đặt GMAIL_SECRET trong Script Properties.');

  const store = PropertiesService.getUserProperties();
  const sent = JSON.parse(store.getProperty(SENT_KEY) || '[]');
  const since = Date.now() - 24 * 3600 * 1000;
  const emails = [];

  GmailApp.search(buildQuery_(), 0, 30).forEach(function (thread) {
    thread.getMessages().forEach(function (m) {
      const id = m.getId();
      if (!m.isUnread() || m.getDate().getTime() < since || sent.indexOf(id) >= 0) return;
      emails.push({ id: id, from: m.getFrom(), subject: m.getSubject(), date: m.getDate().toISOString() });
    });
  });
  if (!emails.length) return;

  const res = UrlFetchApp.fetch(CONFIG.BOT_URL, {
    method: 'post',
    contentType: 'application/json',
    headers: { 'X-Gmail-Secret': secret },
    payload: JSON.stringify({ emails: emails }),
    muteHttpExceptions: true,
  });
  if (res.getResponseCode() !== 200) {
    console.error('Bot trả lỗi ' + res.getResponseCode() + ': ' + res.getContentText());
    return;
  }
  // Giờ yên tĩnh bot trả về danh sách rỗng; thư sẽ được gửi lại sau 5 giờ sáng.
  const accepted = JSON.parse(res.getContentText()).accepted || [];
  store.setProperty(SENT_KEY, JSON.stringify(sent.concat(accepted).slice(-SENT_KEEP)));
}

/** Chạy một lần để tạo lịch kiểm tra định kỳ (xoá lịch cũ nếu có). */
function setup() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'checkMail') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('checkMail').timeBased().everyMinutes(CONFIG.EVERY_MINUTES).create();
  console.log('Câu tìm kiếm Gmail: ' + buildQuery_());
  checkMail();
}

/** Gỡ lịch kiểm tra khi không muốn dùng nữa. */
function teardown() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'checkMail') ScriptApp.deleteTrigger(t);
  });
}
