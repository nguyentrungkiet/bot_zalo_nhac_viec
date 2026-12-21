# Bot nhắc việc qua Zalo

Bot Zalo cá nhân: bạn nhắn lịch họp, công việc bằng câu tự nhiên ("họp phòng 9h sáng mai ở P.302"),
bot ghi nhớ và nhắc trước hạn. Chạy miễn phí trên Vercel (gói Hobby), viết bằng Python (FastAPI).

## Tính năng

- Thêm việc bằng câu tiếng Việt tự nhiên, nhiều việc trong một tin. AI (mặc định OpenAI `gpt-6-luna`) tách tên việc, ngày, giờ, mức nhắc.
- Nhắc trước 1 ngày và 1 giờ (đổi được từng việc: "nhắc trước 30 phút").
- Việc lặp lại: hằng ngày, theo thứ trong tuần, trừ một số ngày, hằng tháng. Ví dụ "điểm danh học sinh và chấm công trợ giảng 20h mỗi tối trừ thứ 6", "đóng tiền điện ngày 5 hằng tháng". Mặc định nhắc trước 30 phút và đúng giờ; xong lần nào thì bot chuyển sang lần kế tiếp; lần bị bỏ lỡ tự chuyển sang ngày hôm sau.
- Báo trễ hạn: việc qua hạn mà chưa xong được báo ngay một lần (ngoài giờ yên tĩnh), sau đó tiếp tục có trong tóm tắt sáng và nhắc 2 giờ/lần.
- Tổng kết tuần: 20:00 Chủ nhật, gồm việc đã xong trong 7 ngày, việc quá hạn, việc 7 ngày tới, số ghi chú, chi phí AI tuần. Xem bất cứ lúc nào bằng `tổng kết tuần`.
- Ghi chú nhanh: `ghi chú: mua mực in` để thêm, `ghi chú` để xem, `xoá ghi chú 2` để xoá.
- Tóm tắt lúc 5:00 sáng: việc hôm nay và việc quá hạn.
- Mỗi 2 giờ từ 7:00 đến 21:00: nhắc các việc hôm nay chưa xong (không có việc thì im lặng).
- Lệnh ngắn không cần AI: `ds`, `hôm nay`, `mai`, `tuần này`, `quá hạn`, `xong 3`, `xoá 3`, `help`.
- Dời việc: "dời việc 3 sang 10h thứ 5".
- Hoãn nhắc: `hoãn 3` (30 phút), `hoãn 3 2 tiếng`, `hoãn 15p` (không ghi số thì hoãn việc vừa được nhắc), hoặc nhắn tự nhiên "1 tiếng nữa nhắc lại". Lần nhắc hoãn vẫn gửi dù việc đã quá giờ; hoãn lại lần nữa thì thay lần hoãn cũ.
- Thống kê tháng: `thống kê tháng`, `thống kê tháng trước`; bot tự gửi thống kê tháng trước lúc 8:00 ngày 1. Gồm số lần hoàn thành, tỷ lệ việc xong đúng hạn, việc chưa xong, tỷ lệ làm đủ của từng việc lặp lại, số lịch công tác, số việc và ghi chú thêm mới, chi phí AI.
- Thống kê chi phí AI: nhắn `chi phí` để xem số lần gọi, token vào/ra, tiền (USD và VND) của hôm nay, tháng này, tổng, và dự kiến cả tháng. Tóm tắt sáng có thêm dòng chi phí hôm qua.
- Lịch công tác của trường: 6:00 và 17:00 mỗi ngày bot đọc PDF "Lịch công tác tuần" trên trang của Viện, tự thêm các lịch có tên bạn hoặc "Lãnh đạo các CTĐT", "Lãnh đạo chương trình", "Toàn thể Giảng viên Viện Công nghệ số", nhắc trước 3 giờ. Xem mục [Lịch công tác](#lịch-công-tác).
- Nhắc thư Gmail mới: một Apps Script chạy trong Gmail của bạn, 5 phút kiểm tra một lần, gửi người gửi và tiêu đề những thư quan trọng sang Zalo. Xem mục [Nhắc thư Gmail](#nhắc-thư-gmail). Tắt hoặc bật bằng `tắt gmail`, `bật gmail`.
- Giờ yên tĩnh 21:00 đến 5:00: không gửi nhắc lẻ.
- Chỉ trả lời đúng tài khoản Zalo của bạn (`OWNER_CHAT_ID`).

## Cách hoạt động

| Phần | Cách làm |
| --- | --- |
| Nhận tin | Zalo Bot gọi webhook `POST /api/zalo`, có kiểm tra header `X-Bot-Api-Secret-Token` |
| Hiểu câu | OpenAI Responses API, mô hình `gpt-6-luna`, reasoning effort thấp, trả JSON theo schema (strict). Có thể đổi sang Claude bằng `AI_PROVIDER=anthropic` |
| Lưu dữ liệu | Upstash Redis, một khoá JSON |
| Lịch công tác | Đọc trang danh mục bằng HTTP, tải PDF tuần mới nhất, `pypdf` lấy chữ, AI tách thành từng dòng lịch |
| Nhắc Gmail | Apps Script trong tài khoản Google của bạn gọi `POST /api/gmail`, có kiểm tra header `X-Gmail-Secret` |
| Hẹn giờ | Vercel Schedules trong `vercel.json`: `tick` mỗi 15 phút (nhắc, báo trễ hạn, chuyển việc lặp lại), `morning` 5:00, `nag` mỗi 2 giờ 7:00 đến 21:00, `week` 20:00 Chủ nhật, `lichct` 6:00 và 17:00, `month` 8:00 ngày 1 |

Gói Hobby của Vercel cho lịch chạy lệch tối đa 15 phút, nên tin nhắc có thể đến sớm hoặc trễ khoảng 15 phút.

## Cài đặt

1. **Zalo Bot:** nên tạo lại token trong Zalo Bot Creator (https://zalo.me/s/botcreator/) nếu token cũ đã từng bị lộ.
2. **Vercel:** vào https://vercel.com/new, Import kho GitHub này. Trước khi bấm Deploy, mở Environment Variables và thêm:

   | Biến | Giá trị |
   | --- | --- |
   | `ZALO_BOT_TOKEN` | token của bot |
   | `ZALO_WEBHOOK_SECRET` | chuỗi ngẫu nhiên 8 đến 256 ký tự (chữ, số) |
   | `OWNER_CHAT_ID` | mã chat Zalo của bạn |
   | `CRON_SECRET` | chuỗi ngẫu nhiên tối thiểu 16 ký tự |
   | `OPENAI_API_KEY` | khoá API OpenAI (https://platform.openai.com/api-keys) |

   Không bắt buộc: `GMAIL_SECRET` để bật nhắc thư Gmail (xem mục Nhắc thư Gmail), `OPENAI_MODEL` (mặc định `gpt-6-luna`), `DEFAULT_REMIND_MINUTES` (mặc định `1440,60`), `REPEAT_REMIND_MINUTES` cho việc lặp lại (mặc định `30,0`), `QUIET_START`, `QUIET_END`.
   Giá dùng để ước tính chi phí: `PRICE_INPUT_PER_M` (mặc định `0.10`), `PRICE_OUTPUT_PER_M` (mặc định `0.50`), tính bằng USD cho 1 triệu token, đúng giá `gpt-6-luna`; `USD_VND` (mặc định `26300`). Đổi mô hình thì sửa giá theo https://developers.openai.com/api/docs/pricing.
   Muốn dùng Claude thay OpenAI: đặt `AI_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, và tuỳ chọn `ANTHROPIC_MODEL` (mặc định `claude-opus-5-5`, hoặc `claude-haiku-5-5` cho rẻ).
3. **Upstash Redis:** trong dự án Vercel, mở tab Storage, chọn Upstash for Redis (gói Free), kết nối vào dự án. Vercel tự thêm `KV_REST_API_URL` và `KV_REST_API_TOKEN`. Sau đó Redeploy.
4. **Webhook:** chạy một lần (thay địa chỉ bằng tên miền Vercel của bạn):

   ```bash
   pip install httpx
   ZALO_BOT_TOKEN=... ZALO_WEBHOOK_SECRET=... python scripts/set_webhook.py https://<tên-dự-án>.vercel.app
   ```

5. **Thử:** nhắn `help` cho bot trên Zalo.

Nếu chưa biết `OWNER_CHAT_ID`, để trống, triển khai, nhắn bot một tin: bot sẽ trả lời mã chat của bạn.

## Lịch công tác

Trang https://vcns.tdmu.edu.vn/danh-muc/lich-cong-tac/03f783d0-cfbb-4ddb-a055-5d1e344fa712 đăng mỗi tuần
một bài, lịch nằm trong tệp PDF. Lúc 6:00 và 17:00 bot:

1. đọc 2 bài mới nhất, tải PDF; PDF không đổi so với lần trước thì bỏ qua (không tốn AI);
2. nhờ AI tách PDF thành từng dòng lịch (ngày, giờ bắt đầu, nội dung, thành phần, địa điểm);
3. so cột Nội dung và Thành phần với các cụm cần theo dõi, không phân biệt dấu và chữ hoa;
4. thêm lịch khớp (chưa qua) vào danh sách việc, nhắc trước 3 giờ, rồi nhắn bạn danh sách vừa thêm.

Lịch có nhiều ca (ví dụ coi thi) lấy giờ ca sớm nhất; lịch không ghi giờ nhắc lúc 20:00 hôm trước.
Lịch tự thêm sẽ tự chuyển sang "xong" khi qua giờ, không bị báo quá hạn. Nếu trường đăng lại PDF và một
lịch đã thêm không còn nữa, bot báo để bạn tự xoá. Nhắn `lịch công tác` để kiểm tra ngay và xem các lịch sắp tới.

Biến tuỳ chọn: `LICH_CT_KEYWORDS` (các cụm cách nhau bằng dấu phẩy, mặc định
`Nguyễn Trung Kiệt,Lãnh đạo các CTĐT,Lãnh đạo chương trình,Toàn thể Giảng viên Viện Công nghệ số`),
`LICH_CT_REMIND_MINUTES` (mặc định `180`), `LICH_CT_WEEKS` (mặc định `2`), `LICH_CT_URL`.

## Nhắc thư Gmail

Bot không giữ khoá Gmail nào. Một Google Apps Script chạy ngay trong tài khoản Google của bạn,
lọc thư, rồi chỉ gửi **mã thư, người gửi, tiêu đề, giờ nhận** cho bot. Nội dung thư không rời khỏi Gmail
và không đi qua AI. Bot chỉ lưu mã thư đã nhắc để không nhắc trùng.

Thư được nhắc khi chưa đọc, nhận trong 24 giờ qua, và khớp một trong các điều kiện:

- người gửi nằm trong `IMPORTANT_SENDERS` (ở bất kỳ mục nào của Gmail);
- có nhãn `NhacZalo` (tạo bộ lọc trong Gmail để tự gắn nhãn này);
- nằm trong hộp Chính và tiêu đề có từ trong `KEYWORDS` (mặc định: họp, gấp, hạn, deadline, khẩn).

Thư từ người gửi trong `SKIP_SENDERS` và thư có tiêu đề kiểu mã OTP, mã xác thực bị bỏ qua
(biến `GMAIL_SKIP` trên Vercel). Từ 21:00 đến 5:00 bot không nhận thư; Apps Script gửi lại sau 5:00.
Nhiều thư được gộp vào một tin Zalo, tối đa 10 dòng.

Cài đặt (khoảng 5 phút):

1. Trên Vercel thêm biến `GMAIL_SECRET`: chuỗi ngẫu nhiên tối thiểu 16 ký tự. Redeploy.
2. Mở https://script.google.com bằng tài khoản Gmail cần theo dõi, bấm **New project**, xoá nội dung có sẵn
   trong `Code.gs`, dán toàn bộ tệp [`scripts/gmail_apps_script.js`](scripts/gmail_apps_script.js).
3. Sửa khối `CONFIG` ở đầu tệp: thêm người gửi quan trọng, từ khoá, người gửi cần bỏ qua. Bấm lưu.
4. **Project Settings** (biểu tượng bánh răng) > **Script Properties** > **Add script property**:
   tên `GMAIL_SECRET`, giá trị giống trên Vercel.
5. Quay lại **Editor**, chọn hàm `setup` ở thanh trên, bấm **Run**. Google hỏi quyền: chọn tài khoản,
   bấm **Advanced** > **Go to ... (unsafe)** (vì script do chính bạn tạo, chưa qua Google duyệt) > **Allow**.
6. Xem **Execution log**: dòng "Câu tìm kiếm Gmail" cho biết điều kiện lọc. Có thể dán câu đó vào ô tìm
   kiếm Gmail để thử xem những thư nào sẽ được nhắc.

Đổi cấu hình thì sửa `CONFIG` rồi lưu, không cần chạy lại `setup`. Muốn gỡ hẳn: chạy hàm `teardown`.

Lưu ý riêng tư: tiêu đề thư sẽ đi qua máy chủ Zalo. Đừng đưa vào danh sách người gửi có thư chứa
thông tin nhạy cảm trong tiêu đề.

## Chạy kiểm thử

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

Kiểm thử dùng Redis giả trong bộ nhớ và giả lập Zalo, OpenAI, Claude, nên không cần mạng hay khoá API.
