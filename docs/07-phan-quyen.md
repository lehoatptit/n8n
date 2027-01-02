# Phân quyền quản trị viên và người dùng: phân tích nghiệp vụ

Nối tiếp [tài liệu 01](01-nghiep-vu.md) và [05](05-portal.md). Kiểm thử: [tài liệu 08](08-test-case-phan-quyen.md).

## 1. Mục tiêu và vai trò

Nhiều người cùng làm video trên một bộ kênh Facebook, Instagram, TikTok, YouTube. Người dùng sản xuất nội dung; quản trị viên duyệt, đăng và giữ cấu hình.

| Vai trò | Là ai | Làm gì |
|---|---|---|
| Quản trị viên | Chủ kênh, trưởng nhóm | Toàn quyền: duyệt, lịch đăng, cấu hình, tài khoản, ma trận quyền |
| Người dùng | Người làm nội dung | Tạo và sửa nội dung **của mình**, gửi duyệt, theo dõi kết quả |
| Hệ thống (n8n) | Máy hẹn giờ | Gọi `/api` bằng token, không đăng nhập web |

**Quản trị viên gốc** là tài khoản `admin` với mật khẩu `REVIEW_PASSWORD` trong `.env`. Không khóa, không hạ quyền được, nên hệ thống luôn còn ít nhất một quản trị viên. Mật khẩu đổi được trên web, xem BR42.

## 2. Luồng nghiệp vụ

### 2.1 Từ ý tưởng đến bài đăng

```mermaid
flowchart TD
  subgraph U[Người dùng]
    A[Thêm ý tưởng] --> B[Viết và dựng video]
    A2[Tải video dựng sẵn]
    S[Sửa lời đọc theo góp ý]
    V[Theo dõi lịch và kết quả]
  end
  subgraph Q[Quản trị viên]
    D{Xem và duyệt}
    P[Chọn nền tảng, caption, giờ]
  end
  B --> D
  A2 --> D
  D -->|Từ chối kèm lý do| S
  S -->|Dựng lại| D
  D -->|Đạt| P
  P --> E[Hệ thống đăng theo lịch]
  E --> V
```

1. Người dùng thêm ý tưởng rồi bấm "Viết và dựng ngay", hoặc tải video dựng sẵn.
2. Video xong chuyển sang **Chờ duyệt**. Telegram báo cho quản trị viên.
3. Quản trị viên duyệt (chọn nền tảng, sửa caption, chọn giờ) hoặc từ chối kèm lý do.
4. Bị từ chối: người dùng đọc lý do, sửa lời đọc, video dựng lại và quay về **Chờ duyệt**. Video tải sẵn thì xóa và tải bản mới.
5. Được duyệt: người dùng xem lịch và trạng thái đăng bài của mình, không đổi được lịch.

### 2.2 Vòng đời tài khoản

```mermaid
stateDiagram-v2
  [*] --> MatKhauTam: Quản trị viên tạo
  MatKhauTam --> HoatDong: Người dùng đăng nhập và tự đổi mật khẩu
  HoatDong --> MatKhauTam: Quản trị viên đặt lại mật khẩu
  HoatDong --> DaKhoa: Khóa
  MatKhauTam --> DaKhoa: Khóa
  DaKhoa --> HoatDong: Mở khóa
```

Chỉ khóa, không xóa tài khoản, để nội dung và nhật ký vẫn biết ai đã làm.

## 3. Ma trận phân quyền

✅ luôn có · ❌ không bao giờ có · 🔓 mặc định bật · 🔒 mặc định tắt. Hai loại sau quản trị viên đổi được bằng công tắc tại trang Thành viên (`/portal/users`), có hiệu lực ngay.

| Mã quyền | Chức năng | Quản trị viên | Người dùng | Phạm vi của người dùng |
|---|---|:-:|:-:|---|
| (không cần) | Tổng quan, danh sách video, lịch đăng | ✅ | ✅ | Nội dung của mình |
| (không cần) | Đổi mật khẩu của mình | ✅ | ✅ | Chính mình |
| `content.create` | Thêm, sửa ý tưởng; tải video dựng sẵn | ✅ | 🔓 | Của mình |
| `content.produce` | Viết và dựng video, sửa lời đọc, thử lại khi lỗi (tốn phí AI) | ✅ | 🔓 | Của mình |
| `content.delete` | Xóa nội dung chưa có bài đăng | ✅ | 🔓 | Của mình |
| `assets.upload` | Xem và tải ảnh nền | ✅ | 🔓 | Kho chung |
| `content.view_all` | Xem nội dung của mọi người | ✅ | 🔒 | Tất cả, chỉ xem |
| `content.approve` | Duyệt, từ chối, khôi phục, đưa về chờ duyệt, đăng thêm nền tảng | ✅ | 🔒 | Nội dung xem được |
| `schedule.manage` | Đăng ngay, đổi giờ, hủy, khôi phục, sửa caption, xử lý bài lỗi | ✅ | 🔒 | Nội dung xem được |
| `muse.create` | Tạo video MUSE (tính phí theo giây) | ✅ | 🔒 | Của mình |
| `assets.delete` | Xóa ảnh nền dùng chung | ✅ | 🔒 | Kho chung |
| `settings.manage` | Khóa API, hạn mức, kiểm tra kết nối, giọng đọc | ✅ | ❌ | |
| `logs.view` | Nhật ký hoạt động | ✅ | ❌ | |
| `users.manage` | Tài khoản và ma trận phân quyền | ✅ | ❌ | |

Ba quyền cuối bị khóa cứng: bật cho người dùng là cho họ thay token kênh hoặc tự nâng quyền.

## 4. Quy tắc nghiệp vụ

| Mã | Quy tắc |
|---|---|
| BR28 | Máy chủ kiểm tra quyền ở mọi yêu cầu. Ẩn nút chỉ để giao diện gọn |
| BR29 | Người dùng chỉ thấy nội dung mình tạo; nội dung người khác báo "không tìm thấy", giống mã không tồn tại |
| BR30 | `content.view_all` chỉ cho xem; sửa, dựng, xóa vẫn chỉ trên nội dung của mình |
| BR31 | Nội dung có trước khi nâng cấp và nội dung do API tạo không có chủ, chỉ ai xem được tất cả mới thấy |
| BR32 | Từ chối ghi được lý do (tối đa 500 ký tự); người tạo thấy lý do và sửa lời đọc để gửi lại |
| BR33 | Video đổi sau khi người duyệt mở trang thì lệnh duyệt bị từ chối, phải xem lại bản mới |
| BR34 | Tài khoản mới hoặc vừa đặt lại mật khẩu phải đổi mật khẩu trước khi dùng chức năng khác |
| BR35 | Khóa tài khoản, đặt lại mật khẩu: mọi phiên của tài khoản đó mất ngay |
| BR36 | Đổi vai trò, đổi ma trận: áp dụng từ yêu cầu kế tiếp, không cần đăng nhập lại |
| BR37 | Không ai tự khóa hoặc tự đổi vai trò của mình; không ai khóa, hạ quyền hay đặt lại mật khẩu quản trị viên gốc trên web |
| BR38 | Tên đăng nhập 3-32 ký tự `a-z 0-9 . _ -`, không trùng, không phân biệt hoa thường. Mật khẩu 10-128 ký tự |
| BR39 | Sai mật khẩu 10 lần trong 5 phút thì khóa tạm **riêng tên đăng nhập đó** 5 phút |
| BR40 | Nhật ký ghi ai làm. Việc hẹn giờ và chạy nền ghi là "hệ thống" |
| BR41 | Hạn mức AI, MUSE và đăng bài tính chung cả hệ thống, không chia theo người |
| BR42 | Quản trị viên gốc tự đổi mật khẩu tại menu **Quản trị → Đổi mật khẩu**; từ đó `REVIEW_PASSWORD` không đăng nhập được nữa. Quên thì đổi `REVIEW_PASSWORD` trong `.env` sang giá trị **khác** rồi chạy `docker compose up -d app`: mật khẩu trên web bị bỏ, mọi người đăng nhập lại |

## 5. Tiêu chí nghiệm thu

| Mã | Khi | Thì |
|---|---|---|
| AC10 | Người dùng gọi thẳng đường dẫn không có quyền | Bị chặn 403, dữ liệu không đổi |
| AC11 | Người dùng A mở hoặc thao tác nội dung của B | "Không tìm thấy nội dung", dữ liệu không đổi |
| AC12 | Quản trị viên tắt một quyền khi người dùng đang mở trang | Thao tác kế tiếp bị chặn |
| AC13 | Quản trị viên từ chối kèm lý do | Người tạo thấy lý do, sửa, video quay lại chờ duyệt |
| AC14 | Nâng cấp từ bản cũ | Nội dung, lịch, cấu hình, đăng nhập `admin` giữ nguyên |

## 6. Bàn giao cho dev

| Việc | Nơi sửa |
|---|---|
| Danh sách quyền, mặc định, kiểm tra quyền | `app/autopost/perms.py` |
| Đường dẫn nào cần quyền nào | `PAGE_PERMS` và `required()` trong `app/autopost/perms.py` |
| Tài khoản, mật khẩu (scrypt), phiên | `app/autopost/auth.py` |
| Bảng `account`; cột `content.owner_id`, `session.user_id`, `event.actor` (tự thêm khi khởi động) | `app/autopost/core.py` |
| Chặn tại máy chủ | `app/autopost/web.py` |
| Màn hình Người dùng, Phân quyền, Tài khoản | `app/autopost/portal.py` |

Thêm chức năng mới: khai báo đường dẫn trong `perms.py`. Đường dẫn chưa khai báo thì chỉ quản trị viên gọi được.

### Triển khai

Trên máy chủ, script tự tìm ứng dụng ở cổng 8010, sao lưu, cập nhật, và quay lại bản cũ nếu bản mới không chạy được. Không cần sửa `.env` hay nginx.

```bash
curl -fsSL https://raw.githubusercontent.com/lehoatptit/n8n/main/deploy/update.sh -o /root/autopost-update.sh
bash /root/autopost-update.sh            # cập nhật
bash /root/autopost-update.sh rollback   # quay về bản trước, khi cần
```

Quay về bản cũ giữ nguyên dữ liệu nhưng đăng xuất mọi người, vì bản cũ coi mọi phiên là quản trị viên.

## 7. Giới hạn đã biết

- File trong `/media` mở được cho ai có đường dẫn (tên ngẫu nhiên), vì Instagram cần tải về. Phân quyền không áp dụng cho link này.
- Chỉ có hai vai trò; quyền đặt theo vai trò, không theo từng người.
- Không có email quên mật khẩu: quản trị viên đặt lại.
- Người lạ biết tên đăng nhập có thể cố tình nhập sai để tài khoản đó phải chờ 5 phút.
