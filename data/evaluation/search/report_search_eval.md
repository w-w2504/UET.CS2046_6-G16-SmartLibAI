# C39 — Đánh giá chất lượng Semantic Search

**Đã bàn giao phép đo và phân tích lỗi. C39 chưa đủ điều kiện nghiệm thu.** E5 thấp hơn BM25 `0,018483` nDCG@10 trên bộ test C30. Trên 30 câu test mới, thử nghiệm ngoại tuyến kết hợp E5 và BM25 bằng RRF cao hơn BM25 `0,018957`. Kết quả trên bộ mới còn thiếu bằng chứng duyệt bộ câu hỏi và chấm chéo theo SPEC.

## E5 và BM25 trên bộ C30

- Dùng snapshot `p4-w03-c38-reviewed-r8-20261122`, gồm 286 trong 289 sách đủ điều kiện theo quyền nguồn. E5 và BM25 dùng cùng biểu diễn sách, bộ lọc, tập sách và luật hòa điểm theo `book_id` tăng dần. Pool gồm hợp top-20 theo từng ấn bản, với 1.530 cặp đã chấm nội bộ (611 dev, 919 test).
- E5 dùng điểm FAISS `float32` từ hàm xếp hạng của Search API, model `intfloat/multilingual-e5-small` tại revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`. Thứ tự chạy lại của cả E5 và BM25 khớp pool C30 ở 50/50 câu. BM25 dùng `k1=1.5`, `b=0.75`.
- nDCG@10 dùng gain `2^nhãn − 1`, discount `log2(hạng + 1)` và thứ hạng lý tưởng từ nhãn trong pool. Precision@5 đếm nhãn 1–2 và chia 5. Trung bình tính theo truy vấn. Câu có tất cả nhãn 0 trong pool nhận nDCG bằng 0. Phạm vi đánh giá là các sách đã được đưa vào pool.

| Tập | Số câu | E5 nDCG@10 | BM25 nDCG@10 | E5 Precision@5 | BM25 Precision@5 | Câu không có nhãn 1–2 trong pool |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dev | 20 | 0,726333 | 0,759407 | 0,360000 | 0,420000 | 0 |
| Test | 30 | 0,765128 | 0,783611 | 0,366667 | 0,393333 | 2 |

### Ngưỡng cảnh báo

Trên dev, quy tắc đã duyệt lấy nhãn 2 của sách E5 đứng đầu làm nhóm phù hợp (13 câu) và nhãn 0–1 làm nhóm yếu (7 câu). Thử hai biên `-1`, `1` và các trung điểm giữa hai điểm dev liền kề. Chọn balanced accuracy cao nhất. Khi bằng nhau, ưu tiên ít cảnh báo nhầm rồi đến ngưỡng thấp hơn.

Ngưỡng **`0.8604448437690735`** được khóa trước lượt test. Balanced accuracy đạt `0,785714`. Trên dev, ngưỡng cảnh báo đúng 4/7 câu yếu và 0/13 câu phù hợp. Trên test, 6 câu có `weak_match` và vẫn được tính trong cả hai metric. Hai câu không có sách nhãn 1–2 là `TEST-014` và `TEST-017`. Ngưỡng này được dùng trong phép đo C39.

<details>
<summary>21 ngưỡng đã thử trên dev</summary>

TP và FN tính theo nhóm yếu. FP là cảnh báo nhầm một câu phù hợp.

| Ngưỡng | TP | FP | TN | FN | Balanced accuracy |
| ---: | ---: | ---: | ---: | ---: | ---: |
| -1 | 0 | 0 | 13 | 7 | 0.500000 |
| 0.84902060031890869 | 1 | 0 | 13 | 6 | 0.571429 |
| 0.85273459553718567 | 2 | 0 | 13 | 5 | 0.642857 |
| 0.85743114352226257 | 3 | 0 | 13 | 4 | 0.714286 |
| **0.86044484376907349** | 4 | 0 | 13 | 3 | 0.785714 |
| 0.86359760165214539 | 4 | 1 | 12 | 3 | 0.747253 |
| 0.86946839094161987 | 4 | 2 | 11 | 3 | 0.708791 |
| 0.87362295389175415 | 4 | 3 | 10 | 3 | 0.670330 |
| 0.87551036477088928 | 4 | 4 | 9 | 3 | 0.631868 |
| 0.87768542766571045 | 4 | 5 | 8 | 3 | 0.593407 |
| 0.87935763597488403 | 4 | 6 | 7 | 3 | 0.554945 |
| 0.88077256083488464 | 5 | 6 | 7 | 2 | 0.626374 |
| 0.8826833963394165 | 5 | 7 | 6 | 2 | 0.587912 |
| 0.8842100203037262 | 6 | 7 | 6 | 1 | 0.659341 |
| 0.88513123989105225 | 6 | 8 | 5 | 1 | 0.620879 |
| 0.88582777976989746 | 6 | 9 | 4 | 1 | 0.582418 |
| 0.8871961236000061 | 7 | 9 | 4 | 0 | 0.653846 |
| 0.89029335975646973 | 7 | 10 | 3 | 0 | 0.615385 |
| 0.89920052886009216 | 7 | 11 | 2 | 0 | 0.576923 |
| 0.90678331255912781 | 7 | 12 | 1 | 0 | 0.538462 |
| 1 | 7 | 13 | 0 | 0 | 0.500000 |

</details>

### Phân tích lỗi

- `DEV-016` hỏi cách giảm lo lắng. E5 xếp *Quẳng gánh lo đi và vui sống* hạng 2 sau một cuốn tâm lý tổ chức nhãn 0. BM25 xếp sách phù hợp hạng 1. Lượt thử bổ sung mô tả cho *Quẳng gánh lo đi và vui sống* (`DEV-016`) và *Nhà giả kim* (`DEV-004`) giữ nguyên nDCG@10 trung bình của E5 trên dev.
- `TEST-001` hỏi về một đứa trẻ mất chỗ dựa và sống lang bạt. BM25 đưa *Cay đắng mùi đời* lên đầu. E5 xếp cuốn này ở hạng 7, sau sáu sách nhãn 0.
- Đối chiếu Search service với phép lọc trên toàn bộ index cho cùng top-20 ở 20/20 câu dev. Mã hóa lại 24 sách cho sai lệch phần tử lớn nhất khoảng `1,3 × 10⁻⁷` so với snapshot. Hai kiểm tra này giúp khoanh vùng lỗi vào chất lượng thứ hạng của các ví dụ trên.

<details>
<summary>Điểm từng câu trên 20 dev và 30 test của C30</summary>

| Mã câu | Sách nhãn 1–2 | E5 nDCG@10 | BM25 nDCG@10 | E5 P@5 | BM25 P@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| DEV-001 | 3 | 0.726229 | 0.806921 | 0.200000 | 0.200000 |
| DEV-002 | 2 | 0.918039 | 0.905846 | 0.200000 | 0.200000 |
| DEV-003 | 4 | 0.874064 | 0.795976 | 0.400000 | 0.400000 |
| DEV-004 | 3 | 0.819877 | 0.972610 | 0.400000 | 0.600000 |
| DEV-005 | 4 | 0.840185 | 0.983284 | 0.400000 | 0.600000 |
| DEV-006 | 7 | 1.000000 | 1.000000 | 1.000000 | 1.000000 |
| DEV-007 | 7 | 0.736230 | 0.697176 | 0.600000 | 0.600000 |
| DEV-008 | 3 | 0.726229 | 0.726229 | 0.200000 | 0.200000 |
| DEV-009 | 5 | 0.811926 | 0.656567 | 0.600000 | 0.400000 |
| DEV-010 | 5 | 0.893206 | 0.820782 | 0.600000 | 0.600000 |
| DEV-011 | 3 | 0.538891 | 0.562456 | 0.200000 | 0.400000 |
| DEV-012 | 3 | 0.726229 | 0.726229 | 0.200000 | 0.200000 |
| DEV-013 | 2 | 0.462384 | 0.275412 | 0.400000 | 0.200000 |
| DEV-014 | 2 | 0.826235 | 1.000000 | 0.200000 | 0.400000 |
| DEV-015 | 3 | 0.878962 | 1.000000 | 0.400000 | 0.600000 |
| DEV-016 | 3 | 0.538891 | 0.878962 | 0.200000 | 0.400000 |
| DEV-017 | 7 | 0.589685 | 0.770936 | 0.400000 | 0.800000 |
| DEV-018 | 1 | 0.000000 | 0.333333 | 0.000000 | 0.000000 |
| DEV-019 | 2 | 1.000000 | 1.000000 | 0.400000 | 0.400000 |
| DEV-020 | 2 | 0.619400 | 0.275412 | 0.200000 | 0.200000 |
| TEST-001 | 3 | 0.242076 | 0.906106 | 0.000000 | 0.400000 |
| TEST-002 | 3 | 0.636439 | 0.871079 | 0.200000 | 0.400000 |
| TEST-003 | 3 | 0.972610 | 0.875468 | 0.600000 | 0.200000 |
| TEST-004 | 5 | 0.939861 | 0.960127 | 0.800000 | 0.600000 |
| TEST-005 | 2 | 0.826235 | 0.932778 | 0.200000 | 0.400000 |
| TEST-006 | 5 | 0.906775 | 0.771458 | 0.600000 | 0.600000 |
| TEST-007 | 4 | 0.963463 | 0.735751 | 0.600000 | 0.200000 |
| TEST-008 | 2 | 1.000000 | 0.963940 | 0.400000 | 0.400000 |
| TEST-009 | 4 | 0.869050 | 0.859345 | 0.400000 | 0.400000 |
| TEST-010 | 1 | 1.000000 | 1.000000 | 0.200000 | 0.200000 |
| TEST-011 | 5 | 0.418033 | 0.751787 | 0.200000 | 0.400000 |
| TEST-012 | 4 | 0.874064 | 0.953856 | 0.400000 | 0.600000 |
| TEST-013 | 1 | 1.000000 | 1.000000 | 0.200000 | 0.200000 |
| TEST-014 | 0 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| TEST-015 | 6 | 0.406947 | 0.167184 | 0.200000 | 0.400000 |
| TEST-016 | 3 | 0.531072 | 0.394809 | 0.200000 | 0.400000 |
| TEST-017 | 0 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| TEST-018 | 2 | 0.826235 | 1.000000 | 0.200000 | 0.400000 |
| TEST-019 | 6 | 0.762282 | 0.775267 | 0.800000 | 0.800000 |
| TEST-020 | 1 | 1.000000 | 1.000000 | 0.200000 | 0.200000 |
| TEST-021 | 4 | 0.513531 | 0.376429 | 0.200000 | 0.200000 |
| TEST-022 | 5 | 0.984951 | 0.989185 | 0.800000 | 0.800000 |
| TEST-023 | 2 | 0.944848 | 0.826235 | 0.400000 | 0.200000 |
| TEST-024 | 3 | 0.951523 | 0.812458 | 0.600000 | 0.200000 |
| TEST-025 | 5 | 0.820159 | 0.879287 | 0.400000 | 0.600000 |
| TEST-026 | 2 | 0.932778 | 0.918039 | 0.400000 | 0.200000 |
| TEST-027 | 4 | 0.926045 | 0.926045 | 0.600000 | 0.600000 |
| TEST-028 | 6 | 0.983821 | 1.000000 | 0.800000 | 1.000000 |
| TEST-029 | 4 | 0.721032 | 0.861687 | 0.200000 | 0.600000 |
| TEST-030 | 1 | 1.000000 | 1.000000 | 0.200000 | 0.200000 |

</details>

## Thử nghiệm RRF

Cấu hình được khóa trên dev trước khi tạo pool test mới. Điểm RRF là `0.4 / (60 + hạng E5) + 0.6 / (60 + hạng BM25)`. Mỗi phương pháp đóng góp từ top-20 của mình. Nếu sách vắng mặt trong một danh sách, phần đóng góp tương ứng bằng 0. Khi hòa điểm, xếp theo `book_id` tăng dần.

Pool test mới dùng cùng snapshot và tập sách đủ điều kiện, gồm 30 câu mới (15 mô tả, 10 ngắn, 5 có bộ lọc). Bảng chấm ẩn hạng và điểm. Bản đã chấm có đủ 869 cặp, gồm 786 nhãn 0, 47 nhãn 1 và 36 nhãn 2.

| Tập | Phương pháp | nDCG@10 | Precision@5 |
| --- | --- | ---: | ---: |
| Dev C30 | RRF | 0,795699 | 0,390000 |
| Test mới | E5 | 0,922739 | 0,366667 |
| Test mới | BM25 | 0,911326 | 0,333333 |
| Test mới | RRF | 0,930283 | 0,373333 |

- Trên test mới, RRF cao hơn BM25 `0,018957` nDCG@10: 11 câu thắng, 18 câu hòa và 1 câu thấp hơn. E5 cao hơn BM25 `0,011413` trên cùng bộ câu hỏi. Cả 30 câu có ít nhất một sách nhãn 1–2 trong pool.
- `RRF-TEST-002` tăng `0,154393` nDCG@10 so với BM25 nhờ thứ tự sau sách đứng đầu. `RRF-TEST-011` giảm `0,122302` dù cả BM25 và RRF đều đưa *Đôi lứa xứng đôi* lên đầu.
- RRF là thử nghiệm ngoại tuyến. Search đang phục vụ dùng xếp hạng E5 và ngưỡng của snapshot. Lượt bàn giao C30 bỏ qua chấm chéo độc lập. Với tập test mới, đã kiểm tra độ phủ của 869 nhãn nội bộ và thứ tự khóa cấu hình trước khi tạo pool. Hồ sơ nội bộ chưa xác nhận nhóm đã duyệt bộ câu hỏi trước khi đo hoặc có người thứ hai chấm độc lập.
- Để dùng kết quả của tập mới làm bằng chứng nghiệm thu, cần xác nhận hồ sơ duyệt, chấm chéo ít nhất 20% (tối thiểu 174/869 cặp nếu giữ pool này) và xử lý bất đồng theo §15.1–15.2. Việc dùng RRF làm phương pháp nghiệm thu cần được nhóm chốt riêng. Kết quả nDCG cao hơn BM25 trên bộ mới ghi nhận hiệu quả trong phạm vi thử nghiệm này.

<details>
<summary>Điểm RRF từng câu trên dev C30</summary>

| Mã câu | Sách nhãn 1–2 | RRF nDCG@10 | RRF P@5 |
| --- | ---: | ---: | ---: |
| DEV-001 | 3 | 0.796204 | 0.200000 |
| DEV-002 | 2 | 0.913117 | 0.200000 |
| DEV-003 | 4 | 0.874064 | 0.400000 |
| DEV-004 | 3 | 0.959654 | 0.400000 |
| DEV-005 | 4 | 0.975308 | 0.600000 |
| DEV-006 | 7 | 1.000000 | 1.000000 |
| DEV-007 | 7 | 0.703133 | 0.400000 |
| DEV-008 | 3 | 0.806921 | 0.200000 |
| DEV-009 | 5 | 0.645417 | 0.400000 |
| DEV-010 | 5 | 0.921824 | 0.800000 |
| DEV-011 | 3 | 0.847267 | 0.400000 |
| DEV-012 | 3 | 0.726229 | 0.200000 |
| DEV-013 | 2 | 0.524133 | 0.200000 |
| DEV-014 | 2 | 0.909142 | 0.200000 |
| DEV-015 | 3 | 0.959654 | 0.400000 |
| DEV-016 | 3 | 0.879793 | 0.200000 |
| DEV-017 | 7 | 0.783582 | 0.800000 |
| DEV-018 | 1 | 0.000000 | 0.000000 |
| DEV-019 | 2 | 1.000000 | 0.400000 |
| DEV-020 | 2 | 0.688529 | 0.400000 |

</details>

<details>
<summary>Điểm từng câu trên 30 câu test mới</summary>

| Mã câu | Sách nhãn 1–2 | E5 nDCG@10 | BM25 nDCG@10 | RRF nDCG@10 | E5 P@5 | BM25 P@5 | RRF P@5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RRF-TEST-001 | 2 | 1.000000 | 1.000000 | 1.000000 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-002 | 5 | 0.864861 | 0.606249 | 0.760643 | 0.400000 | 0.200000 | 0.400000 |
| RRF-TEST-003 | 3 | 0.983218 | 0.959654 | 0.983218 | 0.600000 | 0.400000 | 0.600000 |
| RRF-TEST-004 | 3 | 0.700276 | 0.726229 | 0.726229 | 0.400000 | 0.200000 | 0.200000 |
| RRF-TEST-005 | 3 | 0.920139 | 0.847267 | 0.847267 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-006 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-007 | 2 | 0.932778 | 0.932778 | 0.963940 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-008 | 6 | 0.981750 | 0.896005 | 0.945850 | 0.800000 | 0.800000 | 0.800000 |
| RRF-TEST-009 | 6 | 0.926263 | 0.825849 | 0.846963 | 0.600000 | 0.800000 | 0.800000 |
| RRF-TEST-010 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-011 | 7 | 0.576268 | 0.910950 | 0.788648 | 0.400000 | 0.600000 | 0.600000 |
| RRF-TEST-012 | 7 | 0.657457 | 0.748565 | 0.872432 | 0.400000 | 0.600000 | 0.800000 |
| RRF-TEST-013 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-014 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-015 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-016 | 2 | 1.000000 | 1.000000 | 1.000000 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-017 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-018 | 2 | 1.000000 | 1.000000 | 1.000000 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-019 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-020 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-021 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-022 | 4 | 0.780779 | 0.730737 | 0.836430 | 0.800000 | 0.200000 | 0.400000 |
| RRF-TEST-023 | 2 | 1.000000 | 1.000000 | 1.000000 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-024 | 2 | 1.000000 | 0.963940 | 1.000000 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-025 | 2 | 1.000000 | 0.826235 | 0.932778 | 0.400000 | 0.200000 | 0.400000 |
| RRF-TEST-026 | 8 | 0.767417 | 0.754279 | 0.785778 | 0.400000 | 0.400000 | 0.600000 |
| RRF-TEST-027 | 1 | 1.000000 | 1.000000 | 1.000000 | 0.200000 | 0.200000 | 0.200000 |
| RRF-TEST-028 | 3 | 0.819877 | 0.878962 | 0.878962 | 0.400000 | 0.400000 | 0.400000 |
| RRF-TEST-029 | 2 | 0.944848 | 0.905846 | 0.913117 | 0.400000 | 0.200000 | 0.200000 |
| RRF-TEST-030 | 2 | 0.826235 | 0.826235 | 0.826235 | 0.200000 | 0.200000 | 0.200000 |

</details>

## Chạy lại

Lượt đo FAISS chạy trên Ubuntu WSL, Python 3.12.3, `faiss-cpu` 1.16.0, NumPy 2.5.5, PyTorch CPU 2.10.0 và Transformers 4.57.6. Cần snapshot r8, cache model đúng revision và các tệp C30 theo SHA-256 trong [manifest pool](c30_pool_r8_faiss_check/manifest.json).

Khi checkout Windows bật `core.autocrlf`, hash của `pool.csv`, `manifest.json` và `build_c30_pool.py` có thể lệch do CRLF. Tạo bản sao kiểm tra và đối chiếu byte của từng tệp với blob Git và SHA-256 đã lưu. Ba tệp trên cần byte LF từ blob Git. Một số đầu vào đã được băm dưới dạng CRLF khi tạo manifest, vì vậy giữ kiểu xuống dòng khớp hash của từng tệp.

Chạy ở thư mục gốc repo với môi trường Python trên. Công cụ dùng hai CSV nội bộ trong `outputs/c30-r8-labeling-20261127/` là `c30_r8_relevance_labels.csv` và `c39_dev_query_labels.csv`. Các bảng chấm được lưu nội bộ.

```bash
out=$(mktemp -d)
runner=pipeline/scripts/evaluate_c39_search.py
python -B "$runner" check-inputs
python -B "$runner" score-dev --model-root ./models --output "$out/dev_faiss_scores.json"
python -B "$runner" freeze-dev --dev-scores "$out/dev_faiss_scores.json" \
  --approved-top1-rule --output "$out/frozen_threshold.json"
python -B "$runner" evaluate-test --dev-scores "$out/dev_faiss_scores.json" \
  --frozen "$out/frozen_threshold.json" --model-root ./models --output-dir "$out/test"
```

Để chạy lại điểm RRF của tập mới, dùng bản cấu hình đã khóa và các đầu vào nội bộ của lượt đo. Lệnh `prepare-draft` dùng để tạo pool và bảng chấm khi bắt đầu một lượt đánh giá mới.

```bash
source_dir=outputs/c39-rrf-r8-20261128
python -B pipeline/scripts/evaluate_c39_rrf.py score-holdout \
  --lock "$source_dir/frozen_rrf.json" --questions "$source_dir/draft_test_queries.csv" \
  --rankings "$source_dir/holdout_draft/private_rankings.json" \
  --labels "$source_dir/holdout_draft/human_labels.csv" --confirmed-human-labels \
  --output "$out/rrf_metrics.json"
```

Đối chiếu bàn giao xác nhận 50/50 kết quả C30 khớp lượt tái lập FAISS, 21 ngưỡng dev khớp lần chạy gốc, và JSON điểm RRF trên 30 câu test mới khớp từng byte khi tính lại.
