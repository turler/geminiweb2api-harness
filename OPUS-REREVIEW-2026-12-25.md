# Re-review: sửa M1 và M2

## VERDICT: PASS

0 Blocker, 0 High, 0 Medium mới. M1 và M2 đã đóng. Có 2 Low mới (L10, L11); 9 Low cũ không nằm trong đợt sửa này.

Phạm vi: working tree trên `main` bd554ff. Không sửa code hay test, không commit, push hay `git add`, không gọi service thật. Mọi thử nghiệm chạy trên bản sao trong `/tmp`, với HTTP giả.

## 1. Số liệu tự kiểm

| Phép kiểm | Kết quả |
|---|---|
| Suite trên working tree | **194/194 OK**, 15,8 s |
| `git diff --check` | Sạch |
| 5 test mới của `test_fallback.py` trên `harness.py` trước khi sửa | 3 test M1 đỏ, 2 test M2 xanh, đúng như Sonnet báo |
| 4 mutation M2, chạy cả suite | 4/4 bị bắt |
| 5 mutation M1, chạy cả suite | 5/5 bị bắt |
| 3 mutation thêm vào `FALLBACK` | 3/3 bị bắt |

Mốc "trước khi sửa" là `/tmp/rev/base`, bản sao 15:57 còn lại từ phiên review trước. So với nó, `harness.py` chỉ đổi `PACK_NOTE`, `pack_evidence` và `fall_back`. Test chỉ thêm 5 test cùng một dòng near-miss; không test nào bị xóa hay nới. Phần README không có mốc nên tôi đối chiếu trực tiếp với code: đoạn fallback mô tả đúng.

Phần còn lại của diff so với bd554ff không đổi từ review trước. Tôi đọc lại luồng phiên, contract, fallback và các test cũ bị sửa, không thấy vấn đề mới ngoài mục 4 và 5. Tôi không chạy lại phép so secret-gate trên 7.652 file, vì regex và hàm quét không đổi.

## 2. M1: đã đóng

| Biểu hiện | Trước khi sửa | Hiện tại |
|---|---|---|
| 1. `context` 62.000 ký tự bị bỏ khi body gần đầy (127.845 byte) | `DONE`, mất `context` | `DONE`, còn nguyên `context`, bỏ read cũ nhất, `packed=4, dropped=1` |
| 2. Không còn bằng chứng nào | `DONE`, `packed=0, dropped=1`, 3 POST | `HTTP_ERROR`, `fallback=null`, 2 POST, không publish |
| 3. Model không biết thiếu gì | Prompt không có số liệu | "Số mục bằng chứng bị bỏ: 0. Số file DENIED: 2." |

Kiểm thêm:

- **`context` lớn nhất vẫn lọt.** Tôi dò kích thước tối đa được nhận ở cả bốn mode (118.986 đến 119.544 byte) rồi ép fallback. File còn nguyên ở cả bốn. Prompt fallback không mang schema tool nên luôn rộng hơn prompt đầu.
- **Từ chối fallback không để lại trạng thái dở.** Việc đóng gói chạy trước khi đổi `packed`, `stats` và `messages`.
- Mode không cần bằng chứng (`content`) vẫn fallback được khi không có mục nào, đúng plan.

Mutation M1 bị bắt: bỏ ghim `context`, bỏ điều kiện `kept` rỗng, đổi chỗ hai số đếm, bỏ hai số đếm, đếm lỗi tool thay cho số file DENIED.

## 3. M2: đã đóng

| Biến thể | Kết quả | Test bắt |
|---|---|---|
| Thêm `AUTH_FAILED` vào `FALLBACK` | 2 failure | `test_banned_errors_never_fall_back` |
| Thêm `BAD_JSON` vào `FALLBACK` | 1 failure | `test_banned_errors_never_fall_back` |
| Bỏ cả hai lần quét trong `request()` | 1 failure | `test_request_scan_blocks_context_ending_in_a_label` |
| Bỏ điều kiện cuối dòng của `KEY_REFERENCE` | 1 failure | `test_key_reference_near_misses_stay_blocked` |

Bản đối chứng không đổi qua 194/194. Thêm `TIMEOUT`, `INVALID_FINAL` hoặc `HTTP_429`/`HTTP_503` vào `FALLBACK` cũng bị suite bắt.

## 4. Giới hạn Sonnet tự nêu: Low (L10)

**L10. Fallback vẫn publish khi mọi read đã bị bỏ, chỉ còn `grep` hoặc `git_diff` không có hunk.** `harness.py:1363-1364`.

Đã tái hiện. Đây là hành vi có từ trước, không phải do lần sửa này gây ra.

| Ca | Kết quả |
|---|---|
| Spec ngắn `task`, 1 read 15 KB, rồi 10 grep gần 10 KB, HTTP 502 | `DONE`, `packed=10, dropped=1`, không còn read |
| Như trên, 12 grep, không có lỗi HTTP, model cứ gọi tool | `DONE`, `fallback=LIMIT`, không còn read |
| Hai ca trên ở mode `implement` | Như trên, và diff được publish |
| Read chỉ 3 KB, 12 grep | `DONE`, `packed=12, dropped=1`, không còn read |
| Spec 54.001 byte toàn dấu nháy, 1 read, 1 grep nhỏ | `DONE`, `packed=1, dropped=1` |
| Spec 53.901 byte toàn dấu nháy, 1 read, `git_diff` 2 dòng header | `DONE`, `packed=1, dropped=1` |

Ca này **dễ gặp hơn báo cáo Sonnet gợi ý**: spec ngắn cũng bị, chỉ cần một read sớm rồi grep nhiều. Nó cũng làm lệch cam kết "File read required before final" trong bảng mode của README.

Vì sao là Low, không phải Medium:

- Body phải gần đầy. Mọi ca bỏ read đo được đều có body từ 126.500 byte trở lên, trên trần 131.072. Với spec thường 64.735 byte cùng 2 đến 4 read, read vẫn còn.
- Model được báo số mục bị bỏ. Đây là điểm khác với M1 ban đầu.
- `grep` vẫn là nội dung thật từ repo, có path và số dòng. Ca `packed=0` đã bị chặn.
- File `context` do người dùng chỉ định không bao giờ rơi vào ca này.
- `end.fallback` và `dropped` có trong log, và owner đã chốt người điều phối phải đọc `end.fallback`.
- Không lộ secret, không vượt trần POST.

Hướng sửa: đánh dấu mục nào là bằng chứng thật (read có dữ liệu, `git_diff` có `@@`), đóng gói mục thật mới nhất ngay sau `context`, và không fallback nếu không giữ được mục thật nào. Nên thêm một test với 1 read và 10 grep. Đây là Low nên làm trước nhất, vì nó chạm mode `implement`.

## 5. Low khác

**L11. Hai số đếm chưa phủ hết phần thiếu.** `harness.py:1365`, `harness.py:1535`. Read bị thay bằng lỗi `CONTEXT_LIMIT` không vào `gathered`, nên không được đếm. Tái hiện: spec 50.001 byte toàn dấu nháy, read thứ hai trả `CONTEXT_LIMIT`, rồi 502: prompt ghi "bị bỏ: 0" dù model đã xin đọc file đó. Ngoài ra, theo code, một tool không có path bị DENIED sẽ được đếm như một file. Sửa: đếm thêm các kết quả `CONTEXT_LIMIT`.

**Low cũ L1–L9:** Sonnet không sửa, đúng phạm vi được giao. Tôi chạy lại L3 (BOM làm mất contract), L4 (thân spec rỗng) và L8 (`sections` có dấu cách), cả ba vẫn còn. Sáu mục kia không chạy lại; code liên quan không đổi.

## 6. Trước commit

Không có finding nào bắt buộc phải sửa.

1. Add từng file theo tên. Không đưa `harness.py.bak-pre-implement-mode` vào.
2. Người điều phối đọc `end.fallback`. Khi nó khác `null`, xem thêm `dropped` ở event `fallback`; nếu lớn hơn 0 thì nên chạy lại với `context` ghim file quan trọng.
3. Kết quả ở đây hoàn toàn offline. Vẫn cần chạy thật spec Helium và Neon SDR-15 v2 khi owner cho phép.
