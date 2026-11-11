# Bài giảng: Memory, Context Engineering và Prompt Caching

**Tài liệu gốc:** *Memory, Context Engineering & Prompt Caching* - MSc. Ngô Ngọc Đăng Khoa.

Bài giảng triển khai phần kiến thức theo mạch nguyên nhân - cơ chế - thiết kế - kiểm chứng. Các ví dụ bổ sung giúp giải thích nguyên lý; không gồm challenge, bài tập hay mục đối chiếu slide. Giá model trong các phép tính là **dữ liệu mô phỏng của tài liệu**, không phải bảng giá dịch vụ thực tế.

## Mục lục

1. Ba vấn đề của agent làm việc dài hạn
2. Nền tảng: LLM stateless, agent stateful
3. Phân biệt state, history, memory và context
4. Persistent memory: Lưu điều gì và tổ chức ra sao?
5. Vòng đời memory và xử lý thông tin lỗi thời
6. Chọn kiến trúc lưu trữ và curation
7. Context window và hiện tượng phình context
8. Compaction: Tạo checkpoint để tiếp tục đúng việc
9. Thiết kế pipeline compaction
10. Code Mode: Xử lý dữ liệu trung gian bằng chương trình
11. Kết hợp memory, compaction và Code Mode
12. Prompt caching và KV cache
13. Thiết kế prefix để tái sử dụng cache
14. Warm cache, cold cache, TTL và keep-alive
15. Compaction tương tác với cache như thế nào?
16. Tính chi phí và lựa chọn model
17. Expected savings: Khi nào giữ cache có lợi?
18. Thiết kế bộ điều phối và những điểm dễ nhầm

---

## 1. Ba vấn đề của agent làm việc dài hạn

Hãy xét một agent hỗ trợ phát triển phần mềm trong nhiều ngày:

- **Ngày 1:** Người dùng và agent thống nhất dùng PostgreSQL, TypeScript và một số quy ước API.
- **Ngày 2:** Agent sửa authentication. Nó thử ba phương pháp, hai phương pháp không giải quyết được lỗi.
- **Ngày 3:** Người dùng mở một session mới và yêu cầu tiếp tục. Trong quá trình trước đó, agent đã đọc hàng trăm file và rất nhiều log.

Nếu không có cơ chế phù hợp, ba vấn đề xuất hiện.

**Thứ nhất, agent quên điều đã thống nhất.** Nó có thể đề xuất một database khác, thay đổi API hoặc thử lại đúng phương pháp đã thất bại.

**Thứ hai, giữ lại tất cả khiến context ngày càng lớn.** Một log test hàng nghìn dòng có thể hữu ích lúc vừa chạy, nhưng sau khi xác định lỗi thì phần lớn không còn cần thiết cho bước kế tiếp.

**Thứ ba, gửi lại lịch sử qua nhiều lần gọi làm chi phí xử lý tăng.** Ngay cả những phần không đổi như system instructions, tool definitions và đoạn lịch sử cũ cũng được đưa vào nhiều request.

Ba câu hỏi thiết kế tương ứng là:

| Vấn đề | Câu hỏi | Nhóm giải pháp |
|---|---|---|
| **Remember** | Điều gì phải còn khi sang session mới? | Persistent memory |
| **Manage** | Sau hàng trăm tool call, context nên chứa gì? | Context engineering, compaction, Code Mode |
| **Reuse** | Phần tính toán nào có thể dùng lại qua nhiều lần gọi? | Prompt caching và lựa chọn model có xét cache |

Ba nhóm này liên quan nhưng giải quyết những việc khác nhau. Lưu được memory không tự làm context nhỏ. Nén được context không tự làm cache có lợi. Cache tốt cũng không giúp agent nhớ một dữ kiện đã bị bỏ khỏi request.

## 2. Nền tảng: LLM stateless, agent stateful

### 2.1. Một lần gọi model nhìn thấy gì?

Ở mức suy luận cơ bản, model xử lý **dữ liệu được cung cấp cho lần gọi hiện tại**. Nó không tự biết rằng hôm qua người dùng đã chọn PostgreSQL, trừ khi thông tin đó được đưa lại vào đầu vào hoặc được một lớp hệ thống cung cấp.

Một API hay sản phẩm có thể quản lý conversation hoặc memory phía máy chủ. Khi đó, chính lớp dịch vụ đang giữ và bổ sung trạng thái; không phải mỗi lần suy luận của model tự có một ký ức độc lập ngoài đầu vào.

Cách nhìn này giúp phân công đúng trách nhiệm:

> Model sử dụng context; harness quyết định lưu gì, lấy gì và dựng context ra sao.

### 2.2. Agent loop và agent harness

**Agent loop** là vòng điều phối: model đề xuất hành động, hệ thống gọi tool, nhận kết quả rồi quyết định tiếp tục hay dừng.

**Agent harness** là hệ thống vận hành xung quanh lõi đó. Với chủ đề của bài này, nó có thể gồm:

- Kho state và memory.
- Bộ dựng context cho từng request.
- Cơ chế compaction.
- Runtime thực thi code và công cụ.
- Chính sách cache và lựa chọn model.
- Cơ chế kiểm quyền, thời gian và tài nguyên.

Agent có tính **stateful** nhờ các thành phần này. Khả năng tiếp tục một công việc qua nhiều ngày là kết quả của thiết kế lưu trữ và truy xuất, không chỉ của một prompt bảo model “hãy nhớ”.

## 3. Phân biệt state, history, memory và context

Bốn khái niệm thường bị gọi chung là “bộ nhớ”, nhưng có vai trò khác nhau:

| Thành phần | Trả lời câu hỏi | Ví dụ |
|---|---|---|
| **State** | Công việc đang ở trạng thái nào? | `current_step = run_tests`, đã sửa handler nhưng test vẫn fail |
| **History** | Đã có những tương tác gì? | User messages, tool calls, tool results, câu trả lời của agent |
| **Memory** | Điều gì cần giữ để sử dụng lại? | Dự án dùng PostgreSQL; API phải tương thích ngược |
| **Context** | Model được thấy gì trong lần gọi này? | Instructions, memory được chọn, nhiệm vụ, history và kết quả liên quan |

### 3.1. Tại sao không dùng history làm mọi thứ?

History lưu tiến trình theo thời gian. Một transcript dài có thể chứa thông tin đúng, sai, giả thuyết tạm thời, log trùng và quyết định đã bị thay thế.

Memory phải chọn lọc và diễn giải các thông tin đó. Ví dụ:

```text
History:
- Agent nghi lỗi do thời hạn token quá ngắn.
- Đã thử tăng TTL.
- Test vẫn thất bại.
- Sau đó phát hiện lỗi xảy ra khi hai request refresh đồng thời.
```

Một memory hoặc checkpoint hữu ích là:

```text
Đã loại hướng tăng TTL trong điều kiện kiểm tra hiện tại.
Lỗi đang điều tra liên quan concurrent refresh.
Bước tiếp theo: kiểm tra cơ chế khóa.
```

Không cần lặp lại toàn bộ cuộc hội thoại để biết nên làm gì tiếp.

### 3.2. Memory được lưu chưa chắc đã được dùng

Một file `memory/auth.md` có thể nằm trên ổ đĩa nhưng không xuất hiện trong context. Để model sử dụng, cần hai bước:

1. **Retrieval:** Xác định và đọc phần memory liên quan.
2. **Injection:** Đưa nội dung được chọn vào request model.

Vì vậy, kiểm tra “file có tồn tại” chưa chứng minh memory hoạt động. Cần quan sát **memory nào thực sự được đưa vào context và nó có đúng phiên bản không**.

### 3.3. Ba nhóm thông tin cần phân biệt

**Session memory** phục vụ công việc đang diễn ra: mục tiêu, tiến độ, lỗi chưa xử lý và bước tiếp theo.

**Persistent memory** được giữ qua session: sở thích của người dùng, quy ước dự án, quyết định thiết kế và bài học có khả năng dùng lại.

**Instructions và policies** là hướng dẫn, ràng buộc có phạm vi và độ ưu tiên riêng. Chúng không nên bị trộn lẫn với mọi ghi chú mà agent suy ra từ hội thoại.

Ví dụ “agent nghĩ rằng được phép thay đổi API” chỉ là một nhận định; nó không tự ghi đè ràng buộc của người dùng “phải giữ API tương thích ngược”. Một memory phải được sử dụng theo đúng nguồn, phạm vi và mức thẩm quyền của nó.

## 4. Persistent memory: Lưu điều gì và tổ chức ra sao?

### 4.1. Lưu điều hữu ích cho tương lai

Một thông tin đáng lưu thường có các đặc điểm:

- Có khả năng còn hữu ích sau lần tương tác hiện tại.
- Gắn với người dùng, dự án hoặc công việc xác định.
- Có nguồn đủ rõ để phân biệt quyết định với phỏng đoán.
- Có thể thay đổi hoặc thu hồi khi không còn đúng.

Ví dụ nên cân nhắc giữ:

```text
Dự án dùng PostgreSQL và TypeScript.
API công khai phải tương thích ngược.
Quyết định mới: chuyển authentication từ JWT sang session cookie.
```

Ngược lại, hàng nghìn dòng log của một lần test không mặc nhiên là persistent memory. Chúng có thể được lưu làm bằng chứng, trong khi memory chỉ giữ kết luận và đường dẫn tới log.

### 4.2. Phân vai giữa file quy ước và file memory

Tài liệu đưa ra mô hình như sau:

| File minh họa | Vai trò |
|---|---|
| `project/AGENTS.md` | Quy ước làm việc của dự án |
| File hướng dẫn cấp user | Hướng dẫn áp dụng theo người dùng |
| `MEMORY.md` | Index ngắn về những chủ đề cần nhớ |
| `memory/auth.md` | Chi tiết authentication |
| `memory/preferences.md` | Sở thích hoặc quy ước lập trình liên quan |

Các đường dẫn và cơ chế tự động đọc phụ thuộc công cụ/harness. Tên file đơn thuần không bảo đảm model sẽ tự đọc nó.

### 4.3. Index và topic files

**Index** là bản chỉ dẫn ngắn. **Topic file** là file chi tiết theo chủ đề.

Ví dụ index:

```markdown
# Memory index

- Authentication: memory/auth.md
  Hiện dùng session cookie. Đọc khi sửa login, logout hoặc refresh.
- Quy ước lập trình: memory/preferences.md
  Đọc khi thêm hoặc chỉnh TypeScript code.
```

Khi agent sửa authentication, harness hoặc agent đọc index, chọn `memory/auth.md`, rồi nạp chi tiết cần thiết.

Ưu điểm là không phải đưa mọi chủ đề vào mọi request. Đây là **progressive disclosure**: biết tài liệu nào có ích trước, đọc nội dung chi tiết sau.

Nhưng index phải chính xác. Nếu index vẫn ghi “dùng JWT” còn topic file ghi “đã chuyển sang cookie”, agent có thể quyết định sai ngay trước khi đọc chi tiết. Cập nhật memory phải xét cả nội dung lẫn những chỗ đang tóm tắt hoặc tham chiếu nó.

### 4.4. Vì sao không nạp toàn bộ memory mỗi lượt?

Memory được tích lũy càng lâu càng lớn. Nếu mỗi request đều chứa toàn bộ memory, vấn đề context bloat quay lại dưới tên mới.

Mô hình hợp lý thường là:

- Giữ phần hướng dẫn bắt buộc và index thực sự cần thiết ở mức nhỏ.
- Truy xuất chủ đề liên quan đến nhiệm vụ.
- Nạp đoạn chi tiết vừa đủ, có nguồn và trạng thái.

Lưu trữ dài hạn có thể lớn; working context vẫn phải được chọn lọc.

## 5. Vòng đời memory và xử lý thông tin lỗi thời

### 5.1. Memory có vòng đời

Một hệ thống memory đầy đủ cần chính sách **ghi, đọc, sửa và quên**. Sơ đồ trong tài liệu có thể diễn giải thành chu trình:

1. **Observe:** Nhận thông tin mới từ người dùng, công cụ hoặc công việc.
2. **Decide:** Xác định có đáng giữ không và thuộc phạm vi nào.
3. **Write / store:** Ghi với nội dung và metadata phù hợp.
4. **Search / retrieve:** Tìm khi một nhiệm vụ cần thông tin đó.
5. **Use:** Đưa vào context và áp dụng.
6. **Update / forget / expire:** Sửa, thay thế, loại bỏ hoặc cho hết hiệu lực.

Lưu chỉ là một bước. Nếu thiếu cập nhật và quên, kho memory sẽ tích tụ cả thông tin đã sai.

### 5.2. Ví dụ JWT chuyển sang session cookie

Hai session có thông tin:

```text
Session 1: Authentication dùng JWT.
Session 2: Dự án đã quyết định chuyển sang session cookie.
```

Ba cách xử lý cho kết quả rất khác:

| Cách | Hệ quả |
|---|---|
| Giữ cả hai như quy định hiện hành | Agent không biết cái nào đang có hiệu lực |
| Xóa mọi dấu vết JWT | Mất lịch sử cần cho migration và giải thích thiết kế cũ |
| Ghi cookie là hiện hành, JWT đã bị thay thế, giữ nguồn và thời điểm | Biết cách làm hiện tại và vẫn tra được lịch sử |

Cách thứ ba phù hợp với tình huống này: **giải quyết xung đột bằng trạng thái và nguồn**, không chỉ nối thêm một dòng mới.

### 5.3. Một bản ghi minh họa

```json
{
  "topic": "authentication",
  "scope": "project:payment-service",
  "value": "session_cookie",
  "status": "active",
  "source": "Quyết định đã được xác nhận trong session mới",
  "supersedes": "auth-policy-jwt"
}
```

Đây là schema bổ sung để giải thích ý tưởng, không phải chuẩn bắt buộc của tài liệu. Có thể thêm thời điểm hiệu lực và định danh nguồn để kiểm chứng.

Thông tin “mới hơn” không phải lúc nào cũng có quyền cao hơn. Một giả thuyết mới của agent không tự thay thế quyết định đã được người dùng xác nhận. Cần xét **nguồn, phạm vi, tính xác nhận và thời điểm hiệu lực**.

### 5.4. Update, forget và expire khác nhau

- **Update:** Chỉnh một thông tin hoặc thay trạng thái, ví dụ đánh dấu quy ước cũ là superseded.
- **Forget:** Chủ động bỏ khỏi memory theo chính sách hoặc yêu cầu.
- **Expire:** Hết hiệu lực theo thời gian hoặc điều kiện.

Nếu dữ kiện chỉ được đánh dấu cũ nhưng retrieval vẫn luôn trả nó như hiện hành, hệ thống chưa giải quyết xong vấn đề. Chính sách đọc phải đi cùng chính sách ghi.

## 6. Chọn kiến trúc lưu trữ và curation

### 6.1. Các cách tổ chức

| Thiết kế | Điểm mạnh | Đánh đổi |
|---|---|---|
| Markdown / JSON | Dễ làm, dễ đọc và kiểm tra | Khi lớn, tìm kiếm và xử lý xung đột khó hơn |
| SQLite kèm metadata | Truy vấn, cập nhật và lọc rõ ràng | Cần schema, migration và quản lý dữ liệu |
| Vector retrieval | Tìm theo ngữ nghĩa | Cần embedding; có thể tìm nhầm đoạn gần nghĩa |
| Index + topic files | Nạp theo nhu cầu, dễ duyệt | Phải giữ index và file chi tiết đồng bộ |

Đây không phải những lựa chọn loại trừ nhau. Ví dụ dùng Markdown để con người dễ đọc, SQLite để quản lý metadata và tìm kiếm văn bản để truy xuất.

Vector search có thể giúp tìm bài học tương tự, nhưng không nên tự thay thế phép lọc chính xác theo project hoặc trạng thái hiện hành. Một memory về dự án khác có thể rất gần nghĩa mà vẫn không áp dụng được.

### 6.2. Memory curation là gì?

**Curation** là chọn lọc, tổ chức và duy trì chất lượng memory, thay vì lưu mọi thứ tự động rồi bỏ mặc.

Tài liệu nêu những mẫu có thể phối hợp:

- **Markdown instructions:** Bắt đầu từ hướng dẫn đọc được bằng con người.
- **Memory tools:** Agent gọi công cụ đọc, ghi hoặc tìm memory khi cần.
- **Progressive disclosure:** Đọc index trước, mở chi tiết sau.
- **File-system / searchable memory:** Tổ chức tài liệu và bổ sung khả năng tìm.
- **Out-of-band curation:** Một tiến trình tách khỏi lượt xử lý chính phân tích nhiều session để cập nhật memory.

Out-of-band curation có thể gộp ghi chú trùng hoặc nhận ra quy ước đã đổi. Nhưng kết quả vẫn cần bảo toàn nguồn và xử lý xung đột; một bản tổng hợp nghe hợp lý chưa đủ để tự biến thành quy tắc bắt buộc.

### 6.3. Ai ghi, khi nào đọc?

Hai quyết định khác nhau:

| Quyết định | Lựa chọn điển hình |
|---|---|
| **Ai ghi?** | Agent chủ động gọi tool, harness trích xuất, hoặc một tiến trình curation |
| **Khi nào đọc?** | Khi mở session, khi nhiệm vụ liên quan, hoặc kết hợp cả hai |

Nạp quy ước nền lúc mở session giúp khởi đầu đúng. Nạp chi tiết theo nhu cầu giúp tránh phình context. Khi ghi tự động, cần phân biệt điều đã xác nhận với suy luận tạm thời.

**Kiểm chứng memory tốt:** Mở một phiên mới, kiểm tra memory được inject, xem agent có dùng đúng quy ước hay không; sau khi quy ước đổi, phiên mới phải dùng bản hiện hành. Đây là kiểm tra hành vi sử dụng memory, không chỉ kiểm tra dữ liệu đã được lưu.

## 7. Context window và hiện tượng phình context

### 7.1. Context là working set

**Working set** là phần thông tin đang cần để xử lý công việc hiện tại. Có thể hình dung:

- Kho memory và tài liệu là tủ hồ sơ.
- Context là mặt bàn làm việc.
- Không phải mọi hồ sơ trong tủ đều nên đặt lên bàn cùng lúc.

Context có thể chứa instructions, memory được chọn, history, tool results và dữ liệu retrieval. Hệ thống còn phải chừa ngân sách cho output và các phần sử dụng context khác theo giới hạn của model.

Một cách lập ngân sách đơn giản:

```text
Instructions + memory + history + tool results + retrieved data
+ phần dành cho output
≤ giới hạn context theo cách tính của model/API.
```

Đây là mô hình khái niệm; quy tắc đếm và giới hạn input/output cụ thể phụ thuộc model.

### 7.2. Tool-output bloat

Ví dụ một phiên đã nhận:

```text
read_file: 2.000 dòng
run_tests: 7.000 dòng
grep: 1.500 dòng
cộng thêm nhiều lần retry có log gần giống nhau
```

Nhưng bước tiếp theo có thể chỉ cần:

```text
Có 3 test đang lỗi.
Lỗi xuất hiện khi refresh đồng thời.
Các file liên quan: auth.ts, session.ts, auth.test.ts.
Cần kiểm tra locking quanh refresh.
```

**Dữ liệu đã nhận không đồng nghĩa dữ liệu phải giữ mãi trong active context.** Raw output có thể archive ở file hoặc hệ thống log, còn context giữ kết luận, trích đoạn quan trọng và đường dẫn đọc lại.

Điều này cũng giúp phân biệt “bỏ khỏi context” với “xóa bằng chứng”. Ta có thể làm việc trên bản rút gọn nhưng vẫn giữ khả năng truy về log gốc.

## 8. Compaction: Tạo checkpoint để tiếp tục đúng việc

### 8.1. Compaction là gì?

**Compaction** là tổ chức lại và rút gọn working context để agent có thể tiếp tục công việc với thông tin thiết yếu.

Nó không chỉ là “tóm tắt cuộc trò chuyện”. Một recap có thể kể rất hay những gì đã xảy ra nhưng vẫn bỏ mất điều kiện quyết định cho bước tiếp theo.

So sánh:

```text
Recap chung chung:
Đã thảo luận authentication, sửa code và chạy nhiều test.
```

```text
Checkpoint hữu ích:
Đang sửa race condition trong refresh token.
Handler đã sửa nhưng concurrent refresh test vẫn fail.
Phải giữ API tương thích ngược.
Tăng token TTL không giải quyết được lỗi trong lần kiểm tra trước.
Bước tiếp theo: kiểm tra khóa và cập nhật session.
```

Mục tiêu đánh giá là **sau nén, agent có tiếp tục đúng công việc không**, không chỉ “bản tóm tắt có ngắn và trôi chảy không”.

### 8.2. Bộ công cụ compaction

| Kỹ thuật | Cách làm | Rủi ro |
|---|---|---|
| Truncation | Bỏ các message cũ | Mất yêu cầu hoặc quyết định quan trọng |
| Tool-output pruning | Bỏ log thô, phần trùng, phần không liên quan | Mất bằng chứng cần tra cứu |
| Summary | Model rút gọn lịch sử | Bỏ sót, bóp méo hoặc tạo thông tin không có nguồn |
| Structured checkpoint | Ghi state theo schema | Schema thiếu trường thiết yếu |
| Incremental summary | Nén từng giai đoạn | Sai số và thiếu sót tích lũy qua nhiều lần |
| Selective keep/drop | Chọn phần giữ nguyên, rút gọn hoặc bỏ | Phân loại nhầm độ quan trọng |

Một hệ thống thường kết hợp nhiều kỹ thuật. Có thể giữ nguyên constraints, nén log test và tạo checkpoint có cấu trúc cho tiến độ.

### 8.3. Structured checkpoint

Ví dụ từ ý tưởng trong tài liệu:

```yaml
goal: Fix refresh-token race condition
current_state: Handler implemented; test still failing
constraints:
  - Keep API backward compatible
findings:
  - Failure occurs during concurrent refresh
failed_attempts:
  - Increasing token TTL did not help
files:
  - auth.ts
  - session.ts
  - auth.test.ts
next_action: Inspect locking around refresh
```

Giải thích từng trường:

| Trường | Tại sao cần? |
|---|---|
| `goal` | Giữ đích đến, tránh trôi sang vấn đề khác |
| `current_state` | Biết điều gì đã làm nhưng chưa đạt |
| `constraints` | Không đánh đổi yêu cầu bắt buộc để làm test pass |
| `findings` | Giữ kết quả điều tra và bằng chứng đã có |
| `failed_attempts` | Tránh lặp lại hướng đã thử mà không có lý do mới |
| `files` | Thu hẹp nơi cần đọc tiếp |
| `next_action` | Cho phép khởi động lại công việc rõ ràng |

Trong hệ thống thực tế có thể thêm tham chiếu log, commit, trạng thái tác động bên ngoài hoặc câu hỏi đang chờ. Chỉ ghi “đã sửa file” chưa đủ nếu agent cần biết sửa ở phiên bản nào.

### 8.4. Giữ nguyên, rút gọn hay bỏ?

Tài liệu nêu ba nhóm:

| Nhóm | Nội dung điển hình | Cách xử lý |
|---|---|---|
| **KEEP** | Yêu cầu bắt buộc, quyết định thiết kế, lỗi chưa giải quyết | Giữ rõ và chính xác; có thể giữ nguyên văn phần cần thiết |
| **TRUNCATE** | Log test dài, kết quả tìm kiếm lớn | Giữ lỗi chính, vài dòng bằng chứng và tham chiếu nguồn |
| **DROP** | Log trùng, dữ liệu dễ tái tạo, chi tiết thử nghiệm đã kết luận | Loại khỏi context khi không còn phục vụ bước tiếp theo |

Cần đọc nhóm DROP đúng mức: có thể bỏ **raw log của lần thử thất bại**, nhưng nếu bài học “tăng TTL không giúp” còn cần để tránh thử lại, kết luận đó phải nằm trong `failed_attempts`.

Đừng làm mất dấu `not`, mã lỗi, tên hàm, giới hạn hoặc trạng thái chỉ vì muốn bản tóm tắt ngắn hơn. Với các dữ kiện chính xác, một thay đổi nhỏ có thể đổi hoàn toàn ý nghĩa.

### 8.5. Selective compaction trong hình Jev / System One Model

Hình trong tài liệu mô tả một model nhỏ phân loại các phần hội thoại thành KEEP, TRUNCATE và DROP, rồi lắp lại active context.

Điểm cần học là một chính sách có chọn lọc:

> Giữ chính xác khi cần; nén khi có thể; loại khi an toàn.

Model nhỏ có thể tiết kiệm chi phí phân loại, nhưng vẫn có thể chọn nhầm. Những trường bắt buộc như goal, constraints và tác động đã xảy ra nên được bảo vệ bằng thiết kế kiểm tra, không chỉ dựa vào một quyết định rút gọn tự do.

## 9. Thiết kế pipeline compaction

### 9.1. Khi nào nên compact?

Các tín hiệu trong tài liệu:

- Context utilization vượt ngưỡng an toàn.
- Tool output và history có quá nhiều phần lặp.
- Vừa kết thúc milestone, phù hợp để tạo checkpoint.
- Sắp phải cold-start một context rất lớn.

Không có một tỷ lệ kích hoạt duy nhất đúng cho mọi hệ thống. Cần dự trù token cho request kế, tool output có thể tăng đột biến và output model.

**Đừng chờ context đầy hẳn.** Khi gần hết chỗ, chính việc tạo checkpoint hoặc gọi tool cần thiết cũng có thể không còn đủ ngân sách context.

### 9.2. Controlled reboot của working context

Pipeline trong sơ đồ có thể diễn giải thành năm bước:

1. **Observe token budget:** Đo lượng context và phần dự phòng.
2. **Prune redundant tool output:** Loại log thừa và trùng trước khi nén sâu.
3. **Build structured checkpoint:** Lưu trạng thái cần để tiếp tục.
4. **Reinject rules / skills:** Dựng context mới, đưa lại quy tắc và hướng dẫn cần thiết.
5. **Resume and validate next action:** Tiếp tục rồi kiểm tra xem hành động có phù hợp checkpoint không.

“Reboot” ở đây là làm mới **working context**, không có nghĩa khởi động lại máy hay xóa repository. File đã sửa và state của hệ thống có thể vẫn còn; context mới phải phản ánh đúng trạng thái đó.

### 9.3. Kiểm checkpoint bằng khả năng tiếp tục

Một cách kiểm là giao checkpoint và các tài nguyên cần thiết cho một context mới rồi xem nó có:

- Nhận đúng mục tiêu và constraints.
- Biết lỗi nào chưa được giải quyết.
- Phân biệt kết quả đã xác minh với giả thuyết.
- Tránh lặp lại hướng thất bại đã kết luận.
- Chọn bước tiếp theo có cơ sở.

Checkpoint cần độc lập đủ để tiếp tục công việc gốc. Nếu chỉ người đã đọc toàn bộ transcript mới hiểu nó, checkpoint chưa làm tròn vai trò.

### 9.4. Nén nhiều lần và sai số tích lũy

Giả sử bản đầu ghi:

```text
Test concurrent refresh thất bại sau khi đã tăng TTL.
```

Qua nhiều lần tóm tắt, nó có thể biến thành:

```text
TTL có thể liên quan lỗi refresh.
```

Thông tin đã bị đảo từ “hướng thử chưa hiệu quả” thành “hướng nên thử”. Vì vậy, incremental summary cần giữ các trường quan trọng ổn định và có thể đối chiếu lại bằng chứng gốc.

## 10. Code Mode: Xử lý dữ liệu trung gian bằng chương trình

### 10.1. Vấn đề của nhiều lượt tool calling đơn lẻ

Giả sử cần tìm năm file TypeScript có nhiều TODO nhất.

Một cách làm là model yêu cầu danh sách file, đọc lần lượt từng file, nhận tất cả nội dung vào context, rồi tự đếm và tổng hợp. Với 100 file, rất nhiều dữ liệu không cần thiết đi qua model.

**Code Mode** đổi cách điều phối:

1. Model sinh một chương trình và gọi một tool kiểu `run_code`.
2. Runtime chạy chương trình; chương trình gọi các tool cần thiết.
3. Runtime trả về kết quả đã xử lý, thay vì đưa mọi dữ liệu trung gian vào context.

Công cụ đọc file vẫn tồn tại. Điểm khác là **code điều khiển chuỗi thao tác và xử lý trung gian**, thay vì model phải quyết định lại sau mỗi tool result.

### 10.2. So sánh trực tiếp

| Native tool calling kiểu từng lượt | Code Mode |
|---|---|
| Model đề xuất `read_file` | Model đề xuất `run_code` kèm chương trình |
| Nội dung file trả về model | Nội dung file trả về chương trình |
| Model chọn file tiếp | Vòng lặp trong code chọn file tiếp |
| Model xử lý nhiều raw result | Code lọc, đếm, gom nhóm |
| Context tích lũy dữ liệu trung gian | Model nhận findings được chọn |

Native tool calling cũng có thể gọi nhiều công cụ hoặc dùng tool đã tổng hợp sẵn. Bảng nhấn mạnh sự khác nhau của hai cách điều phối trong ví dụ, không phải giới hạn bắt buộc của mọi API.

### 10.3. Đọc ví dụ đếm TODO

Đoạn JavaScript minh họa chạy bên trong một hàm hoặc runtime cho phép `await` và `return`:

```javascript
const files = await tools.list_files("src/**/*.ts");
const hits = [];

for (const path of files) {
  const content = await tools.read_file(path);
  const count = (content.match(/TODO/g) ?? []).length;
  if (count) hits.push({ path, count });
}

return hits
  .sort((a, b) => b.count - a.count)
  .slice(0, 5);
```

Giải thích:

1. `list_files` lấy các đường dẫn TypeScript trong phạm vi được chọn.
2. `hits` lưu những file tìm thấy chuỗi TODO.
3. Vòng `for` đọc từng file trong runtime.
4. `match(/TODO/g)` lấy mọi lần chuỗi `TODO` xuất hiện.
5. Nếu không khớp, `match` trả `null`; `?? []` thay bằng mảng rỗng để `.length` bằng 0.
6. Chỉ lưu `{path, count}` nếu có kết quả.
7. `sort` sắp giảm dần theo số đếm.
8. `slice(0, 5)` giữ tối đa năm file đầu.

Nếu không file nào có TODO, kết quả là `[]`. Nếu chỉ ba file có TODO thì trả ba file, không tạo thêm dữ liệu cho đủ năm.

`tools.*` là SDK minh họa, không phải API có sẵn trong mọi môi trường JavaScript. Model phải biết tên hàm, tham số và output qua tài liệu hoặc discovery.

### 10.4. Lợi ích chính xác là gì?

100 file vẫn được đọc. Code Mode không làm biến mất chi phí đọc file; nó giúp **100 nội dung không cần phải đi vào context của model**. Model chỉ nhận một kết quả nhỏ:

```json
[
  {"path": "src/auth.ts", "count": 12},
  {"path": "src/session.ts", "count": 8}
]
```

Trong ví dụ, phép đếm và xếp hạng là thao tác xác định, phù hợp giao cho code. Model vẫn có thể đọc sâu một vài file sau đó nếu cần hiểu ý nghĩa các TODO.

Cũng cần hiểu giới hạn regex: nó đếm chuỗi chữ hoa `TODO`, có thể tính cả trong string literal, không hiểu đầy đủ comment hay mức độ quan trọng. Muốn đo “TODO chưa xử lý trong comment” chính xác hơn cần quy tắc khác hoặc parser phù hợp.

### 10.5. Dữ liệu trung gian không tự biến mất

Nếu chương trình `print` toàn bộ nội dung từng file, hoặc runtime tự đưa mọi subtool result trở lại model, context vẫn phình to. Cần thiết kế hợp đồng output: trả findings, lỗi cần xử lý và tham chiếu đủ dùng.

Nếu một file không đọc được, không nên im lặng coi nó như không có TODO. Có thể trả thêm danh sách lỗi để model biết mức độ đầy đủ của phép kiểm tra.

Code Mode hữu ích nhất khi một chuỗi thao tác có thể mô tả bằng chương trình. Nếu cần phán đoán ngữ nghĩa sau từng bước, chương trình có thể phải trả tình trạng trung gian hoặc agent cần chia thành nhiều giai đoạn.

### 10.6. Runtime riêng chưa phải sandbox bảo mật

Một runtime thực thi code không mặc nhiên giới hạn file, network hay tài nguyên. Cần phân biệt:

- **Runtime:** Nơi chương trình được chạy.
- **Sandbox:** Cơ chế cách ly và giới hạn những gì chương trình có thể làm.

Tài liệu nêu những thành phần cần cho production: sandbox, permission check, timeout và resource limit. Quyền phải được kiểm tại nơi thực thi công cụ; code do model sinh không được tự mở rộng quyền chỉ bằng việc gọi một hàm.

### 10.7. Compaction và Code Mode bổ sung nhau

| Tiêu chí | Compaction | Code Mode |
|---|---|---|
| Thời điểm | Sau khi context đã tích lũy | Khi thực hiện thao tác công cụ |
| Mục tiêu | Rút gọn working context | Tránh nạp nhiều kết quả trung gian |
| Rủi ro | Mất state hoặc constraints | Code sai, quyền không phù hợp, xử lý lỗi thiếu |
| Vai trò khi kết hợp | Tạo checkpoint cho phiên dài | Làm chậm tốc độ phình context |

Code Mode giúp ít dữ liệu thừa đi vào ngay từ đầu. Compaction xử lý phần vẫn tích lũy sau nhiều giai đoạn. Dùng một kỹ thuật không làm kỹ thuật còn lại mất vai trò.

## 11. Kết hợp memory, compaction và Code Mode

Quay lại ví dụ authentication qua nhiều ngày:

| Nhu cầu | Cơ chế phù hợp |
|---|---|
| Nhớ dự án dùng PostgreSQL và TypeScript | Persistent memory hoặc instructions của dự án |
| Tiếp tục lỗi race condition đang điều tra | State và structured checkpoint |
| Tìm lỗi trong nhiều file hoặc log | Code Mode tổng hợp trước khi trả findings |
| Giữ context gọn sau nhiều lượt | Selective compaction |
| Đọc chi tiết authentication khi cần | Retrieval và progressive disclosure |

Một luồng hợp lý:

1. Khi mở session, đọc quy ước nền và index memory cần thiết.
2. Nạp chủ đề authentication vì nhiệm vụ đang liên quan.
3. Dùng công cụ hoặc Code Mode đọc, lọc dữ liệu.
4. Giữ findings và tham chiếu bằng chứng trong context.
5. Khi context lớn, tạo checkpoint và dựng lại working context.
6. Chỉ chuyển những kết luận có giá trị lâu dài sang persistent memory.

Không phải mọi checkpoint đều là memory vĩnh viễn. “Bước tiếp theo: chạy test” thường thuộc tiến độ tạm thời; “API phải tương thích ngược” có thể là quy tắc còn dùng ở nhiều phiên.

Đến đây ta đã xử lý **Remember** và **Manage**. Phần tiếp theo giải quyết **Reuse**: cùng một phần input lặp lại, có thể tránh tính lại không?

## 12. Prompt caching và KV cache

### 12.1. Prompt cache không phải response cache

| Cơ chế | Tái sử dụng gì? | Khi nào hữu ích? |
|---|---|---|
| **Response caching** | Câu trả lời đã tạo trước đó | Cùng yêu cầu với các điều kiện phù hợp để dùng lại kết quả |
| **Prompt caching** | Phần tính toán của input có prefix tương thích | Nhiều request chia sẻ một đoạn đầu giống nhau |

Response cache có thể trả lại answer cũ. Prompt cache vẫn cho model xử lý yêu cầu mới và sinh answer mới; chỉ tránh một phần xử lý lại đầu vào.

Ví dụ hai câu hỏi khác nhau cùng dùng một system prompt, cùng tool definitions và cùng lịch sử dự án. Không thể dùng một câu trả lời cho cả hai, nhưng phần đầu input có thể được tái sử dụng theo chính sách cache.

### 12.2. Prefill và generation

Có thể hình dung một lần suy luận thành hai giai đoạn:

1. **Prefill:** Xử lý chuỗi input để tạo những trạng thái phục vụ attention.
2. **Generation / decode:** Sinh output từng token dựa trên input và các token đã sinh.

Trong attention, các biểu diễn **Key** và **Value** giúp model tra cứu thông tin từ các token trước. **KV cache** lưu các trạng thái này để không phải tính lại toàn bộ phần đã có ở mỗi bước sinh.

Prompt caching giữa các request có thể tái sử dụng trạng thái prefix tương thích, giảm phần prefill lặp lại. Cơ chế cụ thể do model và hạ tầng cung cấp; không nên hiểu ứng dụng luôn có thể lấy trực tiếp KV tensor từ API để tự chuyển đi nơi khác.

### 12.3. Cache hit tiết kiệm tính toán, không xóa context

Một hiểu nhầm quan trọng:

> Cached tokens vẫn nằm trong input context; khi cache hit, chúng có thể rẻ và nhanh hơn để xử lý, chứ không biến mất khỏi giới hạn context.

Nếu request có prefix 50.000 token được cache và 2.000 token mới, tổng nội dung input vẫn khoảng 52.000 token theo giả định đếm đó. Không thể coi chỉ có 2.000 token chiếm context.

Model vẫn được điều kiện hóa bởi nội dung cached prefix. Cache cũng không lọc thông tin sai, không sửa memory lỗi thời và không làm một log thừa trở thành hữu ích.

### 12.4. Các ranh giới cần nhớ

- **Memory** giữ tri thức hoặc quyết định để truy xuất trong tương lai.
- **Context** là nội dung dùng cho lần suy luận hiện tại.
- **Prompt cache** tái sử dụng một phần tính toán của context lặp lại.
- **Response cache** tái sử dụng kết quả đã tạo.

Bốn lớp có thể kết hợp nhưng không thay thế nhau.

## 13. Thiết kế prefix để tái sử dụng cache

### 13.1. Prefix là phần đầu liên tiếp

Giả sử request có cấu trúc:

```text
System instructions ổn định
Tool definitions ổn định
History cũ
User request mới
```

Request sau giữ nguyên ba phần đầu, thêm thông điệp mới ở cuối. Đây là bố cục thuận lợi để tái sử dụng prefix nếu dịch vụ hỗ trợ.

Ngược lại:

```text
Thời gian hiện tại: 20:14
System instructions
Tool definitions
History
```

Sang request sau, thời gian đổi thành `20:15`. Thay đổi nằm rất sớm có thể làm phần phía sau không còn được tái sử dụng như cùng prefix, dù nội dung system và tools không đổi.

Đây là ví dụ về **prefix cache invalidation**: mất khả năng reuse do chuỗi đầu vào thay đổi.

### 13.2. Cùng nghĩa chưa chắc cùng prefix

Hai câu tương đương về ý nghĩa nhưng khác chuỗi token không nên được mặc định là cùng cache prefix. Tương tự, đổi thứ tự tool definitions, thêm một trường hoặc viết lại history có thể ảnh hưởng việc reuse.

Hệ thống cần duy trì **dạng biểu diễn ổn định**, không chỉ nội dung “gần giống”. Chính sách còn có thể phụ thuộc model, phiên bản, cache boundary, routing hoặc cách provider thực hiện caching.

### 13.3. Static prefix, dynamic suffix

Nguyên tắc trong tài liệu:

- Đặt phần ổn định ở đầu khi cấu trúc API và mức ưu tiên instructions cho phép.
- Đặt thông tin thường đổi ở phần sau phù hợp.
- Giữ tool definitions ổn định khi có thể.
- Trong giai đoạn cần reuse, ưu tiên history được nối thêm thay vì liên tục viết lại đoạn cũ.
- Đo `cached_tokens`, cache read và cache write theo API thực tế.

Không được làm sai cấu trúc thông điệp hoặc mức ưu tiên chỉ để tăng cache hit. Nếu có quy tắc cần cập nhật, phải cập nhật dù mất cache. Cache là tối ưu hiệu năng, không phải lý do giữ một instruction đã sai.

### 13.4. Append-only history có mặt trái

Nối thêm lịch sử giúp giữ prefix, nhưng cũng làm context dài dần. Vì vậy có một đánh đổi:

- Giữ history dài: có thể tận dụng cache tốt hơn.
- Compact history: giảm context nhưng làm đổi prefix.

Không thể tối ưu chỉ theo tỷ lệ cache hit. Cần xem tổng chi phí, chất lượng quyết định và nguy cơ chạm giới hạn context.

### 13.5. Input tăng tuyến tính, cộng dồn có thể tăng bậc hai

Slide cho ví dụ:

| Lượt gọi | Input tokens |
|---|---:|
| 1 | 51.000 |
| 2 | 55.000 |
| 3 | 59.000 |
| 10 | 87.000 |

Giả định mỗi lượt thêm khoảng 4.000 token:

\[
I_n=51.000+4.000(n-1)
\]

Tổng input được gửi qua n lần gọi:

\[
\sum_{i=1}^{n}I_i
=51.000n+4.000\frac{n(n-1)}{2}
\]

Với 10 lượt:

```text
Tổng input = 51.000 × 10 + 4.000 × 10 × 9 / 2
           = 690.000 token.
```

Trong ví dụ, **87.000** là input riêng lượt 10; **690.000** là tổng token qua 10 request. Không được nhầm hai đại lượng.

Dưới giả định lịch sử tăng đều và được gửi lại, tổng token tăng bậc hai theo số lượt. Tổng **tiền** thực trả còn phụ thuộc tỷ lệ cache read/write và giá từng phần; không thể lấy tổng token rồi coi tất cả đều có cùng đơn giá.

## 14. Warm cache, cold cache, TTL và keep-alive

### 14.1. Warm và cold

**Warm cache:** Prefix có khả năng còn được tái sử dụng trong điều kiện hiện tại.

**Cold cache:** Không có cache tương thích hoặc cache không còn được tái sử dụng theo chính sách hiện tại.

Các từ này nói về khả năng reuse, không chỉ thời gian trôi qua. Context vẫn có thể cold dù vừa dùng model nếu request mới không có prefix phù hợp hoặc đã đổi model.

### 14.2. TTL là gì?

**TTL - Time To Live** là thời hạn hoặc điều kiện duy trì cache.

Không có một TTL hay cơ chế gia hạn chung cho mọi provider/model. Cần biết hệ thống cụ thể có:

- Cache tự động hay cần khai báo.
- Điều kiện tối thiểu để cache.
- Phí ghi cache, đọc cache hoặc lưu cache.
- Thời hạn và điều kiện refresh/eviction.
- Cách xác nhận cache hit trong usage.

Bài này bàn nguyên lý, không giả định các dịch vụ đều hỗ trợ cùng một quy tắc.

### 14.3. Keep-alive request

**Keep-alive** trong ngữ cảnh này là gửi một request để cố duy trì hoặc làm ấm cache cho lần dùng sau.

Hai điểm tài liệu nhấn mạnh:

1. Request đó vẫn có thể tính phí.
2. Không chắc nó gia hạn được toàn bộ cache mà ta muốn giữ.

Ví dụ một request nhỏ không mang prefix cần thiết hoặc không đáp ứng cơ chế của provider thì có thể không tạo reuse như dự định. Không nên mặc định “cứ ping là toàn bộ 50.000 token được giữ”.

### 14.4. Keep warm là chi phí trả trước

Phí keep-alive xảy ra ngay, còn lợi ích chỉ xuất hiện nếu:

- Có request tương lai.
- Request đó dùng prefix tương thích.
- Cache còn hiệu lực và thực sự hit.

Nếu người dùng không quay lại, khoản đã trả không tạo ra lợi ích reuse. Đây là lý do cần tính **expected savings**, tức mức tiết kiệm kỳ vọng.

## 15. Compaction tương tác với cache như thế nào?

### 15.1. Nén giúp ít token nhưng có thể phá prefix

Giả sử history hiện tại có 50.000 token đang cached. Ta có hai hướng:

- Giữ nguyên prefix 50.000 token để tiếp tục dùng cache.
- Compact thành checkpoint 12.000 token và dùng context mới.

Ở hướng thứ hai, context ngắn hơn nhưng phần checkpoint mới có thể chưa được cache. Request tiếp theo có thể phải prefill lại phần đó, cộng chi phí tạo checkpoint.

Vì vậy, câu “12.000 nhỏ hơn 50.000 nên lần tới chắc chắn rẻ hơn” chưa đủ. Phải phân biệt **token mới** với **token đọc từ cache**.

### 15.2. Chi phí nào cần tính?

Đánh giá compaction cần xét:

1. Chi phí gọi model để compact, nếu có.
2. Chi phí input và output của request tiếp theo.
3. Phí cache write/read theo chính sách.
4. Số lượt tiếp theo dự kiến.
5. Lợi ích giảm context và độ trễ.
6. Nguy cơ mất thông tin, retry hoặc làm lại.

Nếu prefix gồm system và tools ổn định trước đoạn history bị thay, có thể vẫn reuse được phần đầu đó. “Compaction phá cache” không nhất thiết nghĩa là mất mọi cached token; cần đo phần prefix còn khớp.

### 15.3. Phân biệt bắt buộc và tối ưu

Nếu context sắp đầy hoặc chất lượng suy luận đã giảm vì nhiễu, compaction có thể cần thiết để tiếp tục an toàn và đúng việc. Lúc này không nên giữ toàn bộ history chỉ vì cached input rẻ.

Trong các trường hợp còn đủ chỗ và chất lượng tương đương, mới cân nhắc điểm hòa vốn về tiền giữa giữ context và compact.

## 16. Tính chi phí và lựa chọn model

### 16.1. Công thức cơ bản

Giả sử giá đều tính theo USD trên một triệu token:

- `U`: input chưa được cache.
- `R`: input được đọc từ cache.
- `O`: output.
- `p_u`, `p_r`, `p_o`: đơn giá tương ứng.

Khi chưa xét cache write và các khoản khác:

\[
C=\frac{U p_u+R p_r+O p_o}{1.000.000}
\]

Nếu API báo tổng input đã bao gồm cached input, phải tách ra để tránh tính hai lần:

```text
Uncached input = Total input - Cached input
```

Tên trường usage và cách phân loại chi phí cần theo đúng API. Nếu có phí cache write riêng, bổ sung số token hoặc khoản phí đúng cách thay vì tự mặc định cùng đơn giá uncached input.

### 16.2. Bảng giá mô phỏng trong slide

| USD / 1 triệu token | Model A | Model B |
|---|---:|---:|
| Input mới | 5,00 | 1,00 |
| Cached input | 0,50 | 0,10 |
| Output | 20,00 | 5,00 |
| Prefix hiện có để reuse | 50.000 token | 0 |

Request tiếp theo có:

```text
50.000 token prefix cũ
2.000 token input mới
1.000 token output dự kiến
```

Giả định A cache hit toàn bộ prefix, B chưa có cache tương thích. Chưa tính keep-alive, compaction, cache write, retry hoặc độ trễ.

### 16.3. Phương án A: Giữ Model A đang warm

Từng phần:

```text
Cached prefix: 50.000 × 0,50 / 1.000.000 = 0,025 USD
Input mới:     2.000 × 5,00 / 1.000.000  = 0,010 USD
Output:        1.000 × 20,00 / 1.000.000 = 0,020 USD
------------------------------------------------------
Tổng:                                       0,055 USD
```

### 16.4. Phương án B: Chuyển sang Model B đang cold

Model B phải xử lý cả 52.000 input tokens như input mới:

```text
Input:  52.000 × 1,00 / 1.000.000 = 0,052 USD
Output:  1.000 × 5,00 / 1.000.000 = 0,005 USD
------------------------------------------------
Tổng:                                0,057 USD
```

Vậy ở request này:

\[
C_B-C_A=0,057-0,055=0,002\text{ USD}
\]

Model B có giá niêm yết thấp hơn, nhưng Model A warm lại rẻ hơn **0,002 USD cho request đang xét**.

Đây là **warm-cache affinity**: trạng thái cache hiện tại tạo lợi thế tiếp tục dùng một model, dù một model khác có đơn giá thấp hơn.

### 16.5. Nếu Model A cũng cold?

Dùng lại A nhưng mất cache:

```text
Input:  52.000 × 5,00 / 1.000.000  = 0,260 USD
Output:  1.000 × 20,00 / 1.000.000 = 0,020 USD
-------------------------------------------------
Tổng:                                 0,280 USD
```

Bảng so sánh:

| Phương án | Chi phí một request |
|---|---:|
| A warm, hit prefix | 0,055 USD |
| A cold | 0,280 USD |
| B cold | 0,057 USD |

Giữ warm so với **A cold** tiết kiệm 0,225 USD; giữ warm so với **B cold** chỉ tiết kiệm 0,002 USD.

Vì thế, trước khi tính có nên keep-alive, phải chọn đúng **phương án thay thế**. Nếu B đáp ứng cùng chất lượng và độ trễ, không nên giả định lựa chọn duy nhất khi A cold là tiếp tục trả 0,280 USD cho A.

### 16.6. Thêm phương án compact

Ví dụ mở rộng: nén prefix còn 12.000 token, sau đó vẫn thêm 2.000 input mới và dự kiến 1.000 output. Giả sử context mới cold hoàn toàn.

| Phương án sau compact | Chi phí request sau compact, chưa tính phí compact |
|---|---:|
| A: 14.000 input mới + 1.000 output | `0,070 + 0,020 = 0,090 USD` |
| B: 14.000 input mới + 1.000 output | `0,014 + 0,005 = 0,019 USD` |

Điều thú vị:

- Compact rồi dùng A có input ngắn hơn, nhưng **request kế vẫn đắt hơn A warm**: 0,090 so với 0,055 USD.
- Compact rồi dùng B có request kế rẻ hơn B cold với history dài, nhưng cần cộng chi phí compaction và kiểm tra có giữ đủ thông tin không.

Không thể chọn chỉ bằng “token ít hơn” hoặc “model rẻ hơn”. Cần tính toàn bộ chuỗi bước để đạt cùng chất lượng.

### 16.7. Một request khác nhiều request

B sau request cold đầu tiên có thể có cache cho các request sau, tùy dịch vụ và cách tổ chức prompt. Vì vậy, lợi thế A ở lượt đầu không chứng minh A luôn rẻ hơn trong cả session.

Ngược lại, đổi qua lại liên tục có thể làm các model đều phải cold-start. Quyết định nên dựa trên một khoảng dự báo hợp lý, không chỉ đơn giá hoặc chi phí ngay lượt đầu.

## 17. Expected savings: Khi nào giữ cache có lợi?

### 17.1. Công thức trực giác trong slide

Tài liệu nêu:

\[
\text{Expected savings}
=P(\text{có request tiếp})\times(C_{cold}-C_{warm})
\]

Giữ warm có lợi khi:

\[
\text{Expected savings}>\sum_k C_{keepalive,k}
\]

Công thức nói rằng mức tiết kiệm chỉ có giá trị khi thật sự có request để sử dụng. So sánh phải dùng cùng phạm vi, chẳng hạn một request tiếp theo, và giả định chất lượng giữa các phương án đã đạt yêu cầu.

### 17.2. Thêm xác suất cache hit

Không phải cứ có request sau là reuse thành công. Có thể mở rộng:

- `p`: xác suất có request tiếp theo trong khoảng đang xét.
- `q`: xác suất cache hit khi request đó tới, sau chính sách keep warm.
- `ΔC`: chênh chi phí giữa phương án thay thế và phương án warm.
- `K`: tổng chi phí keep-alive bỏ ra.

Nếu giả định khi không hit ta quay về cùng phương án thay thế với cùng chi phí, thì:

\[
\text{Lợi ích ròng kỳ vọng}=p q\Delta C-K
\]

Chỉ nên giữ warm vì lý do tiền khi giá trị này dương. Nếu trường hợp miss dẫn tới một chiến lược khác hoặc phát sinh phí riêng, phải mô hình hóa thêm nhánh đó.

### 17.3. Ví dụ 60% có request và so với B cold

Dùng các số vừa tính:

```text
p = 0,6
q = 1,0 theo giả định đơn giản
ΔC = 0,057 - 0,055 = 0,002 USD
```

Mức tiết kiệm kỳ vọng:

\[
0,6\times1\times0,002=0,0012\text{ USD}
\]

Tổng keep-alive phải **nhỏ hơn 0,0012 USD** để có lợi về tiền cho một request tương lai theo giả định này.

Nếu khả năng hit chỉ là 80%:

\[
0,6\times0,8\times0,002=0,00096\text{ USD}
\]

Lợi thế còn nhỏ hơn. Đây là minh họa cho việc không nên keep warm theo thói quen khi khoản tiết kiệm tiềm năng rất thấp.

### 17.4. Vì sao phải chọn đúng đối chứng?

Nếu không cho phép đổi B và đối chứng là A cold, ta có:

\[
\Delta C=0,280-0,055=0,225\text{ USD}
\]

Với `p = 0,6`, `q = 1`, lợi ích kỳ vọng là 0,135 USD. Kết luận có thể khác hẳn so với khi B cold là phương án thay thế hợp lệ.

Không có mâu thuẫn giữa hai phép tính: chúng đang so với **hai lựa chọn khác nhau**. Bộ điều phối phải xác định những lựa chọn nào thực sự được phép và đạt chất lượng trước khi tối ưu chi phí.

### 17.5. Thời gian chờ và số lần keep-alive

Nếu người dùng quay lại sớm trong lúc cache còn hiệu lực, có thể không cần keep-alive. Nếu chờ lâu hơn, có thể cần nhiều request duy trì và chi phí cộng dồn tăng.

Ví dụ thuần minh họa: giả sử một hệ thống có TTL 5 phút, và một lần truy cập hợp lệ thật sự làm mới TTL. Muốn bảo vệ một lần dùng ở phút thứ 7, có thể cần một lần refresh trước khi hết phút thứ 5. Chờ lâu hơn có thể cần thêm lần nữa.

Nhưng các giả định trên phải được xác nhận bằng chính sách và usage thực tế. **TTL 5 phút ở đây không phải thông số chung của API nào.** Khi không biết cơ chế, không thể chỉ nhìn thời gian rồi kết luận chắc chắn cache còn hay mất.

Nếu số keep-alive phụ thuộc thời điểm người dùng quay lại, tổng chi phí `K` cũng là một đại lượng kỳ vọng, không nhất thiết một hằng số cố định.

### 17.6. Chất lượng, retry và độ trễ

Tiền mỗi call thấp hơn chưa chắc tiền hoàn thành nhiệm vụ thấp hơn. Một model có thể phải thử lại nhiều hơn hoặc sinh output dài hơn.

Trong mô hình đơn giản, nếu mỗi lần thử có cùng chi phí `C` và xác suất thất bại độc lập `r`, thử đến khi thành công thì:

\[
E[\text{số lần thử}]=\frac{1}{1-r},\qquad
E[\text{chi phí}]=\frac{C}{1-r}
\]

Đây chỉ là mô hình giải thích. Thực tế thường có giới hạn retry, input tăng sau lỗi và các lần thử không độc lập. Khi đó cần tính theo từng nhánh hoặc đo thực nghiệm.

Về độ trễ, cache hit có thể giảm prefill, nhưng tổng latency còn gồm network, tool execution và generation. Nếu output hoặc tool mới là phần chậm nhất, tiết kiệm prefill không đồng nghĩa toàn tác vụ nhanh hơn cùng tỷ lệ.

## 18. Thiết kế bộ điều phối và những điểm dễ nhầm

### 18.1. Ba chiến lược trong tài liệu

| Chiến lược | Việc thực hiện | Điều phải trả hoặc đánh đổi |
|---|---|---|
| **Warm A** | Giữ hoặc tái sử dụng prefix trên A | Keep-alive, phụ thuộc cache hit |
| **Cold và compact** | Nén working context, rồi dùng A hoặc B | Chi phí compact, prefix mới và rủi ro mất thông tin |
| **Switch B** | Đổi sang B, xử lý lại context tương ứng | Cold prefill, chất lượng và độ trễ của B |

Nguyên tắc là chọn chi phí kỳ vọng thấp nhất **trong các phương án đạt yêu cầu chất lượng, độ trễ và giới hạn vận hành**.

### 18.2. Đầu vào để quyết định

Bộ điều phối cần dữ liệu thay vì suy đoán:

| Nhóm dữ liệu | Thông tin cần biết |
|---|---|
| Context | Token hiện tại, phần ổn định, kích thước sau compact dự kiến |
| Cache | Cached tokens, read/write, thời điểm và điều kiện reuse |
| Model | Giá input/output, giới hạn, chất lượng trên nhiệm vụ |
| Tác vụ | Yêu cầu chính xác, latency mục tiêu, tool và output dự kiến |
| Tương lai | Xác suất có lượt tiếp, thời gian quay lại, số lượt dự kiến |
| Độ tin cậy | Retry, lỗi tool, chất lượng checkpoint, khả năng cache miss |

Chỉ nhìn “model A đắt hơn B năm lần” là bỏ qua phần lớn trạng thái đang quyết định chi phí thực.

### 18.3. Thứ tự ra quyết định hợp lý

1. **Kiểm khả năng tiếp tục:** Context còn đủ chỗ và đủ chất lượng cho bước tiếp không?
2. **Bảo vệ thông tin bắt buộc:** Goal, constraints, bằng chứng và tác động đã xảy ra phải còn truy được.
3. **Lọc model không đạt yêu cầu:** Không dùng giá thấp để bù cho việc không thể hoàn thành nhiệm vụ.
4. **Ước lượng chi phí từng phương án:** Input mới, cached input, output, compact, keep-alive và retry.
5. **Chọn theo phạm vi dự báo:** Một lượt hay cả giai đoạn làm việc, không trộn lẫn hai phạm vi.
6. **Đo kết quả và cập nhật:** So usage, cache hit, chất lượng và latency với dự kiến.

Nếu dự đoán sai việc người dùng quay lại hoặc cache hit, chính sách cần được điều chỉnh. Một bộ router tốt không thể chỉ là vài điều kiện cố định mà không quan sát kết quả.

### 18.4. Những nhầm lẫn cần tránh

| Nhầm lẫn | Cách hiểu đúng |
|---|---|
| LLM tự nhớ những gì đã nói ở session cũ | Lớp hệ thống phải lưu, truy xuất và đưa thông tin cần thiết vào lần gọi mới |
| Lưu file memory là model đã biết | Cần retrieval và injection; phải kiểm context thực tế |
| Memory là transcript càng đầy càng tốt | Memory là thông tin được chọn, có nguồn, phạm vi và vòng đời |
| Đã lưu một quy ước thì cứ nối thêm quy ước mới | Phải giải quyết xung đột và trạng thái hiệu lực |
| Compaction chỉ cần một đoạn recap ngắn | Cần checkpoint đủ để tiếp tục đúng mục tiêu và constraints |
| Bỏ thử nghiệm thất bại nghĩa là bỏ luôn kết luận của nó | Có thể bỏ log nhưng giữ bài học để tránh lặp lại |
| Code Mode làm mất chi phí đọc 100 file | Chi phí thao tác vẫn có; lợi ích chính là tránh đưa mọi nội dung vào LLM |
| Runtime riêng là sandbox | Cần cách ly, kiểm quyền và giới hạn thực thi riêng |
| Cached tokens không chiếm context | Chúng vẫn là input; cache tiết kiệm tính toán hoặc tiền, không giải phóng context |
| Prompt cache trả lại câu trả lời cũ | Đó là response cache; prompt cache tái sử dụng xử lý input |
| Compact chắc chắn làm request kế rẻ hơn | Prefix ngắn nhưng có thể cold, cộng thêm chi phí compaction |
| Model rẻ hơn theo bảng giá luôn rẻ hơn | Cần xét cache hiện tại, số lượt tiếp, output, chất lượng và retry |
| Keep-alive luôn có lợi | Chỉ có lợi khi reuse tương lai đủ lớn so với chi phí và rủi ro miss |

### 18.5. Toàn bộ thiết kế trong một tình huống

Khi người dùng quay lại yêu cầu tiếp tục sửa authentication:

- **Persistent memory** cung cấp stack và quyết định authentication hiện hành.
- **Checkpoint** cho biết handler đã sửa, test đồng thời còn fail, tăng TTL chưa giúp và cần xem locking.
- **Retrieval** lấy đúng topic file hoặc bằng chứng cần cho bước đang làm.
- **Code Mode** quét file và tổng hợp log, tránh nạp lại hàng nghìn dòng không cần thiết.
- **Context builder** ghép rules, memory, checkpoint và findings trong ngân sách.
- **Compaction** được dùng khi working context cần làm mới, đồng thời bảo toàn thông tin quan trọng.
- **Cache policy và model router** quyết định reuse prefix, compact hoặc chuyển model bằng dữ liệu về giá, cache, chất lượng và dự báo nhu cầu.

Nhờ phân vai như vậy, agent có thể làm việc qua nhiều phiên mà không phải nhớ tất cả trong một transcript, không buộc model đọc lại mọi dữ liệu trung gian, và không đánh đồng model có đơn giá thấp với phương án hoàn thành công việc rẻ nhất.
