# Sửa M1 và M2 theo OPUS-REVIEW-2026-12-25.md

Trên working tree chưa commit (`main` bd554ff, phase 0–5 + fix10/fix11). Không commit, không push, không `git add`, không gọi service thật. `harness.py.bak-pre-implement-mode` không bị đụng. Không sửa Low.

## Sửa theo file

**`harness.py`**
- `pack_evidence(items, room, pinned=0)`: lấy `pinned` mục đầu (file `context` của spec) trước, rồi mới tới mục mới nhất. Thứ tự trong prompt giữ nguyên như cũ.
- `fall_back`: đóng gói trước khi đổi trạng thái. Nếu `need_evidence` mà `kept` rỗng thì không fallback: trả lỗi gốc, `end.fallback` là `null`, không có event `fallback`, không tốn POST.
- `PACK_NOTE`: thêm `Số mục bằng chứng bị bỏ: N. Số file DENIED: M.` Không thêm tên file.

**`README.md`**: đoạn "Fallback without tools" ghi thứ tự ưu tiên `context`, hai số đếm, và điều kiện phải còn ít nhất một mục.

**`tests/test_fallback.py`** (file chưa track), thêm 5 test:

| Test | Khóa |
|---|---|
| `test_context_survives_a_nearly_full_body` | M1: `context` 62.000 ký tự vẫn còn, `packed=4`, `dropped=1` (read cũ nhất bị bỏ) |
| `test_no_fallback_when_required_evidence_does_not_fit` | M1: `packed=0` ra `HTTP_ERROR`, 2 POST, không `DONE` |
| `test_pack_note_counts_dropped_and_denied` | M1: đúng `1` bị bỏ và `2` file DENIED (`.env` bị từ chối hai lần chỉ đếm một), không lộ tên |
| `test_banned_errors_never_fall_back` | M2: 401, 403, JSON hỏng sau khi đã có bằng chứng |
| `test_request_scan_blocks_context_ending_in_a_label` | M2: file `context` kết thúc bằng `token:` ra `SENSITIVE_DATA`, 0 POST |

**`tests/test_rust_excerpts.py`**: thêm near-miss `key: a.key, # hunter2` vào `test_key_reference_near_misses_stay_blocked`.

## Kiểm

- Trước khi sửa: 189/189. Thêm test, chưa sửa code: 3 test M1 đỏ đúng lý do, test M2 xanh (code vốn đúng).
- Sau sửa: `python3 -I -m unittest discover -s tests` **194/194 OK**. `git diff --check` sạch.

## Mutation M2 (chạy trên bản sao, cả suite)

| Biến thể | Kết quả | Test bắt |
|---|---|---|
| Đối chứng, không đổi | OK | |
| Thêm `AUTH_FAILED` vào `FALLBACK` | Bị bắt (2 failure) | `test_banned_errors_never_fall_back` |
| Thêm `BAD_JSON` vào `FALLBACK` | Bị bắt (1 failure) | `test_banned_errors_never_fall_back` |
| Bỏ cả hai lần quét trong `request()` | Bị bắt (1 failure) | `test_request_scan_blocks_context_ending_in_a_label` |
| Bỏ điều kiện cuối dòng của `KEY_REFERENCE` | Bị bắt (1 failure) | `test_key_reference_near_misses_stay_blocked` |

## Giới hạn còn lại

Điều kiện mới xét "`kept` rỗng", đúng như hướng sửa trong review. Nếu mọi mục bằng chứng thật bị bỏ nhưng còn lại mục không tính là bằng chứng (kết quả `grep`, `git_diff` không có hunk) thì fallback vẫn chạy. Model lúc đó thấy `dropped` trong prompt. Chưa sửa vì ngoài phạm vi.
