# Báo cáo triển khai PLAN-flex-harness-2026-12-25 (phase 0–5)

Đã làm đủ phase 0–5. Suite cuối: **189/189 xanh**. Không commit, không push, không `git add`, không tạo nhánh: mọi thay đổi nằm ở working tree trên `main` bd554ff, chồng lên fix10+fix11 còn nguyên. `harness.py.bak-pre-implement-mode` không bị đụng.

Chưa gọi service thật ở bất kỳ bước nào. Mọi kết quả dưới đây là test offline.

## 1. Từng phase

| Phase | Nội dung đã xong | Số test sau phase |
|---|---|---:|
| 0 | Xác minh nền xanh. Bỏ phần commit và tạo nhánh theo yêu cầu | 139 |
| 1 | `DENIED` đếm theo file (trần 6); chỉ `BAD_ARGS`/`UNKNOWN_TOOL` tính lỗi cứng (5 liên tiếp, 8 tổng); bỏ `bad_batches`; log `denied_rule`/`denied_line`; stderr in `rule` và `line` khi bị chặn | 143 |
| 2 | `KEY_REFERENCE` cho ba dạng Rust; ghép token tách dòng (`SPLIT`); phát hiện session key bị tách | 147 |
| 3 | Chuẩn hóa batch, ID, args, mixed content; sửa protocol tối đa 2 lần; `InvalidFinal` có mã lý do; sửa final tối đa 2 lần kèm bài cũ; 5 lượt dự phòng; `shape()` và `--debug-raw` | 160 |
| 4 | Bảng `MODES`, mode `review` và `content`, spec contract, trần mới, `SESSION_BYTES` 2 MiB, README | 173 |
| 5 | Fallback không tool, HTTP 502, `context` và `tools`, README | 188 |
| Sau tự soát | Sửa một lỗi hiệu năng do tôi gây ra, thêm một test (mục 4) | **189** |

Lệnh gate mục 3 của plan chạy sau mỗi phase, đều exit 0. Lượt cuối chạy thêm `python3 -I -m unittest discover -s tests`: `Ran 189 tests ... OK`. `git diff --check` sạch.

## 2. Diff stat

`git diff --stat` so với bd554ff (**gồm cả fix10+fix11**):

```
 README.md                   |  77 +++++-
 harness.py                  | 630 ++++++++++++++++++++++++++++++++------------
 tests/offline.py            |   7 +-
 tests/test_acceptance.py    |   2 +-
 tests/test_implement.py     |  14 +-
 tests/test_neon_sessions.py |  89 ++++++-
 tests/test_protocol_gate.py | 100 +++++--
 tests/test_round2.py        |   3 +-
 tests/test_rust_excerpts.py |  98 ++++++-
 tests/test_session.py       |   3 +-
 tests/test_t41.py           |  37 ++-
 11 files changed, 838 insertions(+), 222 deletions(-)
```

File mới chưa track, không nằm trong stat: `tests/test_modes.py` (111 dòng), `tests/test_fallback.py` (117 dòng), báo cáo này.

Riêng `harness.py` so với nền trước phase 1: +450 / −161 (plan ước lượng +407 / −98).

Khi review nên dùng `git diff -w`: thân vòng lặp trong `run_session` bị thụt thêm một cấp do bọc `try`.

## 3. Lệch so với plan

### Snippet hoặc test của plan sai so với code

1. **Phase 4, test content.** Plan yêu cầu system prompt không chứa `kế hoạch`, nhưng `CONTENT_TASK` của chính plan có câu "không kế hoạch". Test kiểm tra không có `Viết kế hoạch` và có `VIẾT NỘI DUNG`.
2. **Phase 4, `read_contract`.** `c.get('mode') or cli_mode` cho `mode: 0` hoặc `""` lọt qua. Đổi thành `c.get('mode', ...)` để sai kiểu thì `SPEC_INVALID`, đúng quy tắc 2.2.
3. **Phase 3/4, câu yêu cầu sửa final.** `FIX_PROMPT` đòi mục "triển khai, kiểm thử, nghiệm thu", sẽ phá bài content và review. Giờ chỉ plan không có `sections` mới dùng; mode khác nhận câu chung.
4. **Phase 5, tool call sau fallback.** Snippet trả `LIMIT`, còn bảng test đòi "lỗi gốc". Theo bảng test: ném lại lỗi đã kích hoạt fallback.
5. **Phase 5, `context` với `tools:"auto"`.** Theo plan thì file chỉ vào `gathered`, model không thấy mà harness vẫn coi là đã có bằng chứng. Nội dung giờ nằm ngay trong prompt đầu.
6. **Phase 3, đưa bài cũ vào lịch sử.** `check_text(text)` là chưa đủ vì `request()` quét cả body đã serialize. Ví dụ `Xem nhãn token:` qua được khi để trần nhưng bị chặn khi bọc JSON, biến `INVALID_FINAL` sửa được thành `SENSITIVE_DATA`. Giờ quét cả hai dạng.

### Bổ sung ngoài snippet

7. Phiên không có tool (`verified-excerpts`, `tools:"none"`, sau fallback) dùng câu sửa protocol riêng, không đòi `tool_calls`.
8. `tools:"none"` mà mode cần bằng chứng nhưng không có `context` thì `SPEC_INVALID` trước HTTP, vì mọi final chắc chắn trượt. **Đây là hành vi plan không nêu**, bỏ được nếu không muốn.
9. Heading con được tính là nội dung của heading cha khi kiểm tra `sections` (ví dụ `## Phát hiện` rồi `### F1`). Cắt ngây thơ sẽ loại đúng dạng review phổ biến.
10. Plan mode có `sections` tùy chỉnh vẫn giữ regex echo tool chặt. Plan không nói rõ ca này.
11. Trần byte của spec tính cả khối contract.
12. `--debug-raw` lưu response bị loại đầu tiên, kể cả final bị loại, và ghi event `raw` riêng.

### Test cũ đã đổi

Không test nào bị xóa hay bỏ điều kiện dừng.

- Các đổi theo bảng 1.7, 3.9, 4.7 và bước 5.7 của plan.
- Test kỳ vọng dừng vì `PROTOCOL`, `TOOL_ERRORS`, `STALLED`, `LIMIT` giờ có thêm một lượt fallback. Lượt đó trả tool call, nên vẫn khẳng định **đúng mã lỗi gốc** và không dispatch thêm.
- `test_turn_and_call_limits`, ca hai path `../`: đổi từ `TOOL_ERRORS` sang chạy tiếp tới `DONE`.
- `test_real_aggregate_ceiling`: dựng lại ở mode review (spec 64 KB, 18 POST) để chạm trần 2 MiB.
- `test_two_denials_abort_mid_batch_at_ten` đổi tên thành `test_two_denied_files_continue_mid_batch` cho khớp hành vi mới.
- `tests/offline.py`: thêm tham số `flags`, chỉ so danh sách tool khi body có `tools`, dùng `h.SESSION_BYTES`.

## 4. Lỗi tự phát hiện khi soát

Bản phase 1 đầu tiên đếm số dòng cho **mọi** match `LABEL`, kể cả match hợp lệ, nên file lớn nhiều nhãn sẽ quét bậc hai. Đã chuyển sang chỉ đếm khi thật sự chặn (`label_denial`). So thời gian `check_text` cũ và mới trên 9 đầu vào xấu cỡ 0,5 MB: tất cả dưới 0,14 s, cùng bậc với bản cũ.

## 5. Rủi ro còn lại

**Cần chú ý khi dùng**

- Kết quả sau fallback có thể thiếu bằng chứng mà exit code vẫn 0 (Q2). Người điều phối phải đọc `end.fallback`.
- Khối contract bị gỡ trước khi gửi, nên model không biết `sections` nếu thân spec không nhắc. Khi đó tốn một lượt sửa. Cách xử lý gọn là tự ghép danh sách heading vào prompt; tôi chưa làm vì ngoài plan.
- Phiên implement giờ tối đa 1500 s. Script ngoài đang đặt timeout 900 s phải nâng.
- Khi model hỏng liên tục, tốn thêm tối đa 2 POST sửa protocol, 2 POST sửa final, 1 POST fallback.
- Lượt sửa protocol trước lượt 16 ăn vào số lượt tool (đúng thiết kế bước 3.7).

**Secret-gate**

- Secret có dạng `a.b.key` sẽ lọt.
- Vẫn lọt: nhãn bị tách, prefix bị tách, token toàn chữ tách dòng, base64, secret không nhãn.
- Tỷ lệ chặn nhầm chung không giảm (Q1).
- File có dòng cuối kết thúc bằng nhãn trống (`token:`) qua được quét file nhưng bị chặn khi bọc JSON, cho `SENSITIVE_DATA` chứ không `DENIED`/`SPEC_INVALID`. Với tool `read` đây là hành vi có từ trước; `context` đi cùng đường.

**Chưa kiểm chứng**

- Chưa chạy lại spec Helium và Neon SDR-15 v2 trên service thật (cần owner cho phép).
- Chưa đọc `audit.rs` thật, ba dạng `key` lấy từ plan.
- Giả thuyết HTTP 502 của bridge là nguyên nhân "tool-loop lỗi 3 lượt" vẫn chưa có log khẳng định (giả định 1 của plan).
- `review` và `content` không có contract chỉ kiểm tra không rỗng, đúng cỡ, không phải JSON gọi tool, nên có thể nhận bài yếu.
