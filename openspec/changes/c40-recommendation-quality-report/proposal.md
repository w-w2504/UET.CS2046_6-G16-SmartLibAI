## Why

C31/C33 đã có một lượt test chính thức và bằng chứng đóng băng. C40 cần báo cáo
chất lượng Recommendation với baseline, giới hạn và trạng thái nghiệm thu rõ
ràng. Vân/P02 chấp nhận có điều kiện protocol ngoại lệ chỉ để hoàn thiện báo cáo;
đó không phải nghiệm thu của nhóm trưởng hoặc toàn nhóm.

## What Changes

- Xác minh hồ sơ đã khóa và viết documents/C40.md chỉ với số liệu tổng hợp,
  cấu hình, hash truy vết và giới hạn; không công khai nhãn/summary/evidence.
- Ghi xác nhận có điều kiện trong hồ sơ bổ sung, không sửa approval/freeze cũ.
- Tách hoàn thiện báo cáo kỹ thuật, điều kiện số học và nghiệm thu nhóm.
- Nêu phần còn thiếu khi bàn giao trọn bộ chính thức qua nơi lưu nội bộ.
- Không đo official test lần hai, tuning, đổi SPEC, code hoặc dữ liệu freeze;
  không triển khai C36/C44/C48. Sau yêu cầu bàn giao bổ sung của Vân, upload
  minh chứng vào thư mục Drive hạn chế và tạo PR tài liệu riêng; không công
  khai URL Drive hoặc dữ liệu nội bộ trong GitHub.

## Capabilities

### New Capabilities
- `recommendation-quality-report`: báo cáo chất lượng có truy vết, công bố ngoại
  lệ và giới hạn, không tự nghiệm thu nhóm.

### Modified Capabilities
Không thay hành vi API, thuật toán serving hoặc yêu cầu SPEC hiện có.

## Impact

Chỉ tài liệu, hồ sơ xác nhận bổ sung và liên kết README. Dùng lại kết quả
C31/C33 từ snapshot P4 C38; dữ liệu đầy đủ vẫn nội bộ. Giữ change mở cho review,
bàn giao dữ liệu nội bộ đúng quyền và nghiệm thu nhóm còn thiếu.
