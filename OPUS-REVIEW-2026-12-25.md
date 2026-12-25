# Review độc lập: PLAN-flex-harness phase 0–5

## VERDICT: GO

Không có Blocker, không có High. Có 2 Medium và 9 Low. Nên xử lý hai Medium trước commit (mục 6), nhưng chúng không làm lộ secret và không phá phiên thường.

Phạm vi: working tree trên `main` bd554ff, gồm fix10+fix11, `tests/test_modes.py`, `tests/test_fallback.py`. Tôi không sửa code hay test, không commit, không push. Checksum `harness.py` và `tests/*.py` trước và sau review giống nhau. Không gọi service thật.

## 1. Số liệu đã tự kiểm

| Phép kiểm | Kết quả |
|---|---|
| Suite chạy một lượt | **189/189 OK**, 13,7 s |
| Gate song song theo file (22 file) | Tất cả `ok` |
| `py_compile`, `git diff --check` | Sạch |
| Mutation: 52 biến thể hợp lệ của `harness.py`, chạy trên bản sao | 35 bị bắt, 17 sống (M2 và mục 4) |
| So gate cũ (bd554ff) với gate mới trên 7.652 file nguồn thật | 0 file mới bị chặn, 4 file mới được thả |
| Thời gian `check_text`, 9 đầu vào xấu | Tối đa 0,13 s |
| Hàm plan cấm sửa | `check_path`, `safe_name`, `open_under_root`, `root_fd` không đổi. `output_dir` chỉ thêm tên `.raw.json`, đúng bước 3.8 |
| Test cũ bị mất | Không. Một test đổi tên: `test_two_denials_abort_mid_batch_at_ten` |

Bốn file được thả đều là chữ ký Rust hợp lệ (`key: &'s str`, `key: String` trong `fn`). Không có giá trị secret nào.

Không kiểm được: số test sau từng phase và con số +450/−161 trong báo cáo Sonnet, vì không có snapshot trung gian.

## 2. Findings

### Blocker

Không có.

### High

Không có.

### Medium

**M1. Fallback có thể bỏ file `context` do spec chỉ định, và không cho model biết đã thiếu gì.**
`harness.py:1231-1239` (`pack_evidence`), `harness.py:1357-1366` (`fall_back`), `harness.py:1229` (`PACK_NOTE`).

Ba biểu hiện cùng một gốc:

1. `context` nằm đầu `gathered`, còn đóng gói thì ưu tiên mục mới nhất. Khi hết chỗ, file người dùng yêu cầu bị bỏ nguyên cả file trước tiên. README.md nói `context` "Nothing is truncated", nhưng điều đó chỉ đúng ở request đầu.
2. Điều kiện fallback xét `evidence`, không xét số mục còn giữ. Mode review có thể ra `DONE` với `packed: 0`, tức không còn bằng chứng nào trong prompt.
3. `PACK_NOTE` bắt model "nêu rõ phần chưa đọc được", nhưng prompt không có số mục bị bỏ hay số file DENIED. Model không thể làm đúng yêu cầu này.

Tái hiện (lớp con của `Offline`, đã chạy):

```python
# 1. context bị bỏ: event fallback có packed=4, dropped=1; exit 0
(self.tree/'ctx.txt').write_text('CTXMARK ' + 'c'*62000)
for i in range(4): (self.tree/f'r{i}.txt').write_text('1'*15300)
self.spec.write_text(spec({'mode': 'review', 'context': ['ctx.txt']}))
self.observe([*[batch(tool(str(i), path=f'r{i}.txt')) for i in range(4)],
              (502, b'x', None), REVIEW], 'DONE', 6)
assert 'CTXMARK' in self.raw[4].decode() and 'CTXMARK' not in self.raw[-1].decode()

# 2. không còn bằng chứng: packed=0, dropped=1; exit 0
self.spec.write_text('"'*54000 + 'x')
(self.tree/'z.txt').write_text('1'*15000)
self.observe([batch(tool('1', path='z.txt')), (502, b'x', None), REVIEW], 'DONE', 3, mode='review')
```

Ca 1 chỉ xảy ra khi body gần đầy (đo được 127.845 byte). Ca 2 cần spec phình to khi mã hóa JSON. Biểu hiện 3 xảy ra ở mọi fallback có file DENIED hoặc mục bị bỏ.

Không xếp High vì `end.fallback` vẫn được ghi, và owner đã chốt người điều phối phải đọc nó. Tuy vậy `end.fallback` không nói bằng chứng đã mất, phải xem `dropped` ở event `fallback`.

Hướng sửa: giữ `context` trước rồi mới tới mục mới nhất; không fallback khi `need_evidence` mà `kept` rỗng; thêm hai số đếm (bị bỏ, DENIED) vào `PACK_NOTE`, không thêm tên file.

**M2. Test không khóa một số ranh giới an toàn. Code hiện đúng, nhưng sửa hỏng về sau vẫn xanh.**

| Biến thể sống sót qua cả 189 test | Vị trí | Ý nghĩa |
|---|---|---|
| Thêm `AUTH_FAILED` vào `FALLBACK` | `harness.py:1227` | Đây là điều plan cấm tuyệt đối. Test 401/403 chỉ chạy khi chưa có bằng chứng, nên fallback bị chặn vì lý do khác |
| Thêm `BAD_JSON` vào `FALLBACK` | `harness.py:1227` | Cùng lý do |
| Bỏ cả hai lần quét trong `request()` | `harness.py:1318-1319` | Chốt chặn cuối trước khi gửi. Lỗ hổng test có từ trước: bd554ff cũng qua 135/135 khi bỏ hai dòng này. Giờ quan trọng hơn vì `context` và fallback đi qua đây |
| Bỏ điều kiện cuối dòng của `KEY_REFERENCE` | `harness.py:213` | `key: a.key, # hunter2` sẽ lọt. Danh sách near-miss chưa có ca này |

Tôi đã chạy ca AUTH sau khi có bằng chứng và code xử lý đúng. Có thể đưa thẳng vào suite:

```python
def test_banned_errors_never_fall_back(self):
    for reply, code in (((401, b'', None), 'AUTH_FAILED'), ((403, b'', None), 'AUTH_FAILED'),
                        (b'{bad', 'BAD_JSON')):
        self.observe([batch(tool()), reply], code, 2)
        self.assertIsNone(self.events[-1]['fallback'])
```

Hai test còn lại:

- `request()`: file `context` có dòng cuối là `token:` phải ra `SENSITIVE_DATA` với 0 POST.
- Near-miss: `h.check_text('key: a.key, # hunter2')` phải ném `SensitiveData`.

Đã chạy thử ba test này trên bản sao: code hiện tại qua, và cả bốn biến thể trong bảng đều bị bắt.

### Low

**L1. `--debug-raw` lưu được secret tách bằng `\n` bên trong `arguments`.** `harness.py:1303-1305`. `arguments` là chuỗi JSON chưa giải mã, còn `ESCAPE` (dòng 239) không xử lý `\n`. Tái hiện: response sai `index`, `arguments` là `{"path":"<9 ký tự đầu của key>\n<phần còn lại>"}` (với `\n` là escape JSON), chạy `--debug-raw`: log ghi `SAVED`. Trường hợp secret liền mạch hoặc xuống dòng thật đều ra `BLOCKED`. Rủi ro thấp: cờ tắt mặc định, file 0600 cục bộ, model phải tự sinh key tách đôi. Sửa: giải mã `arguments` rồi `check_values`, giống dòng 1484-1488.

**L2. Phần bị vứt không được quét.** `harness.py:1041` (văn bản kèm call), `harness.py:1045` (call thứ 9 trở đi), `harness.py:1432` (response sai shape). Session key nằm ở đó thì phiên vẫn tới `DONE`. Đã xác nhận nó không vào log, body hay plan, nên không phải rò rỉ. Mất tín hiệu là model đang nhắc lại key.

**L3. Contract không ở byte 0 bị bỏ qua im lặng.** `harness.py:960-963`. BOM, dòng trống hoặc dấu cách ở đầu file khiến spec `mode: content` chạy như `plan`, tốn POST rồi `INVALID_FINAL`. BOM dễ gặp khi soạn trên Windows. Nên trả `SPEC_INVALID` nếu marker xuất hiện sau BOM hoặc khoảng trắng đầu file.

**L4. Spec chỉ có contract, thân rỗng, vẫn gửi đi.** `harness.py:985`. `read_spec` kiểm tra rỗng trước khi gỡ contract. Tái hiện: `spec({'mode':'content'}, '')` gửi đúng `SPEC:\n` và publish với exit 0. Nên là `SPEC_INVALID`.

**L5. Lượt bị buộc ra final vẫn nhận lời nhắc gọi tool.** `harness.py:1438` và `harness.py:1446`. Sau `FINAL_PROMPT` ở lượt 16, response sai shape làm harness gửi "Gửi lại 1–4 tool_calls"; final thiếu bằng chứng nhận "hãy gọi read". Model làm theo thì gặp `LIMIT`, và `LIMIT` che mất `INVALID_FINAL`. Số POST vẫn bị chặn. Sửa: chọn `FINAL_ONLY_PROMPT` khi `forced`.

**L6. `TOOL_ECHO` để lọt vài dạng gọi tool ở review/content.** `harness.py:1154`. Bốn dạng sau được publish với exit 0: `[{"name":"read",...}]`, `{"id":"c1","name":"read",...}`, `{"tool":"read",...}`, và câu dẫn rồi tới khối `{"tool_calls":...}`. Regex đúng nguyên văn plan. Có thể bắt thêm khi toàn bộ final parse được thành JSON gọi tool.

**L7. Lỗi `context` khó chẩn đoán.** `harness.py:1405-1408`. Chỉ có `index`, trong khi `denied.rule` và `denied.source_line` đã có sẵn nhưng bị bỏ. Đây chính là loại sự cố bước 1.6 muốn chữa. Ngoài ra `context` kết thúc bằng nhãn trống cho `SENSITIVE_DATA` sau một GET, và số dòng báo ra là dòng của prompt, không phải của file. File `context` rỗng cũng được tính là bằng chứng (`harness.py:1410`), khác với `read`.

**L8. `sections` có dấu cách thừa không bao giờ thỏa.** `harness.py:974`, `harness.py:1167`. `" Kết luận "` hợp lệ khi đọc contract, nhưng heading `## Kết luận` không khớp, tốn 3 POST rồi `INVALID_FINAL`. Sửa: `strip()` khi so sánh.

**L9. Ghép secret tách dòng bắt được ít hơn README mô tả.** `harness.py:215-217`. Vẫn lọt: `"sk-abc1" "defg..."` cùng dòng, `concat!("AKIA", "...")`, nối bằng `.` của PHP, backtick của JS, hai dòng cách nhau một dòng trống, và token không nháy trong dòng thêm của diff (`+AKIA` rồi `+ABC...`). Trước đây cũng lọt, nên không phải lỗ mới. README nên nói rõ chỉ ghép qua xuống dòng và dấu `+`.

## 3. Kết luận theo từng trọng tâm

1. **Secret-gate:** ngoại lệ mới duy nhất là `KEY_REFERENCE`, đúng plan. Secret dạng `hunter2.key` lọt, plan đã chấp nhận. `api_key`, `password`, `KEY:`, `let mut key`, hai nhãn trên một dòng và bản bọc JSON vẫn bị chặn. `context` từ chối symlink, hardlink, `.env`, `.git/config`, `..`, path tuyệt đối và file chứa session key, tất cả với 0 HTTP. Fallback chỉ đóng gói kết quả đã qua gate, rồi bị quét lại khi gửi.
2. **DENIED/SCAN_LIMIT:** không thấy đường moi dần. Gate quét cả file trước khi cắt cửa sổ, nên đổi `start`, `limit` hay dùng grep đều không lấy được mẩu nào. Model chỉ thấy `DENIED`; rule và số dòng chỉ nằm trong log. Trần 6 file và 32 call có hiệu lực.
3. **Protocol/final repair:** không có vòng vô hạn. Ca xấu nhất đo được là **21 POST**, cộng tối đa 2 lần retry 429/503. `SENSITIVE_DATA`, `AUTH_FAILED`, sai model và JSON hỏng dừng ngay, cả trước lẫn sau fallback.
4. **Mode/contract:** mode lạ, sai kiểu, trùng key, trường lạ và xung đột với CLI đều `SPEC_INVALID` trước HTTP. CLI cũ không có `--mode` vẫn là `plan`. Trần theo mode đúng bảng 2.1.
5. **Fallback:** tối đa một lần, đủ điều kiện 60 s và bằng chứng, trả lỗi gốc khi model lại gọi tool. Vấn đề còn lại là M1.
6. **Test:** không thấy test nào bị nới để cho qua. Các thay đổi kỳ vọng khớp bảng 1.7, 3.9, 4.7 và bước 5.7. Khoảng trống ở M2.

## 4. Mutation sống sót khác

- **Tương đương, không cần test:** bỏ điều kiện `packed` trong `fall_back` (đã có `'tools' not in body`); bỏ `check_path` ở `context` (`open_under_root` kiểm tra lại); cho phép sửa `JSON` (qua CLI, `decode` đã trả `BAD_JSON` trước).
- **Trùng lớp bảo vệ:** bỏ một trong hai lần quét ở `dump_raw` hoặc ở `request()`. Bỏ cả hai ở `dump_raw` thì test bắt được.
- **Thiếu test, tác động thấp:** `RESERVE_TURNS=4` (ca 21 POST cần đúng 5); `raw='{}'` thay `'null'` (test dùng `read`, cần dùng `list`); bỏ `CONTEXT_LIMIT` khỏi `FALLBACK`; bỏ giới hạn kích thước bài cũ; `gathered` chỉ giữ `read`; `context` quét không kèm session key (`request()` vẫn chặn).

## 5. Các điểm lệch plan trong báo cáo Sonnet

| # | Điểm lệch | Đánh giá |
|---:|---|---|
| 1 | Test content kiểm tra `Viết kế hoạch` | Chấp nhận. Plan tự mâu thuẫn |
| 2 | `c.get('mode', ...)` | Chấp nhận. Snippet của plan để `0` và `""` lọt |
| 3 | Câu sửa final riêng cho mode khác | Chấp nhận, cần thiết |
| 4 | Ném lại lỗi gốc sau fallback | Chấp nhận. Đúng bảng test 5.1 |
| 5 | `context` hiện trong prompt đầu | Chấp nhận. Theo plan thì model không thấy bằng chứng |
| 6 | Quét bài cũ ở cả hai dạng | Chấp nhận, siết hơn plan. Có test khóa |
| 7 | Câu sửa protocol cho phiên không tool | Chấp nhận. Còn sót lượt `forced` (L5) |
| 8 | **`tools:"none"` thiếu bằng chứng thì `SPEC_INVALID`** | **Chấp nhận, nên giữ.** Chạy trước HTTP, có test khóa. Phiên không tool không thể lấy bằng chứng, nên mọi final đều trượt. Không chặn nhầm `content`, `evidence:false`, spec có `context` hay `verified-excerpts`. README đã ghi |
| 9 | Heading con tính cho heading cha | Chấp nhận |
| 10 | Plan có `sections` giữ regex chặt | Chấp nhận. Plan có khối `json` vẫn bị loại |
| 11 | Trần spec tính cả contract | Chấp nhận, siết hơn |
| 12 | `--debug-raw` gồm final bị loại | Chấp nhận. Mặc định tắt, đúng quyết định owner. Xem L1 |

Hai quyết định owner khác được tôn trọng: gate không nới ngoài plan, exit code sau fallback vẫn 0 kèm `end.fallback`.

## 6. Điều kiện trước commit

**Nên làm**

1. Sửa M1, hoặc owner ghi nhận là giới hạn đã biết trong README.
2. Thêm test cho M2: `AUTH_FAILED` và `BAD_JSON` sau khi có bằng chứng, chốt quét trong `request()`, near-miss `key: a.key, # hunter2`.
3. Chạy lại suite sau khi sửa.

**Khi commit**

4. Add từng file theo tên. Không đưa `harness.py.bak-pre-implement-mode` vào.
5. Plan muốn fix10+fix11 là commit riêng, nhưng giờ chúng đã trộn với phase 1–5 trong `harness.py` và `tests/test_rust_excerpts.py`. Owner chọn tách tay hoặc ghi rõ trong message.

**Sau commit, trước khi dùng rộng**

6. Chạy thật spec Helium và Neon SDR-15 v2 khi owner cho phép. Mọi kết quả ở đây là offline.
7. Script điều phối phải đọc `end.fallback` và nâng timeout cho implement lên trên 1500 s.

Low có thể để đợt sau. L3, L4 và L5 đáng làm trước vì sửa ngắn và tiết kiệm POST.
