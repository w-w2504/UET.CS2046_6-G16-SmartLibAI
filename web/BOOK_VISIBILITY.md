# Chính sách ẩn sách trên giao diện demo

`src/services/bookVisibility.ts` là cấu hình dùng chung. Chặn theo work_id để loại các ấn bản cùng tác phẩm; book_id dự phòng dùng cho route/lịch sử chỉ có ID. Khi gặp ấn bản mới của work đã ẩn trong metadata, ghi nhớ ID đó trong bộ nhớ tab để chặn các điểm truy cập chỉ có ID. Không chặn theo tên, tác giả hoặc thể loại.

Phạm vi:

- Khám phá: kiểm tra và tải đủ các trang API trước, rồi lọc, tính tổng hiển thị và phân trang UI trên tập còn lại.
- Search trong Khám phá và trang `/search`: kiểm tra phản hồi gốc trước khi lọc, giữ thứ tự/rank của server, không tính lại score hoặc gọi bù kết quả. Kiểm tra thành viên catalog bỏ qua các item vốn phải ẩn, tránh báo sai lỗi dataset.
- Recommendation/Similar: kiểm tra contract gốc trước, lọc danh sách để hiển thị; không biến trạng thái nghiệp vụ của server thành trạng thái mới. Kệ Similar xử lý danh sách rỗng sau lọc. Seed bị ẩn không được chọn/gửi từ client.
- Chi tiết/Reader: URL sách đã biết bị chặn trước khi mount trang; API client và reader client cũng có guard. Phản hồi chi tiết của ấn bản mới được kiểm tra work_id trước khi trả cho component.
- Seed/favorite/exclude/conflict, sách lưu và lịch sử đọc được lọc khi đọc để không hiện metadata cũ. Đọc storage không tự ghi đè/xóa bản ghi gốc. Hành động thay đổi lựa chọn sau đó vẫn dùng cơ chế lưu chung của ứng dụng.
- Giữ sách khác cùng thể loại/chủ đề, giữ snapshot và bộ lọc hiện tại.

## Giới hạn

Đây là chính sách hiển thị, KHÔNG phải kiểm soát truy cập. API, snapshot, manifest, các báo cáo offline và tài nguyên ảnh tĩnh vẫn giữ nguyên. Người dùng mở DevTools, gọi API hoặc biết URL ảnh vẫn có thể đọc dữ liệu. Muốn chặn mọi truy cập cần chính sách phía backend riêng.

Danh sách Search/Recommendation có thể ngắn hơn k sau lọc; không tự bổ sung hoặc xếp lại. Các rank còn lại có thể không liên tiếp vì giữ rank thật của server. Không sửa schema/contract API, không suy quyền nguồn từ chính sách hiển thị này.

Để hoàn tác: bỏ work_id/book_id tương ứng khỏi cấu hình và reload tab. Các ID ấn bản được ghi nhớ tạm sẽ được đặt lại khi reload. Không cần đổi hoặc build lại snapshot.

## Kiểm tra

```powershell
node web/tests/check_book_visibility.mjs
.venv/Scripts/python.exe -B web/tests/check_book_visibility_browser.py --base-url http://127.0.0.1:3046 --snapshot local-rag-scope10-rc1 --output data/reports/NEW_VISIBILITY_RUN
npm --prefix web run build
```

Node/Vite dùng fixture và mock fetch. Browser test dùng Edge headless với API thật cho catalog/search/storage/route; hai ca ép item bị ẩn vào Similar và danh sách Similar rỗng dùng mock response chủ động, được ghi riêng trong báo cáo. Browser test tạo context riêng, không sửa storage trong tab người dùng. Thư mục output phải mới; ảnh/log/report nằm trong data/reports, không đưa Git public.

Với snapshot local 306 sách hiện tại, catalog frontend còn 305 sách. Đây không phải đổi số lượng catalog bên backend. Tài liệu và test không khẳng định đã khóa truy cập API.
