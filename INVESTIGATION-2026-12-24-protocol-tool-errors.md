# Điều tra Neon-high dừng trước publish · 24/12/2026

**Kết quả thực tế là 0/3 plan.** Hai phiên đầu dừng ở bước kiểm tra response của assistant. Giả thuyết mạnh nhất là bridge trả hơn 4 call trong một lượt. Log cũ không ghi số call của batch bị loại nên chưa thể chốt nhánh cụ thể. Phiên cuối chắc chắn dừng do lần `DENIED` thứ hai. Template HTML Jinja là ứng viên khớp nhất với lần từ chối đầu. Chưa xác định được file hay điều kiện gây lần hai.

Đã sửa harness cục bộ và kiểm tra offline. Chưa đo lại Neon, chưa đạt điều kiện thay Astra. Không đọc config, key, cookie hay journal dịch vụ. Không gọi upstream, push hoặc deploy.

## 1. Bằng chứng từ phiên thật

Nguồn là `~/harness-runs/can-luong-gloss/`, đối chiếu `run{2,3,4}.log` với các JSONL cùng số. Cả ba chạy tối 23/12 theo giờ Bangkok. Phiên `ff2b45dc5671` trong `neon-plan.md.jsonl` dừng ở `CONFIG_UNAVAILABLE` sau 6 ms, 0 POST, 0 call nên tách riêng.

| Log và session | Giây | Lượt POST | Byte POST cộng dồn | Call ghi nhận / lỗi | Response cuối (byte) | Kết thúc |
|---|---:|---:|---:|---:|---:|---|
| `neon-plan2.md.jsonl` · `dc82b106576b` | 31,224 | 2 | 16.588 | 3 / 0 | 1.274 | PROTOCOL |
| `neon-plan3.md.jsonl` · `f4e37cfc633d` | 52,463 | 3 | 47.786 | 7 / 2 | 1.317 | PROTOCOL |
| `neon-plan4.md.jsonl` · `dde0f595185f` | 63,269 | 4 | 91.001 | 10 / 3 | 756 | TOOL_ERRORS |

Mọi GET và POST đều trả HTTP 200, mọi POST ghi `response_model=gemini-deeper-analysis`, retry của harness bằng 0. Yêu cầu là `reasoning_effort=high`. Nhãn thực tế phía upstream để null. Không có `prepublish`, cả ba `end.published=false`. Bộ đếm call bao gồm cả lần bị từ chối trước dispatch.

- **Run 2, dòng 3–9.** Lượt đầu list 5 mục, read 80 dòng, grep 0 hit. List và grep đều partial. POST kế tiếp có 6 message, khớp 2 ban đầu + 1 assistant + 3 kết quả. Sau HTTP ở lượt 2 là `end`, không có tool mới.
- **Run 3, dòng 3–15.** Mở đầu giống run 2. Lượt 2 đọc thêm 44 và 126 dòng, hai grep `SCAN_LIMIT`. Batch vẫn hoàn tất. POST lượt 3 có 11 message, rồi dừng tại response. Hai lỗi grep chưa đủ kích hoạt ngưỡng lỗi.
- **Run 4, dòng 3–20.** Ba call đầu thành công. Lượt 2 đọc 44 và 126 dòng, một grep `SCAN_LIMIT`. Lượt 3 có `DENIED`, rồi hai read thành công 24 và 144 dòng. Lượt 4 dừng ngay ở read đầu tiên bị `DENIED`. Chưa có cơ hội gửi kết quả lượt 4 hay nhận final tiếp theo.

`bench/scorecard.md` chỉ có mẫu trống. Spec hiện tại kết thúc bằng yêu cầu gọi thuần tool, tối đa 3. Dựng lại POST đầu bằng code trước sửa cho 5.070 byte, bỏ đoạn cuối và dòng trắng ngăn cách còn 4.911 byte, khớp run 4 và run 2–3 tương ứng. Đây là dấu hiệu khác đầu vào. Không có fingerprint tại thời điểm chạy để xác nhận cùng spec hoặc snapshot. Không dùng ba phiên làm phép so sánh chất lượng cặp với Astra.

## 2. PROTOCOL ở run 2 và 3

**Điểm dừng đã xác định.** `request_json` đã decode thành công. JSON hỏng, HTTP lỗi hay quá giới hạn byte có mã riêng. `run_session` gọi `parse_choice` ngay sau POST, trước dispatch và trước `valid_final`. Đây là nơi phát `PROTOCOL` (exit 3). Chưa chạm thời gian, ngữ cảnh, trần 16 lượt hay 32 call. Hai response cuối không có bằng chứng đã chứa plan.

**Vì sao nghi quá 4 call.** PLAN §3 và parser giới hạn 1–4 call, nhưng SYSTEM cũ không nói giới hạn và schema chỉ mô tả từng hàm. Trong checkout `~/gemini-web2api/gemini_web2api/` đã kiểm tra offline, `tool_bridge.py:162–178,577–623,636–665` cho phép nhiều call, giữ các call hợp lệ, sinh ID `call_` + 8 hex, compact arguments và trả text rỗng khi có call. `server.py:1001,1029–1034,1088–1096` đóng gói một choice index 0, role assistant, content null khi gọi tool. Bridge này không giới hạn bằng 4. Vì vậy text đi kèm ít thuyết phục hơn giả thuyết batch quá lớn. Không có định danh revision của dịch vụ đang chạy trong JSONL.

**Đối chứng byte offline.** Dùng `tool_bridge.parse_reply` với dữ liệu giả, dựng envelope non-stream như server, ID đúng độ dài, timestamp 10 chữ số, prompt_tokens và total_tokens 4 chữ số, completion_tokens 0, `json.dumps(ensure_ascii=False)` như `server.py:279`. Với tên, kiểu tham số và độ dài theo log, khớp các batch đã qua parser ở 834, 956, 807, 799 và 815 byte. Đối với hai cỡ bị loại, dùng toàn read, path ASCII dài như bảng, start 1 và limit 200.

| Byte | 4 call được parser nhận | 5 call bị loại | 6 call bị loại |
|---:|---|---|---|
| 1.274 | 3 × 105 + 1 × 104 | 1 × 58 + 4 × 57 | 3 × 26 + 3 × 25 |
| 1.317 | 2 × 116 + 2 × 115 | 4 × 66 + 1 × 65 | 4 × 33 + 2 × 32 |

Các số trong ô là số path × độ dài path. Cùng số byte có thể qua hoặc trượt. Thiếu response gốc nên không loại trừ ID trùng, sai hình dạng message hoặc finish, và khác biệt phiên bản bridge. Không lưu raw response để giải quyết khoảng trống này.

## 3. TOOL_ERRORS ở run 4

**Nguyên nhân trực tiếp.** `run_session` tính cộng dồn trên toàn phiên. Call 6 tăng lỗi lên 1, call 7 tăng lên 2 với 1 denial. Call 8–9 thành công không xóa denial. Call 10 tăng lên 3 lỗi và 2 denial, thỏa `errors >= 5 or denials >= 2` ở vế sau (exit 4). Hủy giữa batch là hành vi theo thiết kế.

- **Call 7, dòng 14.** Read có `args={}`, 72 byte arguments, 0 ms. `validate_object` chạy trước khi gán alias. `engines/canluong/renderer.py:28–36` trong `~/web/Astro` tham chiếu `engines/canluong/template.folio.html.j2`. Path này 39 byte, thêm JSON compact với start 1 và limit 200 đúng 72 byte. Bản cũ loại đuôi .j2 trong `check_path(file=True)`. Trên fixture chỉ có template, read trả DENIED trước mở file, list và grep đều rỗng với partial=true. Khớp dấu hiệu log và giải thích vì sao tìm kiếm có thể thiếu bằng chứng. Tên path thật đã được ẩn, checkout hiện tại có file thay đổi sau phiên chạy.
- **Call 10, dòng 19.** Read có alias p8, path 33 byte, arguments 66 byte, 10 ms. Đã qua validate. Các nhánh sau đó gồm kiểm tra loại file, link, kích thước, tính ổn định khi đọc, UTF-8/NUL, bộ lọc nội dung và lỗi I/O ánh xạ thành DENIED. Không đủ dữ liệu để quy cho một nhánh hoặc kết luận file chứa secret.
- **SCAN_LIMIT.** Gặp ở hai grep run 3 và một grep run 4. Cùng alias p5 dài 1 byte trong từng phiên, phù hợp với path mặc định `.` bị lược khỏi arguments 57 byte. `grep_text` duyệt đệ quy, limit chỉ giới hạn hit trả về. `Scan` và `entries_under` dừng khi vượt 10.000 mục, 1.000 file, 16 MiB hoặc sâu 20 cấp. Log không phân biệt trần nào. Cần thu hẹp path. Không được suy từ 0 hit khi partial hoặc lỗi rằng chuỗi không tồn tại.

## 4. Thay đổi

Bản sửa có SHA-256 `75943b10906923c2fb1bd0233446685e0419bd6ae308bedadcc0ce5242c051a9`. Bản trước sửa có SHA-256 `a755a5dba609043682f878f91a87174fe5467594fa08f2e48b2800d0352f1613`, trùng bản 99 test ở `../geminiweb2api-harness-work/ASTRA-FIX-REPORT.md:78–84`. Các dòng dưới tính theo bản sửa.

- `harness.py:765–773` dùng chung MAX_BATCH=4 cho prompt và parser. Nêu rõ gọi tool riêng, chờ kết quả khi cần thêm, ưu tiên list, grep hẹp, xử lý partial, SCAN_LIMIT và DENIED. POST đầu tăng 354 byte trên spec hiện tại.
- `harness.py:775–814,954–957` giữ nguyên kiểm tra nguyên batch. Khi từ chối, thêm event `protocol_error` có `detail` cố định và `call_count` nếu biết, ví dụ CALL_COUNT, DUPLICATE_ID, MIXED_CONTENT. Giữ mã dừng PROTOCOL. Không cắt batch, tạo ID thay thế hay retry response sai.
- `harness.py:227–239` bổ sung riêng hậu tố `.html.j2` cho đường đọc chung. Template chỉ được đọc dạng text, không render. Đuôi .j2 chung vẫn bị chặn. Danh sách tên bị cấm, kiểm tra fd, lọc toàn file và quét trước POST vẫn áp dụng.
- `harness.py:993–1030` thêm `denied_at` (validation hoặc dispatch) và `denials` cộng dồn cho log tool. Giữ lỗi chung DENIED gửi model, không ghi path gốc, query, nội dung, ID call hay exception. Giữ ngưỡng lỗi, giới hạn quét, điều kiện publish và payload effort.

## 5. Tái hiện và test

Python 3.11.11, UID thường. Test mới chạy trực tiếp bằng lệnh sau.

```sh
python3 -I -B -m unittest discover -s tests -p 'test_neon_sessions.py' -v
```

**4/4 qua.** `tests/test_neon_sessions.py` dùng root fd tạm, client giả và tool thật. Sau 3 hoặc 7 call, gửi batch 5 hoặc 6 call và kiểm tra cả batch bị chặn. Kiểm tra thêm ID trùng, mixed content, arguments quá dài và log không echo. Tạo cây sâu 21 cấp cho SCAN_LIMIT, từ chối ở hai giai đoạn khác nhau để dừng giữa batch tại call 10. Kiểm tra list/grep/read template, chặn giá trị mồi ngoài đoạn đọc, ghép ID và gọi publish giả khi final hợp lệ.

**Đối chứng trước/sau riêng.** Cùng chuỗi 3 + 3 + 3 + 1 call. Call 7 đọc template HTML, call 10 đọc file giả có NUL với path dài 33 byte. Bản cũ trả TOOL_ERRORS sau 4 POST, 10 call, 3 lỗi, 0 publish. Bản sửa có 1 hit thay vì 0, còn 2 lỗi, nhận final giả ở POST thứ 5 và gọi publish đúng 1 lần. NUL chỉ là cách tạo lỗi sau validation trong fixture.

**Suite đầy đủ chưa đạt gate §8.1 trong sandbox.** Chạy `python3 -I -B -m unittest discover -s tests` trực tiếp gặp ROOT_UNSAFE vì /tmp là mount riêng, CONFIG_UNAVAILABLE vì /tmp hiện UID 65534 và EPERM khi tạo socket AF_INET. Trước sửa có 99 test, sau sửa 103 test. Nhiều subtest cùng thất bại khi khởi tạo. Không sửa bảo vệ runtime để chạy suite.

| Chạy với fixture môi trường tạm | Qua | Bỏ qua | Thời gian |
|---|---:|---:|---:|
| Trước sửa | 98/99 | 1 | 14,681 s |
| Sau sửa 1 | 102/103 | 1 | 14,589 s |
| Sau sửa 2 | 102/103 | 1 | 13,928 s |
| Sau sửa 3 | 102/103 | 1 | 13,953 s |

Runner tạm ngoài repo dùng umask 022, HOME và XDG_CONFIG_HOME tạm, tắt Git config hệ thống và người dùng. Riêng trong tiến trình unittest, lọc dòng có mountpoint đúng /tmp khỏi mountinfo và mô phỏng UID 0 khi fstat chính thư mục /tmp. Bỏ qua duy nhất `test_round2.Round2.test_http_slow_drip_deadline` do socket bị chặn. Các test giả lập mount bất hợp lệ vẫn chạy.

## 6. Rủi ro và cách xác nhận tiếp

1. Prompt không bảo đảm model tuân thủ. Ở phiên được phép tiếp theo, đối chiếu `protocol_error.detail` và `call_count` ngay trước end. Chỉ xác nhận quá batch nếu thấy CALL_COUNT và số lớn hơn 4. Lỗi khác cần điều tra theo mã tương ứng.
2. Hậu tố HTML Jinja mở rộng phạm vi cho cả Git trên checkout được phép. Lọc nội dung có thể bỏ sót dữ liệu không nhãn hoặc mã hóa. Không mở rộng cho mọi Jinja. DENIED ở dispatch vẫn cố ý không nêu chi tiết nội dung bị chặn.
3. Cần chạy lại suite nguyên trạng ba lần ở môi trường hỗ trợ trước khi tính đạt §8.1. Khi có phép đo thật, cố định snapshot và spec, lưu fingerprint, đối chiếu các phiên trên scorecard, gồm cả abort. Việc xuất được plan giả chưa chứng minh độ phủ, độ chính xác hay chất lượng kế hoạch của Neon.
