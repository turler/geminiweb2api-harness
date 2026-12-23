# Spec — Harness agent đọc worktree qua geminiweb2api

Ngày: 2026-12-23. Owner chốt: giao Astra viết plan ngay (main chat 17:48 +07).
Pipeline: Muse viết spec này, Astra (Codex CLI wiink, gpt-6.3-astra) viết plan.
Plan xong trình owner; chưa triển khai, chưa review tự động (rule 2026-12-16).

## Bối cảnh đã xác minh

- geminiweb2api trên wiink WSL (`~/gemini-web2api`, service port 18630) là cầu
  OpenAI-compatible tới Gemini web: chat, tool calling, web search, upload ảnh.
  Không có filesystem access, không đính kèm file; bản thân nó chỉ trả về yêu
  cầu gọi tool, không tự thực thi.
- Effort đã pass đo thật 2026-12-23 (216 lượt): `reasoning_effort` ăn sẵn,
  nhãn upstream `Helium/Neon High|Medium` đúng tầng, giữ nguyên `inner[49]=40`
  (bỏ là bị hạ Flash-Lite 72/72). Không sửa payload.
- Tool calling đã dùng thật: flami entry/GT 6/6 wake ra tool call hợp lệ
  (2026-12-16); Loreveil `search_lore` đúng format (2026-12-15).
- Hiện Neon review là đóng gói diff + ngữ cảnh gửi một lượt; Neon không tự
  đọc worktree. Mục tiêu harness: biến Neon/Helium thành agent tự khám phá
  worktree trên wiink để viết plan (và sau này review) như Astra.

## Quyết định owner đã chốt trong thảo luận 2026-12-23 (chat Loreveil)

1. Native qua geminiweb2api, KHÔNG qua MCP: harness chạy ngay trên wiink,
   tool đọc file trực tiếp trong worktree, ít lớp, kiểm soát giới hạn thư mục
   và log dễ. MCP Loreveil là để AI ngoài đọc tác phẩm, không liên quan.
2. Không stream file: tool trả theo đoạn có giới hạn (tối đa vài trăm dòng
   kèm số dòng), model cần thêm thì gọi tiếp đoạn sau.
3. Bản tối thiểu vài trăm dòng; phần tốn công là kiểm chứng chất lượng,
   không phải code. Làm nhỏ rồi đo trên task plan thật, không dựng hệ lớn trước.

## Yêu cầu chức năng cho plan

- Vòng lặp agent: gọi model (OpenAI-compatible, tool_calls) -> thực thi tool
  -> trả kết quả -> lặp tới khi model ra output cuối hoặc chạm giới hạn.
- Tool chỉ đọc, tối thiểu: liệt kê file/thư mục, đọc file theo đoạn,
  tìm kiếm text (grep), xem git status/diff/log. Không tool ghi, không shell
  tự do trong bản đầu.
- Khóa đường dẫn trong worktree được giao: chặn `..`, symlink thoát ra ngoài,
  file secret (`.env`, key, cookie, config chứa credential) theo denylist.
- Giới hạn: số vòng tối đa, độ dài kết quả mỗi tool, tổng ngữ cảnh, timeout
  mỗi lượt và toàn phiên; xử lý model kẹt, lặp vô hạn, gọi tool sai/tham số sai.
- Chọn model + effort theo task (everyday-help Helium / deeper-analysis Neon,
  effort none/low/medium/high) qua tham số CLI.
- Log từng lượt: tool, tham số, độ dài kết quả, thời gian, nhãn upstream nếu
  lấy được; không log secret.
- Đầu vào: spec/task + đường dẫn worktree; đầu ra: file plan markdown.
- Chạy trên wiink WSL, cạnh geminiweb2api; API key đọc từ config hiện hữu,
  không in ra, không copy sang máy khác.

## Kiểm chứng bắt buộc trong plan

- Đo trên một task plan thật đang chờ (không synthetic): so plan harness-Neon
  với plan Astra cùng spec về độ phủ, lỗi bịa file/hàm, thời gian, số vòng.
- Ca an toàn: model thử đọc ngoài worktree, đọc file secret, gọi tool không
  tồn tại, vòng lặp không kết thúc — harness phải chặn/dừng sạch.
- Tiêu chí pass/fail định lượng trước khi dùng thay Astra cho plan thật.

## Ngoài phạm vi bản đầu

- Tool ghi/sửa code, chạy test, shell tự do.
- MCP server, đa model song song, giao diện web.
- Thay đổi geminiweb2api payload/effort (đã pass, giữ nguyên).
- Merge/deploy bất cứ thứ gì; plan xong chờ owner duyệt mới triển khai.
