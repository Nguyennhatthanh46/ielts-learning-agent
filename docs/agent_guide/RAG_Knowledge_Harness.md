# Bài giảng: RAG và Knowledge Harness trong hệ thống Agentic AI

*Từ tài liệu “SE373 - Buổi 06: RAG cho hệ thống phần mềm”. Nội dung được sắp xếp theo mạch: vì sao cần RAG → chuẩn bị kho tri thức → tìm đúng tài liệu → trả lời có bằng chứng → đo lường và tích hợp vào agent. Không gồm bài tập.*

## 1. Bắt đầu từ vấn đề: Model biết nói nhưng có biết hệ thống của ta không?

Giả sử người dùng hỏi:

> Trong phiên bản hiện tại của payment-service, endpoint nào dùng để làm mới token?

Model có thể biết khái niệm token, nhưng chưa chắc biết mã nguồn riêng, API mới nhất hay tài liệu nào của dự án đã hết hiệu lực. Nếu chỉ dựa vào kiến thức trong trọng số, nó có thể đưa ra một endpoint nghe hợp lý nhưng không tồn tại.

Ta cần cho model đọc **đúng tài liệu của dự án, đúng phiên bản, đúng phần liên quan** trước khi trả lời. Đây là vấn đề RAG giải quyết.

**RAG - Retrieval-Augmented Generation** là kiến trúc kết hợp truy xuất dữ liệu bên ngoài với sinh câu trả lời. Hệ thống tìm các đoạn tài liệu liên quan, đưa chúng vào context, rồi yêu cầu model trả lời dựa trên các đoạn đó.

Ví dụ, thay vì đoán endpoint, hệ thống lấy được đoạn tài liệu:

```text
API v2 / Sessions
POST /v2/sessions/refresh
Request: session_id, refresh_token
Status: active
```

Model có cơ sở để trả lời, còn người dùng có thể kiểm tra lại nguồn.

### 1.1. Ba cách đưa tri thức vào hệ thống

| Cách | Cơ chế | Đánh đổi chính |
|---|---|---|
| Fine-tuning | Điều chỉnh trọng số model qua huấn luyện | Có ích cho năng lực, hành vi hoặc tri thức chuyên biệt; khó truy ngược và thu hồi từng dữ kiện đã học |
| Context stuffing | Đưa toàn bộ tài liệu vào prompt | Đơn giản với tập nhỏ, nhưng mỗi truy vấn phải mang nhiều dữ liệu và nhiễu |
| Retrieval / RAG | Tìm phần liên quan cho từng câu hỏi | Cập nhật và truy nguồn linh hoạt, nhưng phải thiết kế bước tìm kiếm và kiểm chứng |

RAG thuận lợi cho cập nhật, dẫn nguồn và xóa hoặc thu hồi dữ liệu, vì tri thức nằm trong kho ngoài. Tuy nhiên, cập nhật chỉ có tác dụng khi index đã được đồng bộ; tài liệu bị xóa cũng cần được loại khỏi các index và cache liên quan.

### 1.2. Vì sao không đưa tất cả tài liệu vào context?

Context dài không đồng nghĩa model sử dụng mọi chi tiết tốt như nhau:

- **Chi phí:** Gửi lại một kho tài liệu lớn cho mỗi truy vấn làm tổng token tăng theo số truy vấn.
- **Lost in the Middle:** Thông tin nằm giữa prompt dài có thể được khai thác kém hơn thông tin ở đầu hoặc cuối.
- **Context rot:** Khi context dài và nhiều nhiễu, khả năng sử dụng thông tin và suy luận có thể suy giảm.

Đây là các rủi ro phụ thuộc model và tác vụ, không phải quy luật rằng cứ thêm một đoạn là độ chính xác giảm. Nguyên tắc thiết kế là: **cho model đọc đủ thông tin cần thiết, tránh bắt nó tự tìm trong một đống dữ liệu không liên quan**.

## 2. Knowledge Harness: Ai quyết định model được đọc gì?

**Harness** là phần code điều phối quanh model. Trong bài này, **Knowledge Harness** quản lý cách lấy và đưa tri thức vào context.

Nó phải quyết định:

- Tìm trong nguồn nào, phiên bản nào và trạng thái nào.
- Dùng tìm kiếm ngữ nghĩa, từ khóa hay cả hai.
- Lấy bao nhiêu ứng viên và giữ đoạn nào sau xếp hạng.
- Đưa nội dung cùng định danh nguồn vào prompt như thế nào.
- Kiểm tra câu trả lời và trích dẫn ra sao.

Model sinh văn bản; harness chịu trách nhiệm tổ chức bằng chứng để văn bản đó có thể được kiểm chứng. RAG vì thế không chỉ là “gắn thêm một vector database”.

### 2.1. Hai pha của RAG

| Pha | Thời điểm | Công việc |
|---|---|---|
| **Indexing / ingestion** | Khi nạp mới hoặc cập nhật tài liệu | Đọc, làm sạch, chia đoạn, gắn metadata, tạo embedding và lưu index |
| **Querying** | Khi có câu hỏi | Xử lý câu hỏi, truy xuất, hợp nhất, xếp hạng lại, dựng prompt, sinh và kiểm tra câu trả lời |

Pha nạp thường được gọi là offline indexing vì tách khỏi lượt trả lời người dùng; không nhất thiết chỉ chạy một lần.

Luồng tổng thể:

```mermaid
flowchart TD
    A["Tài liệu, mã nguồn, issue"] --> B["Làm sạch, chia chunk, gắn metadata"]
    B --> C["Embedding và các index"]
    Q["Câu hỏi"] --> T["Biến đổi truy vấn nếu cần"]
    T --> R["Truy xuất ứng viên"]
    C --> R
    R --> K["Hợp nhất, rerank, chọn context"]
    K --> G["LLM trả lời với mã nguồn"]
    G --> V["Kiểm chứng nội dung và trích dẫn"]
```

Ta sẽ đi lần lượt từ việc xây kho đến lúc kiểm tra kết quả.

## 3. Chuẩn bị dữ liệu: Xác định tài liệu trước khi chia đoạn

### 3.1. Document boundary: Một tài liệu là đơn vị nào?

Trước khi nạp, phải xác định ranh giới một tài liệu:

- Với repository: có thể là từng file.
- Với issue tracker: có thể là từng ticket.
- Với API: có thể là tài liệu của một endpoint hoặc một trang có nhiều endpoint.

**Document** là đơn vị nguồn được quản lý; **chunk** là đoạn của nguồn được dùng để truy xuất. Một file có thể tạo ra nhiều chunk nhưng vẫn phải biết tất cả thuộc file nào.

Ranh giới này quyết định cách cập nhật và xóa. Khi một file thay đổi, hệ thống phải xác định được các chunk cũ của chính file đó.

### 3.2. Làm sạch mà không làm mất ý nghĩa

| Thành phần | Cách xử lý |
|---|---|
| Badge, navigation, footer, mục lục lặp | Loại nhiễu nếu không mang thông tin cần thiết |
| Code block | Giữ nội dung và cấu trúc, tránh cắt tùy tiện |
| Bảng | Giữ header và liên hệ giữa cột với giá trị |
| Sơ đồ, hình | Trích xuất hoặc bổ sung mô tả văn bản khi cần |

Ví dụ một hàng chỉ ghi `30, 60, 120` không có ý nghĩa nếu mất header cho biết đó là timeout theo giây hay giới hạn số request.

Tài liệu yêu cầu tiền xử lý có tính **deterministic** và có log: cùng đầu vào cùng cấu hình phải cho kết quả có thể tái lập, đồng thời biết bước nào đã thay đổi dữ liệu.

Nếu dùng vision model để mô tả hình, kết quả có thể biến động. Vì vậy nên lưu mô tả đã sinh, nguồn hình và cấu hình xử lý, rồi kiểm tra các chi tiết quan trọng; không coi văn bản do model mô tả là bản sao chắc chắn chính xác của hình gốc.

## 4. Chunking: Chia nhỏ nhưng đừng chia vỡ ý nghĩa

**Chunk** là một phân đoạn đủ nhỏ để truy xuất chính xác, nhưng đủ lớn để giữ được ngữ nghĩa cần thiết.

Chunk quá lớn chứa nhiều nội dung không liên quan. Chunk quá nhỏ có thể chỉ còn một câu hoặc một nhánh code không biết thuộc mục nào.

**Overlap** là phần gối đầu giữa các chunk liền kề. Nó giúp giảm mất mạch ở ranh giới, nhưng cũng làm tăng trùng lặp, dung lượng index và lượng context nếu lấy nhiều đoạn gần nhau.

### 4.1. Ba họ chiến lược

| Chiến lược | Cách chia | Ưu điểm | Rủi ro |
|---|---|---|---|
| Fixed-size | Theo số ký tự hoặc token | Đơn giản, kích thước dễ kiểm soát | Cắt ngang hàm, bảng hoặc một lập luận |
| Structure-based | Theo heading, section, endpoint, class, hàm | Giữ cấu trúc tự nhiên | Các phần có kích thước chênh lệch |
| Semantic | Theo ranh giới nội dung/ngữ nghĩa | Có thể giữ ý trọn vẹn hơn | Tốn xử lý và cần đánh giá chất lượng ranh giới |

Với tài liệu phần mềm, một cách thực tế là **chia theo cấu trúc trước, phần quá dài mới chia tiếp**, đồng thời giữ thông tin về phần cha.

### 4.2. Mỗi loại tài liệu có ranh giới phù hợp

| Loại nguồn | Đơn vị chia ưu tiên | Ngữ cảnh cần giữ |
|---|---|---|
| README | Heading và mục con | Đường dẫn heading |
| API docs | Một endpoint | Method, path, request, response |
| Source code | Class, hàm, đơn vị cú pháp | Chữ ký hàm, tên class, file |
| Spec / ADR | Section | Trạng thái quyết định, ngày, phiên bản |
| Issue / PR | Một issue hoặc đơn vị thảo luận đủ nghĩa | Mô tả, trạng thái và kết luận liên quan |

ADR là bản ghi quyết định kiến trúc. Một ADR đã bị thay thế không nên được dùng như quyết định hiện hành. Issue hay endpoint quá dài vẫn có thể phải chia nhỏ, nhưng cần giữ liên hệ với đơn vị cha.

### 4.3. Tại sao cắt code theo ký tự dễ hỏng?

Giả sử một chunk chỉ còn:

```python
if token.expired:
    raise AuthTokenExpiredError()
```

Nó mô tả một điều kiện nhưng thiếu tên hàm, lớp và thao tác đang được thực hiện. Nếu giữ thêm chữ ký `SessionManager.refresh_token`, hệ thống biết đoạn lỗi thuộc chức năng làm mới token.

Cắt theo AST - cây cú pháp trừu tượng - có thể giúp xác định class và hàm. Một splitter dựa trên dấu phân cách của ngôn ngữ cũng hữu ích, nhưng không đồng nghĩa đã phân tích AST đầy đủ.

Ví dụ trong tài liệu:

```python
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter.from_language(
    language=Language.PYTHON,
    chunk_size=2000,
    chunk_overlap=200,
)

chunks = splitter.create_documents(
    [code_content],
    metadatas=[{"path": "src/session.py", "lang": "python"}],
)
```

`from_language` chọn bộ phân cách phù hợp Python và ưu tiên các ranh giới cấu trúc. Với cách đếm mặc định của splitter này, `2000` và `200` là số ký tự, không tự động là token. Đoạn quá dài vẫn có thể bị chia tiếp; vì vậy phải kiểm tra sản phẩm chia đoạn thay vì mặc định mọi hàm đều nguyên vẹn.

Kích thước và overlap nên được chọn bằng chất lượng truy xuất trên câu hỏi thật, chẳng hạn Recall@k, thay vì chỉ chọn một con số trông hợp lý.

## 5. Metadata: Chunk phải có địa chỉ và lịch sử

Trong hệ thống có thể kiểm chứng:

> **Chunk = Text + Metadata**

Text cho biết nội dung. Metadata cho biết nội dung đó ở đâu, thuộc phiên bản nào và còn hiệu lực không.

| Trường | Ví dụ | Mục đích |
|---|---|---|
| `source_type` | `api_doc`, `code`, `adr`, `issue` | Lọc loại nguồn |
| `repo`, `path` | `payment-service`, `src/auth.py` | Xác định tài liệu gốc |
| `version`, `commit` | `v2.4.0`, `a3f91c2` | Gắn nội dung với phiên bản |
| `line_start`, `line_end` | `118`, `173` | Trỏ chính xác vị trí |
| `heading_path` | `API > Sessions > POST /v2` | Giữ ngữ cảnh phân cấp |
| `symbol` | `SessionManager.refresh_token` | Xác định class, hàm |
| `status` | `active`, `superseded`, `wontfix` | Diễn giải hiệu lực theo loại nguồn |
| `doc_id`, `chunk_id` | ID tài liệu và đoạn | Cập nhật, xóa, truy xuất và trích dẫn |

Metadata hỗ trợ cả bốn việc: **dẫn nguồn, kiểm nguồn, lọc phiên bản/trạng thái và thu hồi dữ liệu**. Số dòng cần gắn với commit vì file thay đổi thì dòng tương ứng cũng có thể đổi.

Với câu hỏi về phiên bản hiện tại, ta ưu tiên nguồn đúng version và còn hiệu lực. Với câu hỏi lịch sử, nguồn deprecated lại có thể cần thiết. Vì vậy, không nên xóa sạch mọi dữ liệu cũ nếu hệ thống phải trả lời câu hỏi lịch sử; cần quản lý và lọc đúng mục đích.

### 5.1. Contextual Retrieval: Gắn lại ngữ cảnh bị mất

Một đoạn viết “endpoint này đã được thay thế” không cho biết endpoint nào nếu tách khỏi tài liệu gốc. Contextual Retrieval bổ sung một mô tả ngắn trước chunk trước khi tạo embedding, ví dụ:

> Tài liệu docs/api.md, mục Deprecated v1 của payment-service, mô tả POST /v1/sessions, đã được thay bằng API v2.

Tài liệu nêu khoảng 50-100 token mô tả. Phần này giúp vector thể hiện cả vị trí và vai trò của đoạn, thay vì chỉ các câu bên trong.

**Metadata và mô tả ngữ cảnh bổ sung cho nhau:** metadata phục vụ bộ lọc và kiểm chứng bằng chương trình; mô tả được đưa vào văn bản embedding để hỗ trợ tìm kiếm.

Slide dẫn nghiên cứu Contextual Retrieval của Anthropic với các mức giảm lỗi truy xuất 49% và 67% ở các cấu hình có kết hợp thêm kỹ thuật tìm kiếm/reranking. Đây là số liệu của thiết lập được dẫn, không phải mức cải thiện mặc định cho mọi kho dữ liệu hoặc chỉ riêng thao tác thêm mô tả.

## 6. Embedding và index: Biến nội dung thành dữ liệu có thể tìm

### 6.1. Embedding là gì?

Embedding ánh xạ văn bản thành một vector số thực:

```text
"refresh access token" → [0.012, -0.048, ..., 0.091]
"làm mới token"        → [0.014, -0.045, ..., 0.088]
```

Đây là số minh họa. Với model phù hợp, hai câu khác chữ nhưng gần nghĩa có thể có vector gần nhau.

Một thước đo phổ biến là cosine similarity:

\[
\operatorname{cos}(q,d)=\frac{q\cdot d}{\lVert q\rVert\lVert d\rVert}
\]

Trong đó `q` là vector câu hỏi, `d` là vector chunk. Cosine đo mức tương đồng về hướng của hai vector; điểm cao biểu thị tương đồng theo không gian biểu diễn, không phải xác suất chunk đúng hoặc còn hiệu lực.

**ANN - Approximate Nearest Neighbor** tìm các vector gần một cách gần đúng để tiết kiệm thời gian trên kho lớn. Đổi lại, một số láng giềng tốt có thể bị bỏ sót so với tìm chính xác toàn bộ.

### 6.2. Cùng số chiều chưa đủ: Phải cùng không gian embedding

Trong thiết kế của bài học, chunk và query phải được tạo bởi cùng embedding model và cấu hình tương thích.

- Khác số chiều: hệ thống thường phát hiện ngay.
- Cùng số chiều nhưng khác model: phép tính vẫn có thể chạy, nhưng các tọa độ không có cùng ý nghĩa.

Giống như hai hệ tọa độ khác nhau: cùng có ba con số không có nghĩa chúng mô tả cùng vị trí.

Ví dụ kiểm tra cấu hình trong slide:

```python
assert store.metadata["embed_model"] == "text-embedding-3-small", (
    "Vector store được index bằng model khác với query model"
)
```

Đây là minh họa; nơi lưu cấu hình tùy hệ thống. Nên lưu cả phiên bản, số chiều và cách chuẩn hóa liên quan. Khi đổi sang embedding model không tương thích, phải tạo lại embedding của kho và xây index tương ứng; không chỉ đổi model cho câu hỏi.

### 6.3. Chọn thành phần lưu và tìm vector

| Thành phần | Bản chất | Metadata và lọc | Vai trò điển hình trong bài |
|---|---|---|---|
| Chroma | Vector database, có chế độ nhúng | Lưu metadata, lọc theo trường | Thử nghiệm hoặc ứng dụng nhỏ |
| FAISS | Thư viện tìm kiếm vector/ANN | Cần tự bổ sung lớp quản lý tài liệu và metadata | Pipeline vector trong ứng dụng |
| Qdrant | Vector database chuyên dụng | Payload và bộ lọc | Dịch vụ tìm kiếm vector riêng |
| pgvector | Extension cho PostgreSQL | Kết hợp dữ liệu và SQL | Hệ thống đã dùng PostgreSQL |

Điểm cần phân biệt là **thư viện ANN không tự động là một kho tài liệu hoàn chỉnh**. Dù tìm được vector, ứng dụng vẫn cần ánh xạ sang nội dung, metadata, phiên bản và quyền sử dụng phù hợp.

### 6.4. Upsert idempotent: Nạp lại không tạo bản trùng

**Idempotent** nghĩa là lặp lại cùng thao tác với cùng trạng thái mong muốn không tiếp tục làm phát sinh bản sao.

Một file ban đầu có 10 chunk, sau sửa chỉ còn 7. Nếu chỉ thêm 7 chunk mới, 10 chunk cũ có thể vẫn còn và tiếp tục bị tìm thấy.

Đoạn minh họa trong tài liệu:

```python
import hashlib


def upsert_file_idempotent(store, path, chunks):
    doc_id = hashlib.sha1(path.encode()).hexdigest()[:12]

    # Loại chunk thuộc bản trước của tài liệu đang cập nhật.
    store.delete(where={"doc_id": doc_id})

    ids = [f"{doc_id}:{i}" for i in range(len(chunks))]
    for i, chunk in enumerate(chunks):
        chunk.metadata.update({
            "doc_id": doc_id,
            "chunk_id": ids[i],
            "path": path,
        })

    if chunks:
        store.add_documents(chunks, ids=ids)
```

Ý tưởng là nhận diện ổn định tài liệu, xóa các chunk cũ rồi ghi tập mới. `chunk_id` được tạo tất định theo tài liệu và vị trí chunk.

Đây là ví dụ đơn giản: nếu quản lý nhiều repo hoặc nhiều phiên bản, ID phải chứa phạm vi phù hợp; chỉ hash `path` có thể gom nhầm các tài liệu cùng đường dẫn. Xóa-rồi-thêm cũng không phải một giao dịch nguyên tử: nếu thêm thất bại, bản cũ đã bị xóa. Hệ thống thực tế cần cơ chế cập nhật và phục hồi tương ứng.

Nếu duy trì cả index vector lẫn từ khóa, phải đồng bộ cập nhật và xóa ở cả hai.

## 7. Retrieval: Vì sao chỉ tìm bằng vector chưa đủ?

Tạo embedding xong, ta dùng vector câu hỏi để lấy các chunk gần nhất. Cách này gọi là **dense retrieval**.

Nó hữu ích khi người dùng diễn đạt khác tài liệu, ví dụ hỏi “làm mới token” nhưng nguồn dùng “refresh access token”. Tuy nhiên, tài liệu phần mềm có nhiều chuỗi cần phân biệt chính xác:

```text
AuthTokenExpiredError
AuthTokenInvalidError
SessionExpiredError
```

Các tên gần giống nhau có thể có vector gần, dù nguyên nhân và cách xử lý khác nhau. Embedding không bảo đảm giữ chính xác từng mã định danh.

Trong demo của slide, câu hỏi “CLO G3.3 nói gì?” có thể đưa một bảng đánh giá hoặc CLO khác lên trước, còn G3.3 đúng tụt xuống hạng 6. Các đoạn CLO có văn phong và ngữ cảnh tương tự nhau, nhưng truy vấn lại cần đúng mã `G3.3`.

### 7.1. Sparse retrieval và BM25

**Sparse retrieval** dựa vào tín hiệu từ vựng. Trong bài này, đại diện là **BM25**, một hàm chấm điểm sử dụng tần suất từ, mức độ hiếm của từ trong kho và điều chỉnh theo độ dài tài liệu.

**Inverted index** lưu ánh xạ từ một từ hoặc token đến những tài liệu chứa nó. Nhờ đó, hệ thống không cần đọc lần lượt mọi văn bản để biết từ khóa xuất hiện ở đâu.

| Dense / vector | Sparse / BM25 |
|---|---|
| Mạnh về nghĩa tương tự và cách diễn đạt khác | Mạnh về từ khóa, tên hàm, mã lỗi, endpoint |
| Có thể hỗ trợ đa ngôn ngữ nếu model phù hợp | Phụ thuộc tokenization và cách khớp từ |
| Có thể bỏ qua khác biệt nhỏ trong định danh | Có thể bỏ lỡ từ đồng nghĩa hoặc diễn đạt khác |

BM25 không tự bảo đảm khớp nguyên chuỗi. Tokenizer có thể tách `G3.3` hoặc đường dẫn API thành nhiều phần. Muốn bắt chính xác định danh phải thiết kế tokenization hoặc trường tìm kiếm phù hợp. Logic Boolean là khả năng của hệ thống truy vấn xung quanh, không phải bản thân công thức BM25.

### 7.2. Hybrid search: Dùng cả ngữ nghĩa và từ khóa

Hybrid search chạy hai cách tìm rồi hợp nhất kết quả. Dense bổ sung các đoạn khác chữ nhưng cùng ý; BM25 giữ tín hiệu định danh và từ khóa.

Bài toán tiếp theo là: hai bộ tìm dùng thang điểm khác nhau, hợp nhất thế nào?

Không nên cộng thẳng:

| Chunk | BM25 | Cosine | Tổng thô |
|---|---:|---:|---:|
| A | 14,2 | 0,79 | 14,99 |
| B | 3,1 | 0,84 | 3,94 |

Trong ví dụ, biến động của BM25 lấn át khác biệt cosine. Tổng đó không có ý nghĩa cân bằng chỉ vì cả hai đều là số. Có thể thiết kế chuẩn hóa và trọng số, nhưng bài học chọn một cách khác: hợp nhất theo **thứ hạng**.

## 8. RRF: Hợp nhất thứ hạng thay vì cộng điểm gốc

**Reciprocal Rank Fusion - RRF** cho mỗi chunk một điểm từ vị trí của nó trong từng danh sách, rồi cộng các đóng góp:

\[
\operatorname{RRF}(d)=\sum_{m:\,d\in L_m}\frac{1}{c+\operatorname{rank}_m(d)}
\]

- `d`: chunk đang xét.
- `L_m`: danh sách kết quả của bộ tìm thứ `m`.
- `rank_m(d)`: hạng của chunk, bắt đầu từ 1.
- `c`: hằng số làm phẳng chênh lệch thứ hạng; slide dùng tên `k`, thường minh họa bằng 60.

Ở đây dùng ký hiệu `c` để phân biệt với **top-k**, tức số kết quả lấy về. Chunk không có trong một danh sách không nhận đóng góp từ danh sách đó.

Ví dụ:

```text
Vector: G3.1, G2.2, G3.3, G3.2
BM25:   G3.3, appendix
```

Với `c = 60`:

- G3.3 nhận `1/63 + 1/61 ≈ 0,0323` vì xuất hiện ở cả hai danh sách.
- G3.1 chỉ nhận `1/61 ≈ 0,0164`.

G3.3 được đưa lên trên nhờ hai bộ tìm cùng tìm thấy nó.

### 8.1. Hằng số làm phẳng có tác dụng gì?

| Hạng | `c = 0` | `c = 60` |
|---|---:|---:|
| 1 | 1,0000 | 0,0164 |
| 2 | 0,5000 | 0,0161 |
| 3 | 0,3333 | 0,0159 |

`c` lớn làm khoảng cách giữa những hạng đầu nhỏ hơn, tăng vai trò của việc một chunk được nhiều danh sách tìm thấy. Đây là xu hướng, không phải bảo đảm rằng mọi chunk xuất hiện ở hai danh sách đều thắng; kết quả vẫn phụ thuộc các hạng cụ thể.

### 8.2. Code minh họa

```python
def rrf(rank_lists, c=60, top_n=5):
    scores = {}
    for ranked in rank_lists:
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = (
                scores.get(chunk_id, 0.0) + 1.0 / (c + rank)
            )
    return sorted(scores, key=scores.get, reverse=True)[:top_n]
```

Dictionary `scores` cộng điểm theo cùng `chunk_id`, nên một chunk xuất hiện ở nhiều danh sách được gộp thành một kết quả. Mỗi danh sách đầu vào nên có ID duy nhất; các bản sao nội dung có ID khác nhau không tự được loại bỏ chỉ nhờ RRF.

## 9. Reranking: Tìm đủ rồi mới đọc kỹ để xếp đúng

Sau hybrid search, hệ thống có thể vẫn có hàng chục ứng viên. Đưa tất cả vào context vừa đắt vừa nhiễu. Ta cần một tầng đọc kỹ các ứng viên để xếp lại: **reranker**.

Phân công hai tầng:

> **Retrieval ưu tiên tìm đủ ứng viên; reranking ưu tiên xếp đúng trong số đã tìm.**

Một cascade minh họa:

| Tầng | Công việc | Quy mô minh họa |
|---|---|---|
| Kho dữ liệu | Chứa toàn bộ chunk | 10.000 |
| Dense + BM25 | Mỗi bên lấy dư ứng viên | 50 + 50 lượt kết quả |
| RRF và chọn ứng viên | Gộp ID, hợp nhất hạng, giữ tập cần rerank | Khoảng 40 |
| Reranker | Chấm lại mức liên quan | Giữ 3-5 |
| Prompt assembly | Đưa bằng chứng được chọn vào context | Trong ngân sách token |

Các số trên là ví dụ, không phải định luật. Hai danh sách 50 phần tử có hợp của chúng từ 50 đến 100 ID; để còn 40 cần thêm bước chọn top sau hợp nhất, không thể chỉ “bỏ trùng”.

### 9.1. Bi-encoder và cross-encoder khác nhau thế nào?

Với tìm vector, query và chunk được mã hóa riêng rồi so vector. Embedding của chunk có thể tính trước, nên tìm kiếm nhanh.

**Cross-encoder** đọc cặp `(query, chunk)` cùng lúc rồi trả điểm liên quan. Chẳng hạn:

```text
[CLS] CLO G3.3 nói gì? [SEP] CLO G3.3: Xây dựng pipeline RAG... [SEP]
```

Do câu hỏi và chunk cùng đi qua model, các token có thể tương tác trực tiếp. Với kiến trúc encoder ghép chuỗi điển hình, sự tương tác này diễn ra qua self-attention trên chuỗi chung; không nhất thiết là một khối cross-attention riêng.

Cross-encoder ở đây được dùng để **chấm điểm cặp**, không tạo bộ vector tài liệu để lưu và tìm như tầng dense. Đọc từng cặp đắt hơn nên chỉ áp dụng trên tập ứng viên đã thu hẹp.

### 9.2. Đọc đoạn code reranker

```python
from sentence_transformers import CrossEncoder


class CrossEncoderReranker:
    def __init__(self, model_name):
        self.model = CrossEncoder(model_name)

    def rerank(self, query, hits, top_n=5):
        if not hits:
            return []

        pairs = [(query, hit["text"]) for hit in hits]
        scores = self.model.predict(pairs)
        scored = [
            {**hit, "rerank": float(score)}
            for hit, score in zip(hits, scores)
        ]
        return sorted(
            scored, key=lambda hit: hit["rerank"], reverse=True
        )[:top_n]
```

Code tạo các cặp, lấy một điểm cho mỗi cặp, gắn điểm vào hit rồi sắp giảm dần. Nó giả định model trả một điểm vô hướng cho mỗi cặp và điểm cao hơn nghĩa là liên quan hơn.

Tài liệu nhắc các model đa ngôn ngữ như `mmarco-mMiniLMv2` hoặc `bge-reranker-v2-m3` khi xử lý tiếng Việt. Đây là những ví dụ trong slide; chất lượng phải được đo trên dữ liệu cụ thể.

Demo dùng Gemini chấm điểm các ứng viên cũng đóng vai trò reranker, nhưng không vì vậy mà Gemini trở thành cùng kiến trúc cross-encoder chuyên dụng. Điểm giống nhau là cùng đánh giá mức liên quan của cặp câu hỏi - đoạn nguồn.

**Giới hạn quan trọng:** Reranker không thể đưa lên đầu một chunk chưa từng được retrieval lấy về. Vì thế, lấy ứng viên quá ít có thể làm mất đáp án trước khi bước đọc kỹ bắt đầu.

## 10. Query transformation: Câu hỏi cũng có thể cần xử lý

Đôi khi nguồn đã tốt nhưng truy vấn mơ hồ, thiếu ngữ cảnh hoặc chứa nhiều nhiệm vụ. Query transformation điều chỉnh truy vấn trước hoặc trong quá trình tìm.

| Kỹ thuật | Cơ chế | Ví dụ |
|---|---|---|
| Query rewriting | Viết lại rõ nghĩa, giữ ý định | Từ “nó refresh kiểu gì?” sang câu hỏi rõ về cơ chế refresh token của service đang nói tới |
| Multi-query | Sinh nhiều cách diễn đạt rồi tìm và hợp nhất | “làm mới token”, “refresh access token”, “session renewal” |
| Step-back | Tìm thêm ở mức khái niệm rộng hơn | Tìm vòng đời session để hiểu một lỗi refresh cụ thể |
| HyDE | Sinh một văn bản trả lời giả định rồi dùng biểu diễn của nó để tìm | Tạo mô tả kỹ thuật giả định về cơ chế refresh rồi truy xuất tài liệu có nội dung gần |
| Decomposition | Tách câu hỏi phức thành các câu đơn | Tìm endpoint, tham số và sự khác biệt giữa v1 với v2 theo từng phần |

Văn bản giả định của HyDE **không phải bằng chứng** và không được dùng làm nguồn cho câu trả lời cuối. Mục tiêu của nó là hỗ trợ tìm được tài liệu thật.

Mọi phép biến đổi phải giữ các ràng buộc quan trọng như phiên bản, tên hàm, mã lỗi và phủ định. Viết lại một truy vấn về `AuthTokenInvalidError` thành `AuthTokenExpiredError` là đổi câu hỏi, không phải cải thiện nó.

Các kỹ thuật này tăng số lần tìm hoặc gọi model; chỉ nên thêm khi lợi ích được đo rõ.

## 11. Grounding và citation: Tìm đúng chưa phải đã trả lời đúng

### 11.1. Grounding là bám bằng chứng

**Grounding** yêu cầu những khẳng định trong câu trả lời được hỗ trợ bởi context cung cấp.

Giả sử tài liệu chỉ nói endpoint cần `session_id` và `refresh_token`. Model không được tự thêm “hàm có khóa nội bộ nên thread-safe” nếu nguồn không chứng minh điều đó.

Cần một **escape hatch**, tức đường thoát cho trường hợp thiếu bằng chứng:

> Không đủ căn cứ trong tài liệu được cung cấp.

Không có đường thoát rõ, model có thể cố hoàn thành câu trả lời dù context thiếu. Có context không đồng nghĩa có **đủ** context: các đoạn có thể liên quan nhưng bỏ mất điều kiện, thiếu phần kết luận hoặc mâu thuẫn nhau.

Slide dẫn một nghiên cứu về sufficient context, trong đó tỷ lệ trả lời sai của cấu hình Gemma được nêu tăng từ 10,2% khi không có context lên 66,1% với context không đủ. Đây là số liệu của thiết lập nghiên cứu được dẫn, không phải tỷ lệ chung của mọi RAG. Ý nghĩa thiết kế là phải đánh giá **độ đủ của bằng chứng**, không chỉ sự hiện diện của tài liệu.

### 11.2. Năm quy tắc bám nguồn

1. Chỉ đưa ra khẳng định được tài liệu cung cấp hỗ trợ; không bổ sung chi tiết nghiệp vụ từ trí nhớ.
2. Gắn mã trích dẫn vào từng khẳng định có nội dung cần kiểm chứng.
3. Nếu thiếu căn cứ, nói rõ thiếu căn cứ thay vì đoán.
4. Khi nguồn mâu thuẫn, nêu sự khác biệt cùng version và status.
5. Không dùng tài liệu deprecated như hướng dẫn hiện hành; chỉ dùng khi ngữ cảnh lịch sử hoặc so sánh yêu cầu.

Hai quy tắc cuối phụ thuộc metadata đã gắn từ pha nạp. Prompt không thể đáng tin cậy phân biệt bản cũ và bản mới nếu hệ thống đã làm mất thông tin phiên bản.

### 11.3. Citation là đường nối từ câu trả lời về nguồn

Harness có thể gán nhãn cho các chunk đưa vào prompt:

```text
[S1] docs/api.md, API v2 / Refresh, commit a3f91c2
[S2] src/session.py, dòng 118-173, commit a3f91c2
```

Model trả lời:

> Client gọi `POST /v2/sessions/refresh`, với `session_id` và `refresh_token`. [S1]

Harness giữ ánh xạ `S1 → chunk_id → nguồn, vị trí, phiên bản`. Người dùng có thể mở đúng phần nguồn thay vì chỉ thấy một tên file mơ hồ.

Citation tăng tính minh bạch nhưng **có dấu nguồn chưa đủ chứng minh câu đúng**. Model có thể bịa ID hoặc gắn một ID thật vào khẳng định mà nguồn không hỗ trợ.

### 11.4. Kiểm chứng hai lớp

| Lớp | Câu hỏi | Cách kiểm |
|---|---|---|
| Citation existence | ID có nằm trong tập nguồn thực sự đưa vào prompt không? | Đối chiếu tập ID bằng chương trình |
| Citation support / entailment | Đoạn được dẫn có chứng minh khẳng định không? | Đối chiếu nội dung, quy tắc, đánh giá hoặc kiểm duyệt phù hợp |

Ví dụ prompt chỉ có S1 và S2 nhưng model dẫn S3: kiểm ID có thể bắt ngay. Nếu model dẫn S1 cho khẳng định thread-safe mà S1 không nói đến, ID tồn tại nhưng citation vẫn sai về nội dung.

**Entailment** ở đây là quan hệ “nguồn có đủ căn cứ để suy ra mệnh đề hay không”. Những khẳng định thiếu căn cứ phải được sửa, loại bỏ hoặc đánh dấu chưa xác minh.

## 12. Đánh giá RAG: Tách chất lượng tìm và chất lượng trả lời

Nếu chỉ nhìn câu trả lời cuối, ta không biết sai do không tìm được nguồn hay do model đọc sai nguồn. Vì vậy cần đo từng tầng.

### 12.1. Golden dataset: Bộ câu hỏi có đáp án đối chiếu

Golden dataset chứa câu hỏi và nhãn do người kiểm tra, như chunk, dòng, phiên bản và thông tin nào là đúng. Với hệ thống nhỏ, tài liệu gợi ý bắt đầu từ khoảng 20-30 câu, gồm:

- Câu hỏi khái niệm, dùng cách diễn đạt tự nhiên.
- Câu hỏi định danh: tên lỗi, hàm, endpoint, mã như G3.3.
- Câu bẫy: nguồn cũ, phủ định, thông tin mâu thuẫn hoặc điều kiện dễ nhầm.
- Khoảng 3-5 câu **không có đáp án trong kho** để kiểm tra khả năng không đoán.

Tỷ lệ một phần ba cho các nhóm trong slide là gợi ý xây tập đa dạng, không phải một tiêu chuẩn thống kê bắt buộc. Một bộ nhỏ có ích để phát hiện lỗi và so cấu hình ban đầu, chưa đại diện chắc chắn cho toàn bộ truy vấn thực tế.

Nhãn cũng cần phân biệt nguồn đúng hiện hành với nguồn chỉ nói về lịch sử. Nếu hỏi “hiện tại dùng endpoint nào?” mà nhãn coi tài liệu deprecated là đúng, phép đo sẽ khuyến khích hành vi sai.

### 12.2. Ba chỉ số cho bước tìm tài liệu

Gọi `R(q)` là tập chunk liên quan được gán nhãn cho câu hỏi `q`, `T_k(q)` là top-k lấy về.

**Recall@k:** Đã thu hồi được bao nhiêu trong số các chunk liên quan?

\[
\operatorname{Recall@k}(q)=\frac{|R(q)\cap T_k(q)|}{|R(q)|}
\]

Nếu chỉ có một chunk đáp án được gán nhãn, Recall@k của từng câu bằng 1 khi tìm thấy và bằng 0 khi không thấy. Nếu có nhiều chunk đúng, lấy được một chưa chắc Recall đã bằng 1. Một số hệ thống báo riêng Hit@k - có ít nhất một kết quả đúng - nên phải thống nhất định nghĩa.

**Precision@k:** Trong các chunk lấy về, có bao nhiêu chunk hữu ích?

\[
\operatorname{Precision@k}(q)=\frac{|R(q)\cap T_k(q)|}{k}
\]

Công thức trên giả định trả đủ k phần tử. Nếu trả ít hơn, cần công bố quy ước mẫu số nhất quán.

**MRR - Mean Reciprocal Rank:** Kết quả đúng đầu tiên thường đứng ở đâu?

\[
\operatorname{MRR}=\frac{1}{N}\sum_{i=1}^{N}\frac{1}{r_i}
\]

`r_i` là hạng đúng đầu tiên của câu hỏi thứ i; nếu không tìm thấy trong phạm vi đánh giá thì đóng góp bằng 0. Khi chỉ chấm trong top-k, thường gọi MRR@k.

#### Ví dụ

| Hạng | Kết quả | Đánh giá |
|---|---|---|
| 1 | API v1 đã deprecated | Không phù hợp câu hỏi hiện hành |
| 2 | API v2: endpoint refresh | Đúng |
| 3 | Hàm refresh trong source code | Hữu ích |
| 4 | ADR v1 đã bị thay thế | Không phù hợp |
| 5 | README không nói rõ refresh | Không hữu ích |

Nếu golden dataset có đúng hai chunk liên quan là hạng 2 và 3:

- Recall@5 = `2/2 = 1`.
- Precision@5 = `2/5 = 0,4`.
- Reciprocal rank của câu này = `1/2 = 0,5`.

MRR là trung bình reciprocal rank trên nhiều câu hỏi. Trong trường hợp chỉ có một câu, giá trị trung bình bằng 0,5.

**Recall thấp:** Thiếu bằng chứng ngay từ đầu, reranker không thể cứu chunk vắng mặt. **Precision thấp:** Có thể đã tìm thấy đáp án nhưng context còn nhiều nhiễu. **MRR thấp:** Đáp án có mặt nhưng bị chôn dưới nhiều kết quả khác.

### 12.3. Ba chỉ số cho câu trả lời

**Faithfulness:** Tỷ lệ mệnh đề trong câu trả lời được context chứng thực.

\[
\operatorname{Faithfulness}=\frac{\text{Số mệnh đề có căn cứ trong context}}{\text{Tổng số mệnh đề được đánh giá}}
\]

Ví dụ context nói Einstein sinh ngày 14/3/1879 tại Đức, nhưng câu trả lời nói:

> Einstein sinh tại Đức vào ngày 20/3/1879.

Nếu tách thành hai mệnh đề - nơi sinh và ngày sinh - thì một mệnh đề được hỗ trợ, một mệnh đề mâu thuẫn. Faithfulness theo cách tách này là `1/2 = 0,5`.

Việc tách mệnh đề và đánh giá hỗ trợ cần một phương pháp nhất quán; một evaluator dùng model vẫn có thể chấm sai. Faithfulness đo độ bám context, không tự chứng minh context đúng với thế giới hoặc còn hiệu lực.

**Citation existence:** Các mã trích dẫn có thật trong tập nguồn đã cấp hay không. Tài liệu đặt yêu cầu không chấp nhận mã bịa. Nhưng existence đạt 100% vẫn chưa bảo đảm mọi citation hỗ trợ đúng nội dung; cần đo citation support/accuracy theo định nghĩa rõ.

**Abstention trên câu không có đáp án:** Trong những câu không đủ bằng chứng, hệ thống từ chối đúng bao nhiêu?

```text
Có 5 câu không có đáp án trong kho.
Hệ thống từ chối đúng 4 câu.
Tỷ lệ từ chối đúng trên nhóm này = 4/5 = 0,8.
```

Cần nói rõ đây là phép đo trên nhóm không có đáp án. Tỷ lệ từ chối chung trên mọi câu là một phép đo khác. Đồng thời phải kiểm tra hệ thống có từ chối nhầm những câu trả lời được hay không; một hệ thống luôn nói “không biết” không phải RAG tốt.

### 12.4. Đọc một câu trả lời bằng các chỉ số

Giả sử context chỉ có S1 và S2, model trả:

1. Endpoint là `POST /v2/sessions/refresh`. [S1]
2. Request cần `session_id` và `refresh_token`. [S1]
3. Hàm dùng khóa nội bộ và thread-safe. [S3]

Nếu hai ý đầu có trong nguồn còn ý thứ ba không có:

- Faithfulness theo ba ý này: `2/3`.
- Citation existence: thất bại vì S3 không được cấp.
- Dù retrieval đã lấy được nguồn đúng, bước sinh vẫn sai.

Đó là lý do phải đánh giá cả **bước tìm** và **bước trả lời**.

## 13. Bốn kiểu lỗi và cách chẩn đoán

| Kiểu lỗi | Dấu hiệu | Kiểm tra chính | Hướng sửa |
|---|---|---|---|
| **Miss** | Chunk đúng không nằm trong tập ứng viên | Recall@k | Sửa chunking/query, thêm BM25, tăng số ứng viên hợp lý, bổ sung ngữ cảnh |
| **Wrong chunk** | Nhiều đoạn nhiễu, trùng hoặc sai phạm vi | Precision@k và kiểm kết quả | Lọc metadata, giảm trùng, rerank, tổ chức parent-child |
| **Nguồn mâu thuẫn** | Bản cũ và mới bị trộn như cùng hiệu lực | Các câu hỏi về phiên bản, trạng thái | Đồng bộ index, upsert đúng phạm vi, lọc version/status |
| **Ảo giác dù có nguồn** | Chunk đúng đã có nhưng model vẫn thêm chi tiết sai | Faithfulness, citation support, abstention | Cải thiện grounding, escape hatch, kiểm mệnh đề với nguồn |

**Parent-child retrieval** là cách tìm bằng các đoạn con nhỏ để định vị chính xác, rồi lấy thêm phần cha phù hợp để giữ ngữ cảnh. Nó giúp tránh việc chunk nhỏ chỉ có một mẩu thông tin rời rạc; vẫn phải giới hạn context được mở rộng.

Một trình tự gỡ lỗi dễ dùng:

1. Kho đã có tài liệu đáp án đúng phiên bản chưa?
2. Chunk đáp án có xuất hiện trong ứng viên ban đầu không?
3. Nó có bị mất khi hợp nhất, lọc hoặc rerank không?
4. Nó có thực sự được đưa vào prompt không?
5. Model có trả lời đúng nội dung đã đọc không?
6. Mã nguồn và sự hỗ trợ của trích dẫn có được kiểm tra không?

Trình tự này tránh việc sửa prompt liên tục trong khi lỗi thực ra là nguồn chưa được nạp hoặc chunk đã bị loại trước khi model nhìn thấy.

### 13.1. So sánh cấu hình bằng số liệu

Có thể xây các mức tăng dần:

| Cấu hình | Nội dung |
|---|---|
| A | Baseline: vector search, chunk theo độ dài |
| B | Chia theo cấu trúc và thêm metadata |
| C | B cộng BM25 và RRF |
| D | C cộng reranker |

Theo dõi Recall@5, Recall@20, Precision hoặc MRR, Faithfulness, chất lượng citation, từ chối đúng và latency p50. **Latency p50** là trung vị thời gian xử lý: khoảng một nửa lượt chạy không vượt giá trị đó.

Không cần điền số giả; chạy cùng bộ câu hỏi rồi đo. Nếu muốn xác định tác dụng của một thay đổi, giữ những yếu tố khác ổn định. B đã thay cả cấu trúc chunk lẫn metadata nên nếu cần biết tác dụng riêng của từng phần, phải tách thêm thí nghiệm.

Reranker có thể tăng chất lượng nhưng làm chậm; tăng ứng viên có thể tăng recall nhưng tăng chi phí. Cấu hình tốt là cấu hình phù hợp chất lượng, độ trễ và ngân sách của hệ thống.

## 14. Từ RAG cố định đến retrieval trong agent

### 14.1. Ba cách tổ chức

| Cách | Hành vi |
|---|---|
| RAG cơ bản | Một lượt tìm, chọn context và trả lời theo pipeline định sẵn |
| Just-in-time retrieval | Ban đầu giữ chỉ dẫn, tên file hoặc vị trí; khi cần mới đọc nội dung chi tiết |
| Agentic retrieval | Agent chọn công cụ, tham số và có thể tìm tiếp dựa trên bằng chứng vừa nhận |

Ví dụ agent cần trả lời vì sao refresh token thất bại:

1. Tìm API docs để biết đầu vào và trạng thái lỗi.
2. Nếu chưa đủ, tìm hàm xử lý trong source code.
3. Nếu gặp khác biệt phiên bản, đọc ADR hoặc issue liên quan.
4. Chỉ kết luận phần nào đã có căn cứ; phần chưa rõ phải nói rõ.

Điểm mới là retrieval trở thành **một hành động trong vòng lặp**, không còn chỉ là một chặng cố định trước khi gọi model.

### 14.2. Đóng gói retrieval thành tool

Dưới đây là đoạn minh họa cùng ý tưởng với slide. Nó giả định `store` đã được nạp và cấu hình tương thích:

```python
from langchain_core.tools import tool


@tool
def search_codebase(query: str, source_type: str = "any", k: int = 5) -> str:
    """Tìm trong tài liệu kỹ thuật và mã nguồn payment-service."""
    filters = None if source_type == "any" else {"source_type": source_type}
    results = store.similarity_search(query, k=k, filter=filters)
    return "\n\n".join(
        f"[{d.metadata['chunk_id']}] {d.metadata['path']}\n{d.page_content}"
        for d in results
    )
```

- `query`: Nội dung cần tìm.
- `source_type`: Thu hẹp sang code, API docs hoặc loại nguồn phù hợp.
- `k`: Số chunk lấy về.
- Kết quả chứa cả ID, đường dẫn và nội dung để giữ liên hệ với nguồn.

Sau đó, tool có thể được đưa vào danh sách công cụ của agent, như ví dụ `create_agent(..., tools=[search_codebase])` trong tài liệu.

Đoạn này mới dùng similarity search để minh họa cách đóng gói. Muốn dùng hybrid và reranking, cần đưa pipeline đó vào bên trong tool. Tool retrieval cũng nên phân biệt kết quả rỗng với lỗi công cụ, giới hạn k và trả đủ metadata phục vụ kiểm chứng.

### 14.3. Agentic retrieval vẫn phải có điều kiện dừng

“Lặp đến khi đủ căn cứ” chưa phải một điều kiện dừng có thể vận hành nếu không xác định cách kiểm tra và giới hạn.

Harness cần quản lý:

- Đã có bằng chứng cho những phần nào của câu hỏi.
- Những nguồn và truy vấn đã thử.
- Các kết quả có mâu thuẫn hoặc thiếu phiên bản không.
- Số vòng, thời gian, token và chi phí còn lại.
- Khi nào tìm tiếp, hỏi lại hoặc trả lời rằng chưa đủ căn cứ.

Agent có thể quyết định tìm tiếp, nhưng không được tự xem cảm giác “đã đủ” là bằng chứng cho mọi khẳng định. Nguyên tắc kiểm nguồn và citation vẫn áp dụng như trong RAG cố định.

## 15. Nối toàn bộ bài bằng một lượt hỏi đáp

Với câu hỏi **“Endpoint hiện tại dùng để làm mới token là gì?”**, một hệ thống được thiết kế tốt có thể hoạt động như sau:

1. **Trước lượt hỏi:** API docs và source code đã được nạp, chia theo cấu trúc, lưu version/status và embedding tương thích.
2. **Hiểu truy vấn:** Giữ ý định hỏi bản hiện hành; làm rõ phiên bản nếu ngữ cảnh chưa xác định.
3. **Tìm ứng viên:** Dense tìm theo nghĩa “refresh token”; BM25 giữ tín hiệu tên và đường dẫn chính xác.
4. **Hợp nhất và rerank:** RRF hợp nhất hạng, reranker chọn các đoạn liên quan nhất; loại nguồn sai hiệu lực theo chính sách truy vấn.
5. **Dựng context:** Đưa các đoạn cần thiết vào prompt cùng ID và vị trí nguồn, trong ngân sách context.
6. **Sinh câu trả lời:** Nêu endpoint và chi tiết có trong nguồn, gắn citation cho từng khẳng định.
7. **Kiểm chứng:** ID phải thuộc context, nguồn phải hỗ trợ nội dung, không dùng bản cũ như bản mới.
8. **Bàn giao:** Nếu thiếu bằng chứng thì nói thiếu; nếu là agent và còn hướng tìm hợp lý trong giới hạn thì tìm tiếp.

Cách nhìn này cho thấy chất lượng RAG phụ thuộc cả chuỗi. Chunk tốt nhưng query sai vẫn có thể tìm nhầm. Retrieval tốt nhưng metadata thiếu vẫn có thể chọn bản cũ. Context đúng nhưng không kiểm câu trả lời vẫn có thể sinh thêm thông tin không có căn cứ.

## 16. Những ý cần nhớ

- **RAG chọn tri thức ngoài để model đọc trước khi trả lời. Knowledge Harness kiểm soát quá trình chọn và kiểm chứng đó.**
- **Chuẩn bị dữ liệu quyết định chất lượng bằng chứng:** giữ cấu trúc, chia chunk hợp lý, gắn metadata và cập nhật không tạo bản trùng.
- **Vector mạnh về nghĩa, BM25 mạnh về từ vựng.** Hybrid kết hợp hai phía; RRF hợp nhất theo hạng; reranker đọc kỹ các ứng viên đã tìm.
- **Grounding khác citation:** grounding là nội dung có căn cứ; citation chỉ đường về căn cứ. Cần kiểm cả ID tồn tại lẫn nguồn có thực sự hỗ trợ ý được nói.
- **Đánh giá riêng bước tìm và bước trả lời**, có câu không đáp án, câu định danh và câu về phiên bản.
- **Agent có thể tìm nhiều lượt, nhưng phải có ngân sách và điều kiện dừng.** Thiếu bằng chứng thì báo thiếu, không lấp chỗ trống bằng suy đoán.
