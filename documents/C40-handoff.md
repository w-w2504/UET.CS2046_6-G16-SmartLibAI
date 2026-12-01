# C40 — Trạng thái protocol và bàn giao

Cập nhật ngày 29/11/2026. Đọc cùng [báo cáo C40](C40.md) và
[bổ sung protocol](C40-protocol-addendum.md). Báo cáo/JSON chấp nhận có điều
kiện cũ giữ nguyên như hồ sơ tại thời điểm lập; thông tin bàn giao mới ở đây.

## Trạng thái

| Phần | Trạng thái được kiểm chứng |
| --- | --- |
| Báo cáo kỹ thuật và điều kiện số học | Đã hoàn thiện trên kết quả freeze; E5 test nDCG@5 0.8359793233978189 cao hơn TF-IDF 0.7797832063834966 và genre 0.47932640926551623 |
| Linh hoạt protocol | Nhóm trưởng đồng ý theo xác nhận do Vân/P02 cung cấp kèm ảnh trao đổi; không tự tạo chữ ký/thời điểm phê duyệt |
| Bộ minh chứng chính thức | Đã đóng gói/upload nội bộ, tải lại và kiểm hash bằng tài khoản đang kết nối |
| Thành viên khác tải/kiểm hash | Chưa có xác nhận thực tế; giữ mở |
| Review và nghiệm thu báo cáo C40 | Còn chờ xác nhận sau review; không suy từ đồng ý protocol |

Giữ công bố nhãn có AI hỗ trợ, 102 cặp test là review chung P4, không phải
chấm độc lập nguyên bản. Có 6 seed/work chung giữa split; chỉ 8 dev/12 test,
pool top-20. Kết luận chỉ áp dụng bộ đánh giá này, không nghiệm thu toàn bộ
FR/E2E/N01 hoặc chất lượng Search/RAG/UX.

## Gói minh chứng nội bộ

Tên: `C40-internal-evidence-20261129-v1.zip`; 94 file, 2.553.290 byte.

SHA-256: `f9cc15eeca4c5fb8bff2fa08d529e315667bc935ca38131abb3a0d56a71d20c8`.

- Release test v3 có scenario/protocol, pool/rankings, nhãn final và audit.
- Freeze/authorization, execution consent/attempt, ledger/receipt và metric
  chính thức; metric dev, bảng từng case, phân tích C33 và nguồn minh chứng.
- Bản năm nhóm code đã khóa, báo cáo C40 và hồ sơ bổ sung protocol; checklist
  review để trống cho người nhận điền.
- Đã validate 330 dev/507 test, mẫu review 66/102; 21 mục khóa và năm nhóm code
  khớp freeze; receipt xác nhận một lượt test chính thức. Không chạy lại metric,
  tạo freeze/authorization mới hoặc sửa dấu sử dụng test.
- Đã tải lại cả ZIP và hồ sơ integrity từ Drive bằng tài khoản hiện tại: đúng
  SHA và toàn bộ 94 file. Quyền chỉ theo tài khoản cụ thể, không anyone/domain;
  không thay quyền có sẵn hoặc tự gửi tin cho người nhận.

Không công khai URL Drive, nhãn/summary/evidence, dữ liệu release hoặc ảnh chat
trong GitHub. Reviewer xin link qua Vân/P02 hoặc Coreach nội bộ; chỉ tài khoản
có quyền mới tải được. Gói không chứa model/serving corpus, không cần chúng để
validate nhãn hoặc đối chiếu freeze/receipt; kiểm lại serving snapshot cần nhận
đúng nguồn từ P4 và đối chiếu source_hashes riêng.

Windows có thể vướng đường dẫn dài ở ledger. Giải nén vào đường dẫn ngắn hoặc
dùng công cụ hỗ trợ long paths; không đổi tên file hay sửa ledger/manifest để
khắc phục. Lượt giải nén đầu bị giới hạn đường dẫn đã giữ log; kiểm round-trip
bằng extended Win32 path sau đó đạt.

## Reviewer cần hoàn tất

1. Tải ZIP, so SHA bên trên và MANIFEST.json; ghi bằng chứng tải/kiểm hash.
2. Đọc báo cáo, các bảng dev/test và phân tích từng case, xác nhận giới hạn và
   provenance AI/joint review được mô tả đúng.
3. Ghi quyết định nghiệm thu báo cáo hoặc yêu cầu sửa cụ thể, không tự chạy lại
   official metric. P02 không tự điền người duyệt/ngày duyệt thay người nhận.

Theo dõi tại [OpenSpec C40](../openspec/changes/c40-recommendation-quality-report/tasks.md).
[PR C40 #35](https://github.com/w-w2504/UET.CS2046_6-G16-SmartLibAI/pull/35)
chỉ có tài liệu tổng hợp/hồ sơ bổ sung phù hợp public; dữ liệu ở Drive hạn chế.
