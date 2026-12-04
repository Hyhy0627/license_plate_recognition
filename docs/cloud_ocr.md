# OCR từ xa

`src/infrastructure/ninerouter_vision.py` là adapter HTTP gọi dịch vụ Vision qua gateway tương thích `/chat/completions`. Backend không chạy mô hình ngôn ngữ/thị giác đó trong tiến trình Python. Dù gateway đặt ở localhost, gateway vẫn có thể chuyển request đến nhà cung cấp bên ngoài.

Service ảnh lấy client qua `src/services/cloud_vision.py`. API video hiện đọc biển cục bộ; adapter Google Gemini trong `src/infrastructure/gemini_vision.py` chỉ phục vụ khi gọi trực tiếp lõi với profile `detailed` và bật OCR từ xa. Hai nhánh dùng giao diện `ICloudVisionClient` trong `src/core/integrations/base.py`.

Khi triển khai kiến trúc phân tán, worker riêng có thể gọi adapter NineRouter cho ảnh. Google Gemini API chỉ được gọi khi profile `detailed` được kích hoạt trực tiếp ở lõi. Khóa API thuộc phía máy chủ. [Kiến trúc triển khai](../README.md#kien-truc-trien-khai)

## Khi nào gọi

| Điểm gọi | Điều kiện |
|---|---|
| API nhận diện ảnh | Thử các nhánh local trước; chỉ gọi nhận diện từ xa khi chưa có biển hợp lệ, client được khởi tạo và gateway được kiểm tra là sẵn sàng. Tối đa một lời gọi nhận diện crop hoặc toàn ảnh trong handler |
| API video | Một luồng `fast`, đọc biển cục bộ và không gửi ứng viên đến Gemini. Lõi còn hỗ trợ Gemini khi chạy trực tiếp profile `detailed` với OCR từ xa được bật |
| Gọi trực tiếp `PlateOCREngine.recognize_plate()` | Truyền `cloud_vision=` khi tạo engine nếu muốn OCR từ xa. Có client, mode `9router` thử remote trước và `hybrid` có thể gọi remote sau lượt đọc local yếu |

Factory tạo client theo yêu cầu khi engine ảnh ở mode `hybrid` hoặc `9router`. `is_available()` thực hiện request kiểm tra riêng có cache, tách khỏi ngân sách gọi nhận diện.

## Dữ liệu gửi đi

- Ảnh ứng viên biển số, ảnh toàn cảnh khi cần dò biển, hoặc crop biển/phương tiện lấy từ video tùy nhánh xử lý.
- Ảnh được tiền xử lý theo method, resize/nén JPEG và mã hóa base64 trong phần nội dung ảnh của request.
- Prompt yêu cầu đọc biển, tên model được cấu hình và các tham số request.
- API key NineRouter nằm trong header Authorization tới gateway; key Gemini nằm trong header `x-goog-api-key` tới Google.

Payload nhận diện không chủ đích chứa mật khẩu người dùng, cookie phiên hoặc database. Tuy nhiên, ảnh toàn cảnh/crop phương tiện có thể chứa nội dung ngoài biển số; không mô tả tính năng này như chỉ gửi chuỗi ký tự.

## Cấu hình và chạy cục bộ

Các biến nằm trong `src/config.py` và [.env.example](../.env.example): ảnh dùng `OCR_ENGINE`, `NINEROUTER_BASE_URL`, `NINEROUTER_API_KEY`, `NINEROUTER_MODEL`, `NINEROUTER_TIMEOUT`; video dùng `GEMINI_API_KEY`, `GEMINI_MODEL`, `VIDEO_GEMINI_TIMEOUT`.

Default code và `.env.example` đều chọn `OCR_ENGINE=hybrid` cho ảnh. Khi chỉ muốn nhận diện local qua API ảnh, đặt `OCR_ENGINE=yolo` trong `.env` rồi khởi động lại backend. API video luôn dùng `fast` cục bộ; `GEMINI_API_KEY`, `GEMINI_MODEL` và `VIDEO_GEMINI_TIMEOUT` chỉ được service dùng khi một job nội bộ chạy profile `detailed`. Không thay API key thật chỉ để chạy test.

Benchmark ảnh local và `scripts/benchmark_video.py` không gửi ảnh qua NineRouter. Khi đánh giá hybrid, dùng manifest riêng, ghi rõ gateway/model/thời gian chờ và tách kết quả khỏi local. Không dùng kết quả hybrid để kết luận hệ thống offline đạt cùng độ chính xác.

Độ trễ, chi phí và mức đóng góp độ chính xác của remote trong đợt đồng bộ tài liệu: **chưa đo**.
