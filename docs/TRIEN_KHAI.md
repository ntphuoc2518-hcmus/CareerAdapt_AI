# Triển khai CareerAdapt AI cho người dùng công khai

Hướng dẫn này áp dụng từ phiên bản 5.87.0. Có hai cách:

- **Cách A (khuyên dùng): Docker Compose.** Gồm máy chủ web, Caddy lo HTTPS tự động, và một dịch vụ sao lưu mỗi ngày.
- **Cách B:** chạy trực tiếp trên máy chủ Linux bằng systemd, khi cần chạy code của học viên trong container riêng.

## 1. Chuẩn bị chung

1. **Máy chủ Linux.** Tối thiểu 2 CPU, 4 GB RAM, ổ đĩa 20 GB. Mở cổng 80 và 443.
2. **Tên miền.** Trỏ bản ghi A hoặc AAAA về máy chủ, ví dụ `careeradapt.example.vn`.
3. **Tài khoản gửi mail SMTP.** Ví dụ Gmail Workspace, Zoho, Amazon SES hoặc Brevo.
   - Không có SMTP thì ở production hệ thống **không gửi** email xác nhận và đặt lại mật khẩu, chỉ ghi lỗi vào nhật ký.
4. **Tệp `.env`.** Sao chép `.env.example` thành `.env` rồi điền. **Không đưa `.env` lên Git.**

   | Biến | Giá trị |
   |---|---|
   | `CAREERADAPT_DOMAIN` | `careeradapt.example.vn` |
   | `CAREERADAPT_PUBLIC_URL` | `https://careeradapt.example.vn` (dùng trong liên kết gửi qua email) |
   | `CAREERADAPT_ALLOWED_HOSTS` | `careeradapt.example.vn` |
   | `CAREERADAPT_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `CAREERADAPT_MAIL_FROM` | thông tin máy chủ mail |
   | `LLM_PROVIDER=gemini`, `LLM_API_KEY` | khóa Gemini. Giữ `AI_DAILY_TOKENS_PER_USER` và `AI_DAILY_TOKENS_TOTAL` để chặn chi phí |
   | `CAREERADAPT_ENABLE_DEMO_TOOLS=false`, `CAREERADAPT_ENABLE_FAULT_INJECTION=false` | luôn tắt khi công khai |

5. **Đăng nhập bằng Google (không bắt buộc).**
   1. Trên Google Cloud Console, tạo OAuth Client loại "Web application".
   2. Ở mục Authorized redirect URI, thêm `https://<tên miền>/api/v1/auth/google/callback`.
   3. Điền `GOOGLE_CLIENT_ID` và `GOOGLE_CLIENT_SECRET` vào `.env`.
   - Để trống thì nút Google không hiện.
   - Chỉ tài khoản học viên dùng được Google; quản trị viên vẫn đăng nhập bằng mật khẩu.
6. **Email liên hệ.** Điền email liên hệ thật vào `frontend/legal.html`, chỗ đánh dấu `data-legal-contact`, ở cả hai ngôn ngữ.

## 2. Cách A: Docker Compose

```bash
docker compose up -d --build
docker compose ps                                  # app phải ở trạng thái healthy
docker compose exec app python -m backend.create_admin   # tạo quản trị viên đầu tiên
```

- **Thành phần:**
  - `app`: máy chủ web chạy bằng người dùng không có quyền root, hệ thống tệp chỉ đọc. Dữ liệu nằm trong volume `careeradapt-data` (`/var/lib/careeradapt`).
  - `proxy`: Caddy tự xin và gia hạn chứng chỉ Let's Encrypt, chỉ chuyển yêu cầu tới `app` khi `/health/ready` báo sẵn sàng.
  - `backup`: sao lưu mỗi 24 giờ vào `/var/lib/careeradapt/backups`, giữ 14 ngày.
- **Xem nhật ký:** `docker compose logs -f app`. Tệp nhật ký nằm ở `/var/lib/careeradapt/logs/careeradapt.log`.
- **Cập nhật phiên bản:**
  1. `git pull`
  2. `docker compose up -d --build`. Migration chỉ thêm bảng hoặc cột và tự sao lưu trước khi đổi cấu trúc.
- **Chạy code của học viên:** trong Compose, code chạy bằng tiến trình con (`CAREERADAPT_SANDBOX=process`) bên trong container `app`. Container đã có giới hạn: không quyền root, chỉ đọc, `no-new-privileges`, bỏ mọi capability. Tuy vậy code vẫn chạy chung container với máy chủ. Muốn tách hẳn, dùng Cách B với `CAREERADAPT_SANDBOX=docker`.

## 3. Cách B: chạy trực tiếp với systemd

1. Cài Python 3.13, rồi tạo môi trường:

   ```bash
   python3.13 -m venv .venv
   .venv/bin/pip install -r requirements.lock
   ```

2. Dựng image sandbox: `docker build -t careeradapt-sandbox:1 sandbox`. Sau đó đặt `CAREERADAPT_SANDBOX=docker` trong `.env`.
3. Tạo dịch vụ `/etc/systemd/system/careeradapt.service`:

   ```ini
   [Unit]
   Description=CareerAdapt AI
   After=network-online.target

   [Service]
   User=careeradapt
   WorkingDirectory=/srv/careeradapt
   Environment=CAREERADAPT_ENV=production CAREERADAPT_OPEN_BROWSER=false HOST=127.0.0.1 PORT=8000 CAREERADAPT_LOG_DIR=/srv/careeradapt/logs
   ExecStart=/srv/careeradapt/.venv/bin/python run.py
   Restart=on-failure

   [Install]
   WantedBy=multi-user.target
   ```

4. Đặt Caddy hoặc Nginx phía trước để có HTTPS. Caddyfile chỉ cần `careeradapt.example.vn { reverse_proxy 127.0.0.1:8000 }`.
5. Sao lưu hằng ngày bằng cron: `0 2 * * * cd /srv/careeradapt && .venv/bin/python scripts/backup.py --dest /srv/backups`

## 4. Sao lưu và khôi phục

- **Nội dung một bản sao lưu:** CSDL học tập, CSDL tài khoản và tệp chỉnh sửa ngân hàng câu hỏi, kèm `manifest.json` ghi số dòng và mã SHA-256.
  - Sao lưu dùng cơ chế backup trực tuyến của SQLite, an toàn khi máy chủ đang chạy.
  - Mỗi bản được mở lại và chạy `PRAGMA integrity_check`.
  - Bản lỗi bị đổi tên thành `*.FAILED`, và lệnh trả mã 1.
- **Kiểm tra một bản:** `python scripts/backup.py --verify backups/20261128-020000`
- **Đưa bản sao lưu ra khỏi máy chủ:** ổ khác hoặc dịch vụ lưu trữ, ví dụ bằng `rclone` hay `rsync`. Nếu máy chủ hỏng, bản sao lưu nằm trên chính nó cũng mất.
- **Khôi phục** (lệnh `--restore`):
  1. Dừng máy chủ: `docker compose stop app backup`
  2. Chạy:

     ```bash
     docker run --rm -v <tên-project>_careeradapt-data:/var/lib/careeradapt careeradapt-app:5.87          python scripts/backup.py --restore /var/lib/careeradapt/backups/<thư-mục> --yes
     ```

     Lệnh chỉ chạy với bản đạt `--verify`. Nó tự lưu dữ liệu hiện tại thành một bản sao lưu mới trước khi ghi đè, nên có thể hoàn tác.
     Lệnh ghi bằng cơ chế backup của SQLite: không cần xóa tệp `-wal` hay `-shm`, không xóa gì cả.
  3. Khởi động lại: `docker compose start app backup`. Khoảng 10 giây sau, Caddy chuyển yêu cầu vào lại.
- **Diễn tập:** nên khôi phục thử ít nhất một lần trước khi công khai, trên một máy khác.

- **Múi giờ:** tên thư mục sao lưu và thời gian trong nhật ký của container là giờ UTC (giờ Việt Nam trừ 7).

## 5. Sức chịu tải

Kết quả đo ngày 28/11/2026, phiên bản 5.88, trên một laptop 8 nhân. Máy chạy cả máy chủ lẫn công cụ đo, và mỗi người dùng ảo gửi yêu cầu liên tục, không nghỉ:

| Cấu hình | Người dùng ảo cùng lúc | Yêu cầu/giây | p50 / p95 | Lỗi |
|---|---|---|---|---|
| 1 tiến trình | 50 | 159 | 286 / 553 ms | 0 |
| 1 tiến trình | 100 | 147 | 595 / 888 ms | 0 |
| `CAREERADAPT_WORKERS=4` | 50 | 310 | 124 / 370 ms | 0 |
| `CAREERADAPT_WORKERS=4` | 100 | 302 | 263 / 633 ms | 0 |

- Người dùng thật thường mở vài trang mỗi phút, nên 100 người dùng ảo gửi liên tục nặng hơn nhiều so với 100 người thật.
- **Khuyên dùng:** đặt `CAREERADAPT_WORKERS` bằng số nhân CPU của máy chủ, tối đa khoảng 4, trong `.env`.
- Trang chậm nhất là Xếp hạng và lương (tính lại bảng xếp hạng mỗi lần mở).
- Lần đo này không gồm chấm bài có chạy code hay gọi AI; hai việc đó tốn tài nguyên nhất và đã có giới hạn riêng (`CAREERADAPT_GRADING_WORKERS`, hạn mức token AI).

## 6. Theo dõi khi đang chạy

- **Theo dõi uptime:** `GET /health/ready` trả 200 khi đọc được cả hai CSDL và 503 khi không. Gắn vào UptimeRobot hoặc Better Stack.
- **Mã yêu cầu:** mỗi phản hồi có header `X-Request-ID`. Khi có lỗi ngoài dự kiến, người dùng thấy thông báo kèm mã này, và nhật ký ghi lỗi đầy đủ cùng mã. Tìm bằng `grep <mã> careeradapt.log`.
- **Sentry (không bắt buộc):** cài gói `sentry-sdk` rồi đặt `SENTRY_DSN`. Không gửi cookie, header đăng nhập hay IP.
- **Không bao giờ ghi vào nhật ký:** mật khẩu, mã phiên, mã xác nhận, nội dung bài làm.

## 7. Chạy thử trên một máy, không đụng tới `.env`

```bash
CAREERADAPT_ENV_FILE=/đường/dẫn/test.env CAREERADAPT_DOMAIN=localhost CAREERADAPT_HTTP_PORT=8080 CAREERADAPT_HTTPS_PORT=8443     docker compose -p catest up -d --build
```

- `test.env` chỉ cần các biến sau, không cần khóa AI:
  - `CAREERADAPT_PUBLIC_URL=https://localhost:8443`
  - `CAREERADAPT_ALLOWED_HOSTS=localhost`
  - `LLM_PROVIDER=mock`
- Caddy dùng chứng chỉ cục bộ, nên trình duyệt sẽ cảnh báo. Đây là chuyện bình thường khi chạy thử.
- Dọn sau khi thử: `docker compose -p catest down -v` (xóa cả dữ liệu thử).

## 8. Kiểm tra trước khi mở cho mọi người

- [ ] Có HTTPS. Trang `/docs` trả 404 (tắt khi production).
- [ ] Tạo tài khoản mới: nhận email xác nhận; chưa xác nhận thì không đăng nhập được; xác nhận xong thì đăng nhập được.
- [ ] Quên mật khẩu: nhận email, đặt lại được.
- [ ] Trang `/chinh-sach` có email liên hệ thật.
- [ ] Tạo quản trị viên đầu tiên, rồi kiểm tra trang Quản trị.
- [ ] `/health/ready` trả 200. Đã gắn theo dõi uptime.
- [ ] Có ít nhất một bản sao lưu đạt `--verify`, và đã khôi phục thử một lần.
- [ ] Đã đặt hạn mức token AI phù hợp ngân sách.
