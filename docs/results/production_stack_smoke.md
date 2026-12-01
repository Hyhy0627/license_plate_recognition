# Kiểm thử toàn stack Compose production

Ngày chạy: 25/11/2026. Lệnh: `pwsh -File scripts/smoke_prod_stack.ps1`.

Script tạo project Compose và volume riêng, hai cổng localhost còn trống, chứng chỉ TLS tự ký và mật khẩu ngẫu nhiên. Sau kiểm thử, script xóa container, volume và chứng chỉ của project này. Tệp `.env` hiện có không bị sửa.

| Kiểm tra | Kết quả |
|---|---|
| Build frontend, backend, worker, MinIO và mc | Đạt |
| Frontend qua Nginx HTTPS | Đạt |
| `/api/health`: backend, worker, PostgreSQL, Redis, MinIO | Đạt |
| Đăng ký tài khoản và đọc phiên lưu trong Redis | Đạt |
| Nhận diện `data/benchmarks/video_samples/preview.jpg` qua worker và xem lịch sử | Đạt |
| Tạo, xử lý xong và xem lại job video `bien_so_ro_59V1_84625.webm` qua Redis Stream | Đạt |
| Xuất CSV lịch sử | Đạt |
| Dọn project kiểm thử | Đạt; không còn container hoặc thư mục chứng chỉ tạm |

Image MinIO và mc được build từ binary trong các bản phát hành chính thức của `minio/minio` và `minio/mc`, với SHA256 ghim trong `deploy/minio/`. Cách này thay cho hai image registry không tải được trong lần thử đầu.

Bài kiểm thử xác nhận luồng chức năng chính trên máy này. Chứng chỉ tự ký, mật khẩu tạm và dữ liệu thử không đại diện cho triển khai production; chưa đo tải đồng thời, khả năng phục hồi khi dịch vụ dừng đột ngột hoặc kiểm thử bảo mật.
