# Plan sửa geminiweb2api harness: mode linh hoạt, protocol bền, secret-gate bớt chặn nhầm

> **Cho agent triển khai:** dùng `superpowers:subagent-driven-development` hoặc `superpowers:executing-plans`, làm từng phase theo checkbox. Mỗi phase: viết test đỏ, sửa code, chạy suite, commit.

**Mục tiêu:** một phiên harness không chết vì lỗi có thể sửa được, và trả đúng loại đầu ra mà task yêu cầu.

**Kiến trúc:** giữ một file `harness.py`, chỉ dùng stdlib. Thêm bảng `MODES` làm nguồn duy nhất cho giới hạn và prompt. Thêm khối contract tùy chọn ở đầu spec. Mọi lỗi phiên đi qua một điểm quyết định: sửa, đóng gói ngữ cảnh, hoặc dừng.

**Nền:** `main` bd554ff cộng fix10+fix11 chưa commit (`harness.py` 1334 dòng). Số dòng dưới đây tính theo working tree này. Ký hiệu **[mới]** là thứ chưa có trong code.

## Ràng buộc chung

- Python 3.11+, stdlib, Linux/WSL, không thêm dependency.
- Tool chỉ đọc. Không đổi `check_path`, `safe_name`, `open_under_root`, `root_fd`, `output_dir`.
- Không log matched text, path gốc, query, ID call hay nội dung model.
- Lệnh CLI hiện tại vẫn chạy, không có `--mode` thì là `plan`.
- `SENSITIVE_DATA`, `AUTH_FAILED` và sai model không bao giờ được retry hay fallback.
- Không sửa `~/gemini-web2api`.

---

## 1. Bằng chứng đã kiểm tra

Suite hiện tại qua **139/139**. Chạy tuần tự mất 20,7 s, chạy song song theo file mất 8,8 s.

### Kết quả phiên thật trong JSONL còn trên máy

| Phiên | Kết thúc | Nguyên nhân thấy trong log |
|---|---|---|
| neon-plan2, neon-plan3 (23/12) | PROTOCOL | Log cũ chưa có `detail` |
| neon-plan4 (23/12) | TOOL_ERRORS | 2 DENIED, 1 SCAN_LIMIT |
| PLAN-neon-high (25/12) | TOOL_ERRORS | 2 DENIED khi dispatch, cùng một batch |
| PLAN-neon-high2 (25/12) | TOOL_ERRORS | 2 DENIED khi dispatch, cùng một batch |
| PLAN-neon-high3, high4 (25/12) | SENSITIVE_DATA | Spec bị chặn, LABEL layer 0, 0 POST |
| PLAN-neon-high5 (25/12) | TOOL_ERRORS | Đọc **cùng một file** hai lần ở hai đoạn khác nhau |
| helium-bai1b (25/12) | DONE | 9 lượt, 19 call, 150 s, 1 lần sửa final |

### Điều này làm thay đổi ưu tiên

1. **Ngưỡng `denials>=2` (dòng 1261) là lỗi giết phiên nhiều nhất trong log**, không phải PROTOCOL. Cả ba phiên TOOL_ERRORS ngày 25/12 đều dừng ở đây. Secret-gate chặn nhầm làm nó dễ xảy ra hơn. Vì vậy nó được sửa đầu tiên.
2. **Sửa final đang thiếu ngữ cảnh.** Dòng 1195 chỉ thêm yêu cầu sửa, không thêm câu trả lời bị loại. Model phải "bổ sung tiêu đề" cho văn bản mà nó không thấy.
3. **Mode plan không có lượt sửa ở turn 16.** Dòng 1189 chỉ chặn `implement`. Với `plan`, code thêm prompt rồi hết vòng lặp và trả `LIMIT`, che mất `INVALID_FINAL`.
4. **Regex dòng 1029 loại văn bản hợp lệ.** Mọi khối ` ```json ` hoặc chuỗi `"name":` đều thành INVALID_FINAL. Bài review có trích JSON sẽ trượt dù nội dung đúng.
5. **Bridge có đường lỗi riêng mà harness chưa xử lý.** `tool_bridge.py:12,636-665` tự thử 3 lần rồi `server.py:779-792` trả HTTP 502. Harness gộp thành `HTTP_ERROR` (dòng 155) và dừng ngay. Đây là ứng viên khớp nhất với "tool-loop lỗi 3 lượt", nhưng chưa có log để khẳng định.
6. **Bridge bản hiện tại khó sinh DUPLICATE_ID và MIXED_CONTENT.** ID là `call_` + 8 hex ngẫu nhiên, content là null khi có call. Vẫn xử lý hai lỗi này vì rẻ, nhưng CALL_COUNT là nghi phạm chính.
7. **Secret-gate chặn rất rộng.** Trên 4.030 file nguồn cục bộ (gemini-web2api, `~/web`, thư viện Python), 1.673 file bị chặn, khoảng 41%. Mẫu này không đại diện cho repo Rust.

---

## 2. Thiết kế

### 2.1 Mode và giới hạn

| | plan | implement | review **[mới]** | content **[mới]** |
|---|---:|---:|---:|---:|
| Lượt có tool | 16 | 16 | 16 | 12 |
| Call | 32 | 32 | 32 | 24 |
| Phiên (s) | 900 | **1500** | 900 | 600 |
| Spec (byte) | **32768** | **49152** | 65536 | 32768 |
| Final (byte) | **49152** | 98304 | 49152 | 65536 |
| Lượt có thể ra final, deep+high (s) | **240** | 480 | 240 | 240 |
| Lượt có thể ra final, còn lại (s) | **180** | 240 | 180 | 180 |
| Phải đọc file trước final | có | có | có | không |

Số in đậm là giá trị đổi so với hiện tại.

Lý do:

- **Giữ 16 lượt và 32 call.** Phiên thành công duy nhất dùng 9 lượt, 19 call. Chưa có phiên nào chạm trần, nên nâng lên chỉ tăng quota. Content lấy 12/24 vì vừa đủ trùm phiên đó.
- **Implement 1500 s.** Một lượt diff có thể mất 480 s. Đọc 300 s, viết 480 s, sửa 480 s đã là 1260 s, nên trần 900 s làm lượt sửa gần như vô dụng.
- **Lượt final của plan 240 s.** Đã thấy POST 74 s ở deep+high khi ngữ cảnh mới 6,7 KB. Trần 120 s mỏng khi ngữ cảnh gần 128 KB.
- **Spec review 64 KB** để nhúng diff, vẫn còn nửa POST cho bằng chứng.
- **`POST_LIMIT` giữ 131072.** Đã chạy được 107.734 byte, chưa có bằng chứng upstream nhận tốt hơn mức này.
- **`SESSION_BYTES` lên 2097152.** Lịch sử được gửi lại mỗi lượt. Review với spec 64 KB và khoảng 40 KB bằng chứng cần gần 1,6 MB cho 16 lượt, vượt trần 1,25 MB hiện tại.
- **Dự phòng 5 lượt không tool** cho sửa protocol (2), sửa final (2), fallback (1).

### 2.2 Contract trong spec

Tùy chọn. Phải nằm ở byte đầu tiên của spec:

```text
<!-- harness-contract
{"mode":"review","sections":["Kết luận","Phát hiện"],"max_bytes":16384}
-->
Nội dung nhiệm vụ...
```

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `mode` | một trong 4 mode | Dùng khi CLI không truyền `--mode` |
| `sections` | 1–12 chuỗi, mỗi chuỗi ≤80 ký tự | Heading bắt buộc, phải có nội dung. Thay bộ nhãn mặc định của plan |
| `max_bytes` | 1024 đến trần của mode | Chỉ được siết, không được nới |
| `evidence` | bool | Bắt buộc đọc file hay không |
| `tools` | `"auto"` hoặc `"none"` | `none` gửi một lượt với ngữ cảnh đóng gói |
| `context` | 1–16 path | File harness đọc sẵn qua `read_text` |

Quy tắc:

- Trường lạ, sai kiểu hoặc JSON trùng key thì `SPEC_INVALID`, trước khi gọi HTTP.
- CLI và contract khai báo mode khác nhau thì `SPEC_INVALID`, không âm thầm chọn một bên.
- `implement` không nhận `sections`, vì đầu ra phải là diff thuần.
- `evidence:false` bị từ chối ở `implement`.
- `<!-- verified-excerpts -->` vẫn dùng được, đặt ngay sau contract hoặc ở dòng đầu như cũ.
- Contract chỉ đổi định dạng. Nó không đổi được quyền tool, secret-gate hay trần của mode.

Không có contract thì `review` và `content` chỉ cần văn bản không rỗng, đúng kích thước và không phải JSON gọi tool. Đây là chủ ý: định dạng cụ thể thuộc về spec.

### 2.3 Xử lý lỗi

| Lỗi | Hiện tại | Sau sửa |
|---|---|---|
| 5–32 call | Dừng | Chạy 8 call đầu, báo model phần chưa chạy |
| Trên 32 call | Dừng | Yêu cầu gửi lại |
| Call kèm văn bản | Dừng | Bỏ văn bản, chạy call |
| ID trùng hoặc sai dạng | Dừng | Harness cấp ID mới |
| Arguments quá dài | Dừng cả batch | Riêng call đó trả `BAD_ARGS` |
| Sai shape, finish, tên | Dừng | Sửa tối đa 2 lần mỗi phiên |
| Sai model, JSON không hợp lệ | Dừng | Giữ nguyên |
| Final sai định dạng | Sửa 1 lần, không kèm bài cũ | Sửa tối đa 2 lần, kèm bài cũ và lý do. Trả lại y nguyên thì dừng |
| DENIED | 2 lần là chết | Đếm theo file khác nhau, trần 6 |
| SCAN_LIMIT, NOT_FOUND, TOOL_TIMEOUT, GIT_*, LINE_TOO_LONG, REPEATED_CALL | Tính vào 5 lỗi cộng dồn | Không tính. Vẫn bị chặn bởi trần call và STALLED |
| BAD_ARGS, UNKNOWN_TOOL | Cộng dồn, không reset | 5 lỗi liên tiếp, reset khi có call thành công. Trần tổng 8 |

Prompt vẫn khuyên tối đa 4 call (`MAX_BATCH`). Parser nhận 8 (`ACCEPT_BATCH` **[mới]**). Chênh lệch này là chủ ý, để dung sai không trở thành mức model nhắm tới.

### 2.4 Fallback đóng gói ngữ cảnh

Khi tool-loop hỏng, harness dựng lại cuộc hội thoại gồm system không tool, spec và bằng chứng đã đọc. Sau đó gửi không có `tools`/`tool_choice`. Bridge khi đó đi qua `messages_to_prompt`, không đi qua parser tool. Đây là đường `verified-excerpts` đang dùng.

- **Kích hoạt:** PROTOCOL hết lượt sửa, TOOL_ERRORS, STALLED, LIMIT, CONTEXT_LIMIT, hoặc HTTP 502 khi request có `tools`.
- **Không kích hoạt:** SENSITIVE_DATA, sai model, AUTH_FAILED, TIMEOUT, 429/503, INVALID_FINAL.
- **Điều kiện:** chưa fallback lần nào, còn ít nhất 60 s, và đã có bằng chứng nếu mode yêu cầu.
- **Minh bạch:** log có event `fallback`, event `end` có trường `fallback`. Prompt buộc model nêu phần chưa đọc được.

---

## 3. Thứ tự triển khai

| Phase | Nội dung | Ước lượng `harness.py` | Ước lượng test/tài liệu |
|---|---|---:|---:|
| 0 | Chốt nền fix10+fix11 | 0 | 0 |
| 1 | Phân loại lỗi tool và log chẩn đoán | +45 / −12 | +75 / −20 |
| 2 | Secret-gate | +32 / −3 | +85 |
| 3 | Protocol và sửa final | +105 / −30 | +170 / −30 |
| 4 | Mode, contract, giới hạn | +150 / −45 | +200 / −25 |
| 5 | Fallback | +75 / −8 | +150 / −12 |
| | **Tổng** | **≈ +407 / −98** | **≈ +680 / −87** |

Phase 1 và 2 độc lập nhau. Phase 3 cần 1, phase 4 cần 3, phase 5 cần 4. Có thể dừng sau bất kỳ phase nào mà harness vẫn dùng được.

### Lệnh gate dùng cho mọi phase

```sh
cd ~/geminiweb2api-harness
ls tests/test_*.py | xargs -P 6 -I{} sh -c \
  'python3 -I -B -m unittest discover -s tests -p "$(basename {})" >/tmp/$(basename {}).out 2>&1 \
   && echo "ok {}" || { echo "FAIL {}"; tail -30 /tmp/$(basename {}).out; exit 1; }'
```

Đạt khi mọi dòng là `ok` và exit code bằng 0.

---

### Phase 0: chốt nền

- [ ] Chạy gate, xác nhận 139 test qua.
- [ ] Commit riêng `harness.py` và `tests/test_rust_excerpts.py` (fix10+fix11). Không gộp với phase sau.
- [ ] Không commit `harness.py.bak-pre-implement-mode`. Hỏi owner trước khi xóa.
- [ ] Tạo nhánh `flex-harness`.

**Nghiệm thu:** `git diff` rỗng, gate xanh. **Rollback:** không cần.

---

### Phase 1: phân loại lỗi tool và log chẩn đoán

**Sửa:** `SensitiveData` (234), `checked_source` (413), `SYSTEM`/`SYSTEM_IMPLEMENT` (861, 873), `run_session` (1084, 1242–1271), `_main` (1314).

- [ ] **Bước 1.1: test đỏ.** Thêm vào `tests/test_neon_sessions.py`:

```python
def test_denied_files_do_not_kill_session(self):
    for name in ('x.py', 'y.py'):
        (self.tree/'src'/name).write_text('password = "sentinel-value"\n')
    denied = batch(tool('d', path='src/x.py'), tool('e', path='src/y.py'))
    self.replay([self.first, denied, GOOD])          # PLAN-neon-high, high2
    self.assertEqual([e['error'] for e in self.tools[-2:]], ['DENIED']*2)
    self.assertEqual({e['denied_rule'] for e in self.tools[-2:]}, {'LABEL'})
    self.assertNotIn('sentinel-value', str(self.events))

def test_same_denied_file_counts_once(self):
    (self.tree/'src/x.py').write_text('password = "sentinel-value"\n')
    windows = batch(tool('d', path='src/x.py', start=1), tool('e', path='src/x.py', start=2))
    self.replay([self.first, windows, GOOD])         # PLAN-neon-high5
    self.assertEqual([e['denials'] for e in self.tools[-2:]], [1, 1])

def test_six_denied_files_stop(self):
    calls = [tool('d'+str(i), path=f'../{i}') for i in range(6)]
    self.replay([self.first, batch(*calls[:3]), batch(*calls[3:])], ('TOOL_ERRORS', 4))
```

- [ ] **Bước 1.2: giữ lý do từ chối trong tiến trình.** Model vẫn chỉ thấy `DENIED`.

```python
class SensitiveData(Fail):
    def __init__(self,rule,layer,line=None):
        super().__init__('SENSITIVE_DATA')
        self.rule,self.layer,self.line=rule,layer,line

# checked_source, thay hai dòng cuối
        denied=Fail('DENIED')
        denied.rule,denied.source_line=e.rule,e.line
        raise denied from None
```

Hai chỗ `raise SensitiveData('LABEL',layer)` trong `check_text` truyền thêm số dòng khi `layer==0`: `view.count('\n',0,match.start())+1`. Dùng tên `source_line` vì dòng 1246 đang gửi thuộc tính `line` của lỗi cho model.

- [ ] **Bước 1.3: thay bộ đếm.**

```python
HARD_ERRORS=('BAD_ARGS','UNKNOWN_TOOL')
HARD_STREAK,HARD_TOTAL,DENIED_FILES=5,8,6

# khởi tạo trong run_session, thay empty=denials=bad_batches=0
empty=streak=hard=0
denied=set()

# trong vòng lặp call, thay denials+=1 và khối dòng 1258-1262
if error=='DENIED':
    target=parsed[i].get('path') if isinstance(parsed[i],dict) else None
    denied.add(target if isinstance(target,str) else name)
# event('tool', ...) dùng denials=len(denied), thêm denied_rule và denied_line
if error:
    stats['errors']+=1
    if error in HARD_ERRORS: streak+=1;hard+=1
    if streak>=HARD_STREAK or hard>=HARD_TOTAL or len(denied)>=DENIED_FILES:
        raise Fail('TOOL_ERRORS',4)
    continue
streak=0
```

`denied_rule` lấy từ `getattr(e,'rule',None)` trong nhánh `except Fail`. Với `OSError` ghi `'IO'`. Hai biến này phải đặt lại `None` ở đầu mỗi call.

- [ ] **Bước 1.4: bỏ `bad_batches`.** Batch toàn lỗi không thêm record nên `empty>=3` đã bao phủ. Giữ nguyên ba điều kiện STALLED còn lại.
- [ ] **Bước 1.5: prompt.** Thêm vào hai SYSTEM: `DENIED áp dụng cho cả file, đổi start hoặc limit không có tác dụng.`
- [ ] **Bước 1.6: spec bị chặn thì chỉ ra dòng.** Event `sensitive_data` thêm `line`. `_main` in `rule` và `line` ra stderr. Đây là sự cố neon-high3/high4, nơi người dùng không biết phải sửa dòng nào.
- [ ] **Bước 1.7: cập nhật test cũ có chủ đích.**

| Test | Đổi |
|---|---|
| `test_neon_sessions.test_two_denials_abort_mid_batch_at_ten` | Phiên tiếp tục sau 2 file bị từ chối, vẫn kiểm tra sentinel không lọt |
| `test_protocol_gate.test_turn_and_call_limits` dòng 65 | Hai path `../` không còn dừng phiên. Ca 3+2 `UNKNOWN_TOOL` giữ nguyên |
| `test_rust_excerpts.test_secret_outside_read_window_blocks_entire_source` | Cùng file nên `denials` là 1, 1, thêm phản hồi final |
| `test_acceptance.test_secret_never_enters_fake_body` | STALLED ở POST thứ 3 thay vì thứ 2 |

- [ ] **Bước 1.8:** gate, commit `fix: stop killing sessions on recoverable tool errors`.

**Nghiệm thu:** ba chuỗi call của neon-high, high2 và high5 đều đi tới final. Không sentinel nào có trong log hoặc body.
**Rủi ro:** model có thêm lượt dò path bị cấm. Mỗi lần vẫn bị chặn như cũ, trần là 6 file và 32 call.
**Rollback:** revert commit. Không đổi định dạng đầu vào.

---

### Phase 2: secret-gate

**Sửa:** hằng số cạnh `RUST_NON_VALUE` (194), `check_text` (284). **Test:** `tests/test_rust_excerpts.py`, `tests/test_t41.py`.

Đoạn dưới đã chạy thử trên bản sao ở `/tmp`:

| Phép đo | Kết quả |
|---|---|
| Suite hiện có | Qua toàn bộ |
| 5 mẫu Rust hợp lệ | Từ chặn sang cho qua, cả khi bọc 2 lớp JSON |
| 13 mẫu phải chặn | Vẫn bị chặn |
| 5 mẫu token tách dòng | Từ lọt sang bị chặn |
| 3.790 file thật | 0 file mới bị chặn, 0 file mới được thả |
| Thời gian quét | 15,3 s lên 16,9 s, khoảng +10% |

**0 file được thả** nghĩa là bản sửa này chữa đúng các dạng Rust của sự cố, không làm giảm tỷ lệ chặn 41% nói chung. Xem quyết định Q1.

- [ ] **Bước 2.1: test đỏ.**

```python
def test_key_references_pass_in_every_layer(self):
    for line in ("    key: &'a Key,", "fn f(key: &'a Key) {}", '            key: &res.blob.key,',
                 '    let key = test_key;', '        key: row.key,'):
        wrapped = h.enc({'content': h.enc({'text': line}).decode()}).decode()
        for text in (line, wrapped):
            with self.subTest(text=text): h.check_text(text)

def test_key_reference_near_misses_stay_blocked(self):
    for line in ('key: hunter2,', "key: &'a sample,", 'let key = hunter2;',
                 'let key = test_key_9f8e7d;', 'key: &res.blob.secretvalue,', 'key: abc.def.ghi,',
                 'api_key: &res.blob.key,', 'password: &res.blob.key,', "key: &'a Key = \"abc\",",
                 'let key = test_key; key = "abc"'):
        with self.subTest(line=line), self.assertRaises(h.SensitiveData): h.check_text(line)

def test_split_secrets_are_joined(self):
    for text in ('AKIA\nABCDEFGH1JKLMNOP', '"sk-abc1" \n "defghijklmnop"',
                 '"ghp_abc1" + "defghijklmnop"', 'x = "AIza1" \\\n  "abcdefghijkl"',
                 '+"sk-abc1"\n+"defghijklmnop"'):
        with self.subTest(text=text), self.assertRaises(h.SensitiveData) as error: h.check_text(text)
        self.assertEqual(error.exception.rule, 'SPLIT')
    for text in (self.key[:9]+'\n'+self.key[9:], f'"{self.key[:9]}" + "{self.key[9:]}"'):
        with self.assertRaises(h.SensitiveData) as error: h.check_text(text, self.key)
        self.assertEqual(error.exception.rule, 'SESSION_KEY')
    h.check_text('task-\nadministration-guide')
```

- [ ] **Bước 2.2: hằng số.** Thêm `import functools`.

```python
# Only bare key, never api_key, token or password. The value must be a borrowed
# type with a lifetime, a field path ending in .key, or a fixed fixture name.
KEY_REFERENCE = re.compile(
    r"key:[ \t]*&'[a-z_]\w{0,15}[ \t]+(?:mut[ \t]+)?(?:str|String|Key)[ \t]*(?=[,)])|"
    r'(?:key:[ \t]*|(?<=let )key[ \t]*=[ \t]*)&?(?:[a-z_][a-z0-9_]{0,31}\.){1,4}key[ \t]*'
    r'(?=[,;)}](?:\Z|[ \t]*(?:\Z|\r?\n|\\++[rn]|\\*+"[,}\]])))|'
    r'(?<=let )key[ \t]*=[ \t]*&?(?:test|fake|dummy|mock|sample)_key;(?=\Z|\r?\n|\\++[rn]|\\*+"[,}\]])')
JOIN = re.compile(
    r'''["'][ \t]*(?:[+\\][ \t]*)?\r?\n[-+ \t]*[rbuf]?["']|["'][ \t]*\+[ \t]*[rbuf]?["']|'''
    r'\\\r?\n[ \t]*|(?<=[A-Za-z0-9_-])\r?\n[ \t]*(?=[A-Za-z0-9_-])')
TOKEN_PREFIX = re.compile(r'sk-|gh[pousr]_|github_pat_|AIza|AKIA|xox[baprs]-')
# Joining creates new text, so require a boundary, exact case and a digit.
SPLIT_TOKEN = re.compile(
    r'(?<![A-Za-z0-9_-])(?:sk-|gh[pousr]_|github_pat_|AIza|AKIA|xox[baprs]-)'
    r'(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{12,}')

@functools.lru_cache(maxsize=4)
def split_key(key):
    return re.compile(r'''[\s"'+\\]*'''.join(map(re.escape,key)))
```

- [ ] **Bước 2.3: `check_text`.** Thêm hai dòng sau kiểm tra `TOKEN` (292), và mở rộng điều kiện ở dòng 295:

```python
if key and split_key(key).search(view): raise SensitiveData('SESSION_KEY',layer)
if TOKEN_PREFIX.search(view) and SPLIT_TOKEN.search(JOIN.sub('',view)): raise SensitiveData('SPLIT',layer)
...
if RUST_NON_VALUE.match(view,match.start()) or KEY_REFERENCE.match(view,match.start()): continue
```

- [ ] **Bước 2.4:** thêm test đọc một file `.rs` chứa đủ ba dạng qua `observe`, final `DONE`. Phép này kiểm tra cả lần quét lại request.
- [ ] **Bước 2.5:** gate, commit `fix: allow Rust key references and detect split secrets`.

**Nghiệm thu:** ba nhóm test qua. Đọc `audit.rs` thật không còn DENIED. Nếu còn, `denied_rule` và `denied_line` từ phase 1 chỉ ra dòng tiếp theo cần xét.
**Rủi ro:** một secret đúng dạng `a.b.key` sẽ lọt. Các kiểm tra TOKEN, DSN và session key vẫn chạy trước ngoại lệ.
**Còn hở:** nhãn bị tách (`"tok" + "en=..."`), prefix bị tách (`"s" + "k-..."`), token toàn chữ tách dòng, base64, secret không nhãn. Giữ cảnh báo tương ứng trong README.
**Rollback:** revert commit, độc lập với các phase khác.

---

### Phase 3: protocol và sửa final

**Sửa:** `parse_choice` (915), `InvalidDiff` (961), `valid_final` (1020), `run_session` (1166–1218), `parse_args` (89).

- [ ] **Bước 3.1: test đỏ.** Sửa `test_neon_sessions.test_oversized_batch_after_three_or_seven_calls` và thêm:

```python
def test_large_batch_is_clipped_and_reported(self):
    (self.tree/'src/long.py').write_text('x\n'*40)
    many = [tool('m'+str(i), path='src/long.py', start=i+1, limit=1) for i in range(10)]
    self.replay([self.first, batch(*many), GOOD])
    self.assertEqual(len(self.tools), 3+8)
    self.assertIn('8/10', json.loads(self.posts[-1])['messages'][-1]['content'])

def test_recoverable_envelopes(self):
    mixed = batch(tool('m'))
    mixed['choices'][0]['message']['content'] = 'ignored-text'
    for reply, note in [(mixed, 'MIXED_CONTENT'), (batch(tool('a', path='src/3.py')), 'CALL_ID'),
                        (batch(call('n', 'read', 'x'*4097)), 'ARGUMENTS')]:
        with self.subTest(note=note):
            (self.tree/'a.txt').write_text('hello\n')
            self.replay([self.first, reply, GOOD])
            self.assertIn(note, str([e for e in self.events if e['event'] == 'normalized']))
            self.assertNotIn('ignored-text', str(self.events)+str(self.posts))

def test_protocol_repair_is_bounded(self):
    bad = batch(*[tool('z'+str(i)) for i in range(33)])
    self.replay([self.first, bad, GOOD])
    self.replay([self.first, bad, bad, bad], ('PROTOCOL', 3))
```

- [ ] **Bước 3.2: chuẩn hóa trong `parse_choice`.** Thêm tham số `notes=None`, vẫn trả bộ ba như cũ.

```python
ACCEPT_BATCH,RAW_BATCH,ARG_BYTES=8,32,4096

notes=[] if notes is None else notes
...
if reason not in ('tool_calls','stop') or not isinstance(calls,list) or reason=='stop' and not calls:
    raise ProtocolError('FINISH',count)
if reason=='stop': notes.append('FINISH')
if msg.get('content') is not None:
    if not isinstance(msg['content'],str): raise ProtocolError('MESSAGE',count)
    notes.append('MIXED_CONTENT')            # text is dropped, never replayed or logged
if not 1<=count<=RAW_BATCH: raise ProtocolError('CALL_COUNT',count)
if count>ACCEPT_BATCH: notes.append('CALL_COUNT')
for c in calls[:ACCEPT_BATCH]:
    ...
    if not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',cid) or cid in seen or cid in new:
        cid='call_'+uuid.uuid4().hex[:16]
        notes.append('CALL_ID')
    ...
    if not isinstance(raw,str): raise ProtocolError('ARGUMENTS',count)
    if len(raw.encode())>ARG_BYTES:
        raw='null'                           # validate_object rejects it as BAD_ARGS
        notes.append('ARGUMENTS')
```

Dùng `'null'` chứ không dùng `'{}'`, vì `list` với `{}` sẽ chạy bằng giá trị mặc định. `ARG_BYTES` là 4096 vì path 512 byte viết dạng `\uXXXX` có thể vượt 2048.

- [ ] **Bước 3.3: vòng sửa protocol.**

```python
PROTOCOL_REPAIRS=FINAL_REPAIRS=2
UNREPAIRABLE=('MODEL','JSON')
PROTOCOL_PROMPT=(f'Phản hồi trước không đọc được. Gửi lại 1–{MAX_BATCH} tool_calls hợp lệ '
                 'không kèm văn bản, hoặc trả lời cuối dạng văn bản.')

except ProtocolError as e:
    event('protocol_error',detail=e.detail,call_count=e.call_count,**shape(response))
    if e.detail in UNREPAIRABLE or protocol_repairs>=PROTOCOL_REPAIRS: raise
    protocol_repairs+=1
    messages.append(dict(role='user',content=PROTOCOL_PROMPT))
    continue
```

Response hỏng không được đưa vào lịch sử.

- [ ] **Bước 3.4: cắt theo số call còn lại.** Thay phần `stats['calls']+len(calls)>32` ở dòng 1206. Tính `requested` từ response gốc, rồi `calls=calls[:32-stats['calls']]`. Nếu chạy ít hơn số yêu cầu, thêm sau các tool result: `Harness đã chạy {n}/{m} call đầu. Gọi lại phần còn thiếu nếu cần.` Message assistant chỉ chứa các call được chạy.

- [ ] **Bước 3.5: lý do cho INVALID_FINAL.** Thêm `InvalidFinal(Fail)` **[mới]** với `reason` là mã cố định và `message` gửi model:

| `reason` | Gợi ý gửi model |
|---|---|
| `SIZE` | Final rỗng hoặc vượt N byte |
| `TOOL_ECHO` | Final chứa JSON gọi tool |
| `SECTIONS` | Liệt kê heading còn thiếu |
| `NOT_DIFF` | Phải bắt đầu bằng `diff --git` và có hunk |
| `EVIDENCE` | Chưa đọc file nào, hãy gọi `read` trước |

`InvalidDiff` giữ nguyên. Event `invalid_final` chỉ ghi `reason` và số byte.

- [ ] **Bước 3.6: sửa final có ngữ cảnh.** Thay khối 1186–1197:

```python
if e.code!='INVALID_FINAL' or text==rejected or final_repairs>=FINAL_REPAIRS: raise
final_repairs+=1
rejected=text
reply=dict(role='assistant',content=text)
try:
    check_text(text,key)                     # request() has no diff documentation exemption
    if text.strip() and len(enc(body))+len(enc(reply))<POST_LIMIT-8192: messages.append(reply)
except SensitiveData: pass
messages.append(dict(role='user',content=fix_prompt(e,mode)))
```

`fix_prompt(e,mode)` **[mới]** ghép `e.message` với câu đóng: `implement` giữ nguyên câu yêu cầu xuất lại diff ở dòng 1194, mode khác dùng `FIX_PROMPT`.

Nhánh `except` không bỏ qua kiểm tra an toàn. `valid_final` đã chạy `check_text` và mọi `SensitiveData` từ đó vẫn dừng phiên. Nhánh này chỉ bỏ bài cũ khỏi lịch sử khi diff hợp lệ nhờ ngoại lệ tài liệu.

- [ ] **Bước 3.7: tách lượt sửa khỏi lượt tool.** `for turn in range(1,17+RESERVE_TURNS)` với `RESERVE_TURNS=5`. `forced` bật khi `turn>=16`. Khi `forced`, tool call vẫn trả `LIMIT` cho tới phase 5.

- [ ] **Bước 3.8: chẩn đoán.** `shape(response)` **[mới]** chỉ trả giá trị thuộc tập đóng hoặc số đếm: `finish` (`stop`, `tool_calls`, `length`, `other`), kiểu và số byte của `content`, số call, số byte arguments lớn nhất, số ID trùng.

Thêm cờ `--debug-raw`, mặc định tắt. Khi bật, response đầu tiên bị loại được ghi vào `<output>.raw.json`, mode 0600, `O_EXCL`, cùng `dirfd`. Chỉ ghi khi `check_values(response,key)` và `check_text` trên bản serialize đều qua. Nếu bị chặn, log ghi `raw='BLOCKED'`. `output_dir` dòng 483 phải kiểm tra thêm tên này.

- [ ] **Bước 3.9: cập nhật test cũ.**

| Test | Đổi |
|---|---|
| `test_protocol_gate.test_invalid_envelope_before_execution` | Tách nhóm: sai model dừng ngay. Shape sai dừng sau 3 lần. ID, 5 call và args dài được chuẩn hóa |
| `test_protocol_gate.test_turn_and_call_limits` | Ca 31+2 chạy 1 call rồi buộc final |
| `test_neon_sessions.test_protocol_diagnostics_do_not_echo_model_data` | Kiểm tra `normalized`, giữ kiểm tra không echo |
| `test_round2.test_malformed_envelopes_fail_before_batch` | Bỏ ca 5 call và `bad id`, thêm ca 33 call. Giữ `assertFalse(seen)` |
| `test_session.test_duplicate_id` | Hai call có ID khác nhau |

`test_protocol_gate.test_repair_and_stall` và `DiffRepair` gửi lại cùng một final sai, nên vẫn dừng ở 3 POST nhờ `text==rejected`.

- [ ] **Bước 3.10: test final mới.** Ca sai lần 1, sai khác ở lần 2, đúng lần 3 thì `DONE`. Ca final sai ở lượt 16 của cả hai mode vẫn được sửa. Ca final chưa đọc file nhận gợi ý `EVIDENCE` (lượt 1 của neon-high5).
- [ ] **Bước 3.11:** gate, commit `fix: normalize tool batches and bound protocol repair`.

**Nghiệm thu:** mỗi dòng ở bảng 2.3 có ít nhất một test. Log không chứa văn bản model. Số POST luôn bị chặn trên.
**Rủi ro:** tốn quota hơn khi model hỏng liên tục, tối đa 4 POST sửa. Model có thể bỏ quên call bị cắt, nên phải có thông báo `n/m`.
**Rollback:** revert commit. Phase 1 và 2 không phụ thuộc phase này.

---

### Phase 4: mode, contract và giới hạn

**Sửa:** `parse_args` (92), `read_spec` (432, 445), khối SYSTEM (860–887), `valid_final` (1020), `run_session` (1074, 1149–1170), `main`/`_main` (1286, 1293). **Test mới:** `tests/test_modes.py`.

- [ ] **Bước 4.1: test đỏ** trong `tests/test_modes.py`, kế thừa `Offline`:

```python
from offline import Offline, FINAL, batch, choice, h, tool

ARTICLE = choice(text='Helium giúp bạn viết nhanh hơn.\n\nThử ngay hôm nay.')
REVIEW = choice(text='## Kết luận\nChưa đạt.\n## Phát hiện\n```json\n{"name": "a"}\n```\n')

def spec(contract, text='task'):
    return '<!-- harness-contract\n' + h.enc(contract).decode() + '\n-->\n' + text

class Modes(Offline):
    def test_content_returns_article_without_plan_sections(self):     # Helium
        self.observe([ARTICLE], 'DONE', 1, mode='content')
        self.assertNotIn('kế hoạch', self.bodies[0]['messages'][0]['content'])

    def test_review_accepts_json_examples(self):                      # Neon SDR-15
        self.observe([batch(tool()), REVIEW], 'DONE', 2, mode='review')

    def test_contract_sections_drive_validation(self):
        self.spec.write_text(spec({'mode': 'review', 'sections': ['Kết luận', 'Phát hiện']}))
        self.observe([batch(tool()), choice(text='## Kết luận\nx'), REVIEW], 'DONE', 3)
        self.assertIn('Phát hiện', self.bodies[-1]['messages'][-1]['content'])

    def test_bad_contract_fails_before_http(self):
        for bad in ({'mode': 'other'}, {'extra': 1}, {'sections': []}, {'max_bytes': 10**9},
                    {'mode': 'implement', 'sections': ['x']}, {'mode': 'implement', 'evidence': False}):
            with self.subTest(bad=bad):
                self.spec.write_text(spec(bad))
                self.observe([], 'SPEC_INVALID', 0, catalog=[])
        self.spec.write_text(spec({'mode': 'review'}))
        self.observe([], 'SPEC_INVALID', 0, catalog=[], mode='plan')

    def test_default_is_still_plan(self):
        self.observe([batch(tool()), ARTICLE, choice(text=FINAL)], 'DONE', 3)
```

- [ ] **Bước 4.2: bảng mode.**

```python
class Mode(typing.NamedTuple):
    system: str
    turns: int
    calls: int
    seconds: int
    spec_bytes: int
    final_bytes: int
    deep_seconds: int
    output_seconds: int
    evidence: bool

MODES={
 'plan':     Mode(SYSTEM,          16,32, 900,32768,49152,240,180,True),
 'implement':Mode(SYSTEM_IMPLEMENT,16,32,1500,49152,98304,480,240,True),
 'review':   Mode(SYSTEM_REVIEW,   16,32, 900,65536,49152,240,180,True),
 'content':  Mode(SYSTEM_CONTENT,  12,24, 600,32768,65536,240,180,False)}
MAX_SPEC=max(m.spec_bytes for m in MODES.values())
MAX_SECONDS=max(m.seconds for m in MODES.values())
```

- [ ] **Bước 4.3: prompt.** Tách phần dùng chung thành `TOOL_GUIDE` và `SAFETY`. Nội dung `SYSTEM` và `SYSTEM_IMPLEMENT` không đổi ngoài câu đã thêm ở phase 1. Phần riêng:

```python
REVIEW_TASK=('Bạn là người REVIEW theo nhiệm vụ trong SPEC. Đọc code liên quan trước khi kết luận. '
             'Mỗi phát hiện nêu file, dòng, tác động và cách sửa. Phân biệt điều đã xác minh với suy đoán. '
             'Trả đúng định dạng SPEC yêu cầu, không viết kế hoạch triển khai. ')
CONTENT_TASK=('Bạn là người VIẾT NỘI DUNG theo nhiệm vụ trong SPEC. Trả lời cuối là chính bài viết hoàn chỉnh, '
              'không kế hoạch, không giải thích cách làm. Theo ngôn ngữ, giọng và định dạng SPEC yêu cầu. '
              'Chỉ dùng tool khi SPEC cần dữ liệu từ dự án. Không bịa số liệu. ')
```

- [ ] **Bước 4.4: contract.**

```python
CONTRACT=re.compile(r'<!-- harness-contract\n(.{2,4096}?)\n-->\n',re.S)

def read_contract(spec,cli_mode=None):
    match=CONTRACT.match(spec)
    if not match:
        if spec.startswith('<!-- harness-contract'): raise Fail('SPEC_INVALID',2)
        return cli_mode or 'plan',{},spec
    try: c=decode(match[1])
    except Fail as e:
        if e.code!='BAD_JSON': raise
        raise Fail('SPEC_INVALID',2) from None
    ok=isinstance(c,dict) and not set(c)-{'mode','sections','max_bytes','evidence'}
    mode=(c.get('mode') or cli_mode or 'plan') if ok else None
    ok=ok and isinstance(mode,str) and mode in MODES and cli_mode in (None,mode)
    if ok and 'sections' in c:
        s=c['sections']
        ok=(mode!='implement' and isinstance(s,list) and 1<=len(s)<=12
            and all(isinstance(x,str) and x.strip() and len(x)<=80 and '\n' not in x for x in s))
    if ok and 'max_bytes' in c:
        ok=type(c['max_bytes']) is int and 1024<=c['max_bytes']<=MODES[mode].final_bytes
    if ok and 'evidence' in c:
        ok=type(c['evidence']) is bool and (c['evidence'] or mode!='implement')
    if not ok: raise Fail('SPEC_INVALID',2)
    return mode,c,spec[match.end():]
```

Phase 5 thêm `tools` và `context` vào tập khóa.

- [ ] **Bước 4.5: nối vào luồng chạy.**
  - `parse_args`: `--mode` nhận `tuple(MODES)`, mặc định `None` để phân biệt "không truyền" với "chọn plan". Khối `MODES` phải nằm trước lần gọi, không cần trước định nghĩa hàm.
  - `read_spec`: trần đọc là `MAX_SPEC`. Sau `read_contract`, kiểm tra lại với `limits.spec_bytes`.
  - `run_session`: `getattr(args,'mode',None)`, rồi `deadline=min(deadline,start+limits.seconds)` ngay sau khi có mode.
  - `main` và `_main`: thay 900 bằng `MAX_SECONDS`. Đây chỉ là alarm ngoài cùng.
  - Dòng 1159–1169: dùng `limits.deep_seconds` hoặc `limits.output_seconds` khi đã có bằng chứng hoặc mode không cần bằng chứng. Còn lại dùng `TURN_SECONDS`.
  - `request_json` dòng 141 giữ nguyên, vì 480 vẫn là mức lớn nhất.
  - `SESSION_BYTES=2097152`.

- [ ] **Bước 4.6: `valid_final`.** Giữ chữ ký cũ, thêm `contract=None`.
  - `plan` không có `sections`: giữ nguyên luật ≥5 phần, ba nhãn và regex dòng 1029.
  - Có `sections`: mỗi mục phải xuất hiện trong một heading `#`–`######` có nội dung. So sánh sau NFC và casefold.
  - `review` và `content` chỉ loại echo tool rõ ràng:

```python
TOOL_ECHO=re.compile(r'<\|(?:im_start|tool_call|function_call)\|>|\A\s*(?:```\w*\s*)?\{\s*"(?:tool_calls|name|arguments)"\s*:')
```

- [ ] **Bước 4.7: cập nhật test cũ.**

| Test | Đổi |
|---|---|
| `test_protocol_gate.test_bytes_at_limits` | Biên spec 32768, biên final 49152 |
| `test_protocol_gate.test_real_aggregate_ceiling`, `test_production_budget_edges`, `offline.py:235` | Dùng `h.SESSION_BYTES`, dựng đủ lượt để chạm trần mới |
| `test_implement.test_only_implement_with_evidence_gets_longer_turn` | Plan có bằng chứng: 240 |
| `test_implement.test_session_deadline_clips_diff_turn` | Trần 1500, tính lại dãy timeout |

- [ ] **Bước 4.8:** README: bảng mode, contract, ví dụ content và review. Gate, commit `feat: add review and content modes with spec contracts`.

**Nghiệm thu:** chạy lại spec Helium và spec Neon SDR-15 v2 thật khi owner cho phép. Helium trả bài viết, Neon không INVALID_FINAL. Lệnh CLI cũ cho cùng kết quả trên fixture.
**Rủi ro:** `review` mặc định không kiểm tra cấu trúc nên có thể nhận bài yếu. Dùng `sections` khi cần chặt. Script bên ngoài đang dựa vào trần 900 s cho implement phải nâng timeout.
**Rollback:** revert commit. Spec có contract sẽ được bản cũ coi là văn bản thường, không hỏng.

---

### Phase 5: fallback đóng gói ngữ cảnh

**Sửa:** `request_json` (151–155), `run_session`, `read_contract`. **Test mới:** `tests/test_fallback.py`.

- [ ] **Bước 5.1: test đỏ** trong `tests/test_fallback.py`:

| Ca | Kỳ vọng |
|---|---|
| Đọc `a.txt`, 3 response sai shape, `GOOD` | DONE. POST cuối không có `tools`, có nội dung `a.txt`, `end.fallback=='PROTOCOL'` |
| Đọc file, HTTP 502, `GOOD` | DONE, 502 không được gửi lại nguyên trạng |
| Đọc file, 5 lần `UNKNOWN_TOOL`, `GOOD` | DONE, `fallback=='TOOL_ERRORS'` |
| 16 lượt đều gọi tool, rồi `GOOD` | DONE ở POST 17, `fallback=='LIMIT'` |
| 502 trước khi đọc được gì, mode plan | `HTTP_ERROR`, 1 POST |
| Fallback xong lại trả tool call | Lỗi gốc, không fallback lần hai |
| Model lặp lại session key sau khi đọc | `SENSITIVE_DATA`, không fallback |
| Còn dưới 60 s | Lỗi gốc |
| `tools:"none"` + `context:["a.txt"]` | 1 POST, không có `tools` |
| `context` trỏ tới file chứa secret | `SPEC_INVALID`, 0 POST, sentinel không lọt |

- [ ] **Bước 5.2: giữ bằng chứng.** Sau khi call thành công của `read`, `git_diff`, `grep` có `data`, thêm `enc(dict(tool=name,args=a,result=result)).decode()` vào `gathered`. Dùng `result` trả về từ `append_result`, tức dữ liệu đã qua gate.

- [ ] **Bước 5.3: đóng gói.**

```python
PACK_NOTE='Tool không còn dùng được. Trả lời cuối ngay từ SPEC và BẰNG CHỨNG, nêu rõ phần chưa đọc được. '

def pack_evidence(items,room):
    """Newest first when space runs out, original order in the prompt."""
    kept=[]
    for item in reversed(items):
        size=len(enc(item))+1
        if size>room: continue
        room-=size
        kept.append(item)
    return list(reversed(kept))
```

`room` bằng `POST_LIMIT-8192` trừ kích thước body mới khi chưa có bằng chứng.

- [ ] **Bước 5.4: một điểm quyết định.** Bọc khối `with absolute_alarm(end)` của mỗi lượt:

```python
FALLBACK=('PROTOCOL','TOOL_ERRORS','STALLED','LIMIT','CONTEXT_LIMIT')

def fall_back(e):
    nonlocal packed
    usable=e.code in FALLBACK or getattr(e,'status',None)==502
    if isinstance(e,ProtocolError) and e.detail in UNREPAIRABLE: usable=False
    if (not usable or packed or 'tools' not in body or need_evidence and not evidence
        or deadline-time.monotonic()<60): return False
    packed=True
    stats['fallback']=e.code
    body.pop('tools');body.pop('tool_choice')
    messages[:]=[dict(role='system',content=no_tool_system(mode)),
                 dict(role='user',content='SPEC:\n'+spec_text)]
    kept=pack_evidence(gathered,POST_LIMIT-8192-len(enc(body)))
    messages.append(dict(role='user',content=PACK_NOTE+'BẰNG CHỨNG:\n'+'\n'.join(kept)))
    event('fallback',reason=e.code,packed=len(kept),dropped=len(gathered)-len(kept))
    return True

try:
    with absolute_alarm(end): ...
except Fail as e:
    if not fall_back(e): raise
```

`body['messages']` và `messages` là cùng một list nên phải gán lát cắt `messages[:]`. `stats.update` ở đầu phiên thêm `fallback=None`. Khi `packed`, bỏ qua bước thêm `FINAL_PROMPT` và mọi tool call trả `LIMIT`.

`no_tool_system(mode)` **[mới]** ghép phần nhiệm vụ của mode với `SAFETY`, không có `TOOL_GUIDE` và không yêu cầu gọi `read`.

- [ ] **Bước 5.5: HTTP 502.** `Fail` thêm thuộc tính `status`, `request_json` gán khi tạo lỗi dòng 155. Mã ngoài vẫn là `HTTP_ERROR` nên `test_http_routes_retries_and_audit` không đổi.

- [ ] **Bước 5.6: `context` và `tools`.** `read_contract` nhận thêm hai khóa. `context` gồm 1–16 path, mỗi path qua `check_path(file=True)` rồi `read_text(root,path,check_source)`. Lỗi thì `SPEC_INVALID` và log số thứ tự của path, không log tên. File vượt chỗ trống cũng là `SPEC_INVALID`, không cắt âm thầm. Nội dung vào `gathered` và đặt `evidence=True`. `tools:"none"` dùng cùng đường gửi với `packed`.

- [ ] **Bước 5.7:** `offline.py:234` chỉ so danh sách tool khi `'tools' in body`. `test_turn_and_call_limits` và `test_context_reservation` thêm lượt fallback.
- [ ] **Bước 5.8:** README và gate, commit `feat: pack gathered context when the tool loop fails`.

**Nghiệm thu:** mười ca trên qua. Mỗi phiên fallback tối đa một lần. `end.fallback` phân biệt được kết quả đầy đủ với kết quả rút gọn.
**Rủi ro:** kết quả sau fallback có thể thiếu bằng chứng mà exit code vẫn là 0. Người điều phối phải kiểm tra `end.fallback` trước khi dùng kết quả cho review quan trọng.
**Rollback:** revert commit, hoặc tạm đặt `FALLBACK=()` và bỏ điều kiện 502.

---

## 4. Ma trận hồi quy

| Sự cố | Test | File | Phase |
|---|---|---|---:|
| Implement trả Markdown | `NOT_DIFF` được sửa một lần rồi DONE | `test_implement.py` | 3 |
| Content trả kế hoạch | `test_content_returns_article_without_plan_sections` | `test_modes.py` | 4 |
| Review INVALID_FINAL | `test_review_accepts_json_examples`, `test_contract_sections_drive_validation` | `test_modes.py` | 4 |
| Quá 4 call | `test_large_batch_is_clipped_and_reported` | `test_neon_sessions.py` | 3 |
| Mixed content, ID trùng, args dài | `test_recoverable_envelopes` | `test_neon_sessions.py` | 3 |
| PROTOCOL chết ngay | `test_protocol_repair_is_bounded` | `test_neon_sessions.py` | 3 |
| Tool-loop hỏng 3 lượt | Ca 502 và ca 3 response sai | `test_fallback.py` | 5 |
| 2 DENIED giết phiên | `test_denied_files_do_not_kill_session`, `test_same_denied_file_counts_once` | `test_neon_sessions.py` | 1 |
| `audit.rs` bị chặn | `test_key_references_pass_in_every_layer` | `test_rust_excerpts.py` | 2 |
| Nới gate quá tay | `test_key_reference_near_misses_stay_blocked` | `test_rust_excerpts.py` | 2 |
| Secret tách dòng | `test_split_secrets_are_joined` | `test_rust_excerpts.py` | 2 |
| Không sửa được final ở lượt 16 | Ca ở bước 3.10 | `test_protocol_gate.py` | 3 |
| Log thiếu chẩn đoán | `shape()` và `--debug-raw`, cả ca `BLOCKED` | `test_t41.py` | 3 |

## 5. Giả định

1. Sự cố Loreveil đi qua geminiweb2api và gặp HTTP 502. Tôi không có log của lần đó. Nếu nó chạy ngoài harness thì phase 5 không chữa được.
2. Không tìm thấy log của lần Helium trả kế hoạch và lần Neon SDR-15 v2. Nguyên nhân được suy từ code và mô tả của bạn. `helium-bai1b` là một phiên khác hoặc lần chạy lại.
3. Dịch vụ ở port 18630 chạy cùng phiên bản với checkout `~/gemini-web2api` (9967d36).
4. Chưa đọc `audit.rs` thật. Ba dạng `key` được lấy từ mô tả của bạn.
5. Ước lượng diff có thể lệch khoảng 30%. Phần chưa chạy thử gồm toàn bộ code của phase 1, 3, 4, 5.

## 6. Quyết định cần owner chốt

- **Q1. Có giảm tiếp tỷ lệ chặn 41% không?** Trong 1.225 file bị chặn vì LABEL ở một lần đo 3.494 file, 913 file không có giá trị nào nằm trong dấu nháy. Có thể cho qua biểu thức không nháy trong file code, nhưng comment kiểu `# password: hunter2` sẽ lọt. **Đề xuất: chưa làm.** Thu `denied_rule` từ phase 1 trước rồi quyết định bằng số liệu.
- **Q2. Có đổi exit code khi dùng fallback không?** **Đề xuất: giữ 0** để không phá script hiện có, và đọc `end.fallback`.
- **Q3. Có cần `--debug-raw` không?** `shape()` có thể đã đủ chẩn đoán. Cờ này ghi nội dung model ra đĩa dù đã lọc. **Đề xuất: làm, mặc định tắt.** Bỏ nó giảm khoảng 25 dòng.

## 7. Ngoài phạm vi

- Tách `harness.py` thành nhiều module.
- Sửa bridge.
- Thay trần quét của `Scan` hoặc trả kết quả grep một phần khi SCAN_LIMIT.
- Chạy nhiều model hoặc thêm tool ghi.
