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
- Thống kê chi phí AI: nhắn `chi phí` để xem số lần gọi, token vào/ra, tiền (USD và VND) của hôm nay, tháng này, tổng, và dự kiến cả tháng. Tóm tắt sáng có thêm dòng chi phí hôm qua.
- Giờ yên tĩnh 21:00 đến 5:00: không gửi nhắc lẻ.
- Chỉ trả lời đúng tài khoản Zalo của bạn (`OWNER_CHAT_ID`).

## Cách hoạt động

| Phần | Cách làm |
| --- | --- |
| Nhận tin | Zalo Bot gọi webhook `POST /api/zalo`, có kiểm tra header `X-Bot-Api-Secret-Token` |
| Hiểu câu | OpenAI Responses API, mô hình `gpt-6-luna`, reasoning effort thấp, trả JSON theo schema (strict). Có thể đổi sang Claude bằng `AI_PROVIDER=anthropic` |
| Lưu dữ liệu | Upstash Redis, một khoá JSON |
| Hẹn giờ | Vercel Schedules trong `vercel.json`: `tick` mỗi 15 phút (nhắc, báo trễ hạn, chuyển việc lặp lại), `morning` 5:00, `nag` mỗi 2 giờ 7:00 đến 21:00, `week` 20:00 Chủ nhật |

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

   Không bắt buộc: `OPENAI_MODEL` (mặc định `gpt-6-luna`), `DEFAULT_REMIND_MINUTES` (mặc định `1440,60`), `REPEAT_REMIND_MINUTES` cho việc lặp lại (mặc định `30,0`), `QUIET_START`, `QUIET_END`.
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

## Chạy kiểm thử

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

Kiểm thử dùng Redis giả trong bộ nhớ và giả lập Zalo, OpenAI, Claude, nên không cần mạng hay khoá API.
