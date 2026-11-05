# Bài giảng: Đầu ra có cấu trúc và Tool Calling

*Từ tài liệu “Các nguyên lý cơ bản của LLM-powered app”. Bài giảng chỉ tập trung vào Structured Output và Function Calling / Tool Use. Các kiến thức về prompt, context và agent chỉ được nhắc khi cần để giải thích hai phần này; không gồm bài tập.*

## 1. Vấn đề xuất phát: Con người hiểu câu trả lời, nhưng code cần một interface rõ

Giả sử ta xây ứng dụng **Issue Triage**: nhận mô tả lỗi, phân loại mức độ nghiêm trọng và xác định nhóm xử lý. Trong ví dụ của tài liệu, mức ưu tiên gồm P0, P1, P2, P3; P0 nghiêm trọng nhất. Tiêu chí cụ thể phải do tổ chức quy định.

Model có thể trả:

> Đây là vấn đề nghiêm trọng, có thể là P0 hoặc P1 tùy phạm vi ảnh hưởng.

Người đọc hiểu rằng còn thiếu thông tin, nhưng chương trình không có một giá trị severity xác định để xử lý.

Cách đọc chuỗi như sau rất dễ sai:

```python
if "P0" in response:
    notify_incident_team()
```

Vì các câu sau đều chứa P0:

```text
Sự cố được phân loại P0.
Không phải P0; chỉ là P3.
Chưa đủ thông tin để kết luận P0 hay P1.
```

Kiểm substring không hiểu phủ định hay mức độ chắc chắn. Regex có thể bắt một mẫu chữ, nhưng không giải quyết triệt để việc suy ra ý định từ văn bản tự do.

Tương tự, code mong đúng nhãn `tech`, nhưng model lại trả “Văn bản này thuộc tech vì nói về công nghệ”. Nội dung có thể hợp lý với người đọc, song không khớp interface mà code đang chờ.

**Hướng thiết kế:** Thay vì để code đoán ý từ một đoạn văn, hãy yêu cầu model trả dữ liệu theo một hợp đồng rõ ràng.

## 2. Structured output là gì?

**Structured output - đầu ra có cấu trúc** là đầu ra tuân theo cấu trúc đã định trước: có những trường nào, kiểu dữ liệu gì và tập giá trị nào được chấp nhận.

Ví dụ:

```json
{
  "status": "classified",
  "severity": "P1",
  "component": "payment",
  "needs_urgent_response": true,
  "reason": "Ảnh hưởng một nhóm giao dịch thanh toán theo tiêu chí phân loại đã cung cấp."
}
```

Giá trị P1 ở đây chỉ minh họa hình dạng dữ liệu, không phải kết luận cho mọi lỗi thanh toán.

Ứng dụng có thể đọc trường `severity` trực tiếp sau kiểm tra, thay vì tìm chuỗi P1 trong đoạn giải thích.

### 2.1. Ba mức đúng cần phân biệt

| Mức | Câu hỏi | Ví dụ lỗi |
|---|---|---|
| **Đúng cú pháp** | Có parse được JSON không? | Dấu phẩy thừa, thiếu dấu ngoặc, dùng nháy đơn |
| **Đúng schema** | Có đúng trường, kiểu, enum và ràng buộc đã khai báo không? | `severity="p0"`, thiếu `status`, boolean thành chuỗi |
| **Đúng nội dung / nghiệp vụ** | Dữ liệu có phản ánh issue và quy tắc thực tế không? | Lỗi màu icon nhưng bị xếp P0 |

Một JSON parse được chưa chắc đúng schema. Một object đúng schema chưa chắc phân loại đúng sự cố.

### 2.2. JSON là dữ liệu, không phải lời giải thích về dữ liệu

Ví dụ JSON hợp lệ:

```json
{"needs_urgent_response": true, "severity": null}
```

Cần phân biệt:

- `true` là boolean JSON; `"true"` là chuỗi.
- `null` là giá trị rỗng có chủ đích; `"null"` là chuỗi chữ.
- Trong Python, các giá trị tương ứng là `True` và `None`.
- JSON không cho comment hoặc dấu phẩy thừa theo cú pháp chuẩn.

Nếu model bọc JSON bằng câu “Đây là kết quả:” hoặc đặt trong code fence Markdown, toàn bộ response không còn là một chuỗi JSON thuần để đưa thẳng vào parser. Structured-output API có thể trả sẵn dữ liệu đã parse; ứng dụng nên sử dụng đúng giao diện mà SDK cung cấp.

## 3. Đọc JSON Schema của IssueTriage

**JSON Schema** mô tả những object nào được chấp nhận. Schema trong tài liệu có dạng:

```json
{
  "type": "object",
  "properties": {
    "status": {
      "type": "string",
      "enum": ["classified", "insufficient_data", "out_of_scope"]
    },
    "severity": {
      "type": ["string", "null"],
      "enum": ["P0", "P1", "P2", "P3", null]
    },
    "component": {
      "type": ["string", "null"]
    },
    "needs_urgent_response": {
      "type": "boolean"
    },
    "reason": {
      "type": "string"
    }
  },
  "required": [
    "status",
    "severity",
    "component",
    "needs_urgent_response",
    "reason"
  ],
  "additionalProperties": false
}
```

### 3.1. `type`: Quy định loại dữ liệu

`"type": "object"` yêu cầu kết quả là object, không phải một chuỗi hay mảng.

Trong `properties`, mỗi trường có kiểu riêng:

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `status` | String với enum | Kết quả thuộc trạng thái nào |
| `severity` | String hoặc null | Mức ưu tiên, hoặc chưa có giá trị |
| `component` | String hoặc null | Thành phần liên quan, hoặc chưa xác định |
| `needs_urgent_response` | Boolean | Có cần phản ứng khẩn theo chính sách không |
| `reason` | String | Giải thích ngắn dựa trên issue |

### 3.2. `enum`: Thu hẹp tập giá trị

Khai báo string chỉ nói giá trị phải là chuỗi. `enum` nói thêm chuỗi nào được chấp nhận.

```text
"P0"  → nằm trong tập cho phép.
"p0"  → khác chữ hoa/chữ thường, không nằm trong tập.
"P9"  → không nằm trong tập.
null  → được cho phép ở severity.
```

Enum giúp code không phải xử lý vô số cách viết như “critical”, “rất nghiêm trọng”, “ưu tiên số không” nếu interface chỉ hỗ trợ P0-P3.

### 3.3. `required`: Bắt buộc xuất hiện trường

Danh sách `required` yêu cầu cả năm trường phải có mặt.

**Bắt buộc có trường khác với bắt buộc có giá trị khác null.**

```json
{"severity": null}
```

đã có trường `severity`, còn:

```json
{}
```

thì thiếu trường đó. Với schema đầy đủ ở trên, cả hai ví dụ riêng lẻ đều còn thiếu những trường bắt buộc khác; ở đây ta chỉ so sánh sự có mặt của `severity`.

Một trường có thể vừa required, vừa nullable. Điều đó thể hiện yêu cầu “hãy nói rõ chưa biết”, thay vì im lặng không trả trường.

### 3.4. `additionalProperties: false`: Không nhận trường ngoài hợp đồng

Nếu model thêm `"owner": "checkout-platform"` vào object IssueTriage này, schema không chấp nhận vì chưa khai báo `owner`.

Muốn có thông tin owner, ứng dụng cần định nghĩa thêm trường hoặc một schema bao ngoài phù hợp; không nên âm thầm coi mọi field model tự thêm là hợp lệ.

Tương tự, mặc dù `reason` là string, schema hiện tại vẫn cho phép chuỗi rỗng. Nếu cần lý do không rỗng, phải thêm ràng buộc hoặc kiểm tra tương ứng.

## 4. Thiết kế trạng thái thiếu dữ liệu: Cho phép model không đoán

Schema chỉ có severity P0-P3 sẽ tạo áp lực phải chọn một nhãn, kể cả khi issue quá mơ hồ.

Ví dụ:

> Thanh toán bị lỗi, xem giúp.

Chưa biết lỗi ở mọi giao dịch hay một thiết bị, có workaround không, đang xảy ra hay đã hết. Một kết quả có thể là:

```json
{
  "status": "insufficient_data",
  "severity": null,
  "component": "payment",
  "needs_urgent_response": false,
  "reason": "Chưa rõ phạm vi ảnh hưởng, thời điểm và khả năng tái hiện."
}
```

`false` trong ví dụ chỉ minh họa một quyết định theo giả định; hệ thống không nên mặc định “thiếu dữ liệu nghĩa là không khẩn”. Có trường hợp mô tả chưa đủ để gán severity nhưng vẫn cần người phụ trách kiểm tra ngay.

Ba trạng thái giải quyết ba việc khác nhau:

| Trạng thái | Cách hiểu | Hướng xử lý điển hình |
|---|---|---|
| `classified` | Đủ căn cứ để gán nhãn theo quy tắc | Tiếp tục routing hoặc xử lý nghiệp vụ |
| `insufficient_data` | Có liên quan nhưng thiếu dữ liệu | Hỏi bổ sung hoặc chuyển người kiểm tra |
| `out_of_scope` | Ngoài loại nhiệm vụ hoặc phạm vi ứng dụng | Báo giới hạn, điều hướng nếu phù hợp |

**Thiếu dữ liệu không phải output hỏng schema.** Nó là một kết quả nghiệp vụ hợp lệ nếu được mô hình hóa từ đầu.

### 4.1. Schema ban đầu chưa kiểm được mọi quan hệ giữa field

Object sau vẫn có thể hợp lệ theo schema ban đầu:

```json
{
  "status": "classified",
  "severity": null,
  "component": "payment",
  "needs_urgent_response": true,
  "reason": "Chưa xác định mức độ."
}
```

Từng field đều đúng kiểu và enum, nhưng `classified` đi với severity null có thể mâu thuẫn chính sách ứng dụng.

Cần thêm **ràng buộc liên trường**. Ví dụ một chính sách thiết kế:

- `classified` phải có severity.
- `insufficient_data` và `out_of_scope` không gán severity, tức dùng null.

Đây là quy tắc bổ sung cho bài giảng, không phải điều schema gốc tự động bảo đảm. Có thể thực thi bằng validator ứng dụng hoặc khả năng schema được môi trường hỗ trợ.

## 5. Prompt-only và constrained output

### 5.1. Prompt-only: Yêu cầu bằng lời

Ta có thể viết:

> Chỉ trả JSON theo schema đã cung cấp, không thêm văn bản.

Model vẫn có thể thêm prose, bọc code fence, thiếu field, sai enum hoặc sai kiểu. Prompt có tác dụng định hướng, nhưng không phải một parser hay validator.

Few-shot có thể minh họa format, nhưng không nên dùng nhiều ví dụ chỉ để thay thế cơ chế schema nếu API đã có hỗ trợ phù hợp.

### 5.2. Constrained output: Ràng buộc theo schema

Một số API có chế độ structured output với schema. Ở mức ý tưởng, cơ chế sinh được giới hạn để đầu ra phù hợp cấu trúc được hỗ trợ, mạnh hơn việc chỉ dặn “hãy trả JSON”.

Cần phân biệt:

| Cơ chế | Mức yêu cầu |
|---|---|
| Prompt-only | Viết yêu cầu format trong prompt |
| Chế độ JSON nếu API có | Nhắm tới đầu ra JSON hợp lệ theo cơ chế đó |
| Structured output theo schema | Nhắm tới cấu trúc, kiểu và ràng buộc schema được hỗ trợ |

Tên gọi và bảo đảm cụ thể tùy API/model. Không phải mọi JSON Schema đều được hỗ trợ; không nên đưa toàn bộ schema phức tạp vào rồi mặc định API sẽ thực thi mọi keyword.

Trong thiết kế thực tế còn phải xử lý response bị cắt do giới hạn output, lỗi API hoặc trường hợp model từ chối. Các tình huống đó không nên bị ép thành một IssueTriage “thành công”.

### 5.3. Vì sao vẫn validate ở application?

Ứng dụng cần có một ranh giới kiểm tra trước khi dữ liệu đi vào nghiệp vụ:

```text
Model response
→ kiểm trạng thái response
→ parse nếu cần
→ validate schema và ràng buộc ứng dụng
→ xử lý nghiệp vụ
```

Nếu một SDK đã parse và validate output giúp ta, cần hiểu nó thực sự kiểm phần nào. Những quy tắc về component tồn tại, quyền hạn hoặc tính đúng của severity vẫn cần cơ chế phù hợp.

## 6. Pydantic: Đưa hợp đồng dữ liệu vào Python

### 6.1. Đọc model trong slide

```python
from typing import Literal
from pydantic import BaseModel, Field


class IssueTriage(BaseModel):
    status: Literal["classified", "insufficient_data", "out_of_scope"]
    severity: Literal["P0", "P1", "P2", "P3"] | None = None
    component: str | None = None
    needs_urgent_response: bool = False
    reason: str = Field(description="Lý do ngắn gọn dựa trên dữ liệu issue")
```

Giải thích:

- `BaseModel` cung cấp cơ chế tạo object và runtime validation.
- `Literal[...]` giới hạn tập giá trị, tương tự enum.
- `| None` cho phép trường nhận null/None.
- `= None`, `= False` đặt giá trị mặc định khi trường bị thiếu.
- `Field(description=...)` mô tả ý nghĩa trường, có ích cho schema và model; bản thân mô tả không chứng minh lý do là đúng.

Với Pydantic v2, có thể dùng:

```python
schema = IssueTriage.model_json_schema()
triage = IssueTriage.model_validate(data)
result_dict = triage.model_dump()
result_json = triage.model_dump_json()
```

Các biến `data` phải do ứng dụng cung cấp. Nếu đầu vào là chuỗi JSON, có thể dùng `model_validate_json(raw_json)` thay vì tự parse rồi validate.

### 6.2. Điểm dễ bỏ sót: Bản Pydantic trên không hoàn toàn giống JSON Schema trước

| Điểm | JSON Schema đã trình bày | Pydantic minh họa trong slide |
|---|---|---|
| Field bắt buộc | Cả năm field đều required | Các field có default có thể được bỏ qua khi tạo object |
| Field thừa | Bị từ chối | Nếu không cấu hình khác, BaseModel thường bỏ qua field thừa |
| Chuyển kiểu | Validator theo schema kiểm kiểu JSON | Pydantic có thể chuyển một số kiểu trong chế độ không strict |
| Quan hệ giữa field | Chưa có quy tắc liên trường | Chưa có validator liên trường |

Ví dụ `bool` ở chế độ không strict có thể nhận một số biểu diễn rồi chuyển thành boolean. Nếu interface cần phân biệt chặt `true` với `"true"`, phải chọn cơ chế kiểm tra phù hợp.

Điểm quan trọng là **nullable, có default và được phép bỏ field là ba ý khác nhau**.

### 6.3. Bản minh họa chặt hơn với Pydantic v2

Đoạn dưới đây bổ sung yêu cầu không có field thừa, kiểm kiểu strict, lý do không rỗng và quy tắc liên trường đã nêu. Đây là thiết kế bổ sung để giải thích cơ chế validation.

```python
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictIssueTriage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["classified", "insufficient_data", "out_of_scope"]
    severity: Literal["P0", "P1", "P2", "P3"] | None
    component: str | None
    needs_urgent_response: bool
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_consistency(self):
        if self.status == "classified" and self.severity is None:
            raise ValueError("classified phải có severity")
        if self.status != "classified" and self.severity is not None:
            raise ValueError("Trạng thái chưa phân loại phải có severity=null")
        if not self.reason.strip():
            raise ValueError("reason không được chỉ chứa khoảng trắng")
        return self
```

Ở đây, `severity` cho phép None nhưng **không có default**, nên vẫn bắt buộc truyền trường đó. Tương tự với `component`.

Validator Python liên trường không tự động trở thành toàn bộ ràng buộc được provider thi hành khi sinh output. Vì vậy, vẫn chạy validator ở application kể cả khi đã gửi JSON Schema cho model.

### 6.4. Xử lý kết quả kiểm tra

```python
from pydantic import ValidationError


def parse_triage(raw_json: str) -> StrictIssueTriage:
    return StrictIssueTriage.model_validate_json(raw_json)


try:
    triage = parse_triage(raw_json)
except ValidationError as error:
    validation_errors = error.errors()
    # Dừng luồng dùng kết quả này để thực hiện nghiệp vụ.
    # Ghi nhận lỗi; yêu cầu sửa hoặc xử lý theo chính sách ứng dụng.
else:
    validated_result = triage.model_dump()
```

`raw_json` trong ví dụ là response do ứng dụng nhận. Khi validation thất bại, không nên tiếp tục coi dữ liệu đó là một kết quả hợp lệ. Nếu cho model sửa lại, lần sửa vẫn phải được kiểm tra lại và có giới hạn phù hợp.

### 6.5. Các cách khai báo khác

| Cách | Có tự kiểm kiểu dữ liệu lúc chạy không? | Vai trò |
|---|---|---|
| Pydantic BaseModel | Có theo cấu hình và validator | Parse, validate, sinh schema |
| TypedDict | Không | Type hint cho công cụ kiểm tra kiểu tĩnh |
| Dataclass chuẩn | Không tự enforce type annotations | Tổ chức object; có thể tự thêm kiểm tra |
| JSON Schema | Cần một validator hoặc cơ chế API thực thi | Hợp đồng dữ liệu dùng giữa nhiều ngôn ngữ |

Ví dụ `@dataclass` với trường ghi `age: int` không tự từ chối mọi chuỗi khi khởi tạo. Annotation và runtime validation không phải cùng một cơ chế.

## 7. Validation có thể làm gì, và không làm được gì?

### 7.1. Những lỗi có thể bắt theo hợp đồng đã khai báo

| Dữ liệu hoặc tình huống | Vấn đề |
|---|---|
| Thiếu `status` | Thiếu trường required |
| `severity="p0"` | Sai enum |
| `needs_urgent_response="true"` | Sai kiểu trong kiểm tra strict |
| Thêm `note` hoặc `owner` vào IssueTriage | Field ngoài schema nếu extra bị cấm |
| `classified` nhưng severity null | Sai quy tắc liên trường của bản bổ sung |

Không cần để model tự đọc và đoán các lỗi này nếu code có thể kiểm tra rõ ràng.

### 7.2. Những điều schema chưa chứng minh

Một output có thể hoàn toàn đúng schema nhưng:

- Gán P0 cho một lỗi nhỏ.
- Chọn component không tồn tại.
- Giải thích một phạm vi ảnh hưởng mà issue không đề cập.
- Ghi thông tin nghe hợp lý nhưng trái quy tắc phân loại của tổ chức.

Vì vậy có thể xem kiểm tra thành nhiều tầng:

1. Cú pháp và kiểu dữ liệu.
2. Ràng buộc giữa các field.
3. Giá trị thuộc hệ thống thật: component có tồn tại không?
4. Nội dung được bằng chứng hỗ trợ và đúng tiêu chí nghiệp vụ không?

Structured output giúp ứng dụng **kiểm soát interface**. Nó không biến model thành nguồn sự thật tuyệt đối.

## 8. Tool và function calling là gì?

Structured output trả về **dữ liệu kết quả**. Function calling cho model trả về **một yêu cầu hành động có cấu trúc**.

So sánh:

```json
{
  "severity": "P1",
  "component": "payment"
}
```

với:

```json
{
  "name": "get_component_owner",
  "arguments": {"component": "payment"}
}
```

Object thứ nhất nói “đây là dữ liệu phân loại”. Object thứ hai nói “hãy xem xét gọi hàm này với tham số này”.

**Tool** là năng lực bên ngoài được ứng dụng cung cấp cho model, chẳng hạn đọc database, tra API hoặc chạy một hàm nội bộ. **Function calling** thường chỉ cơ chế model biểu diễn lời gọi hàm có cấu trúc; **tool use** là khái niệm rộng hơn về việc sử dụng công cụ. Trong ví dụ của bài, chúng cùng nói về việc model đề xuất gọi một hàm do application quản lý.

### 8.1. Model không trực tiếp thực thi hàm

Trong luồng function calling của bài học, model không tự có quyền:

- Chạy Python trong server của ứng dụng.
- Truy cập database.
- Gọi REST API bằng thông tin xác thực của ứng dụng.
- Vượt quyền chỉ vì đã sinh tên một công cụ.

Một sản phẩm có thể cung cấp môi trường chạy code hoặc tool tích hợp, nhưng vẫn có một lớp runtime/service thực thi. **Việc sinh ra yêu cầu gọi không đồng nhất với việc hành động đã xảy ra.**

Có thể ví model như người điền phiếu đề nghị. Application kiểm phiếu, kiểm quyền, thực hiện nếu hợp lệ, rồi trả kết quả.

## 9. Một tool có những thành phần nào?

Ba phần tối thiểu để model hiểu cách gọi tool:

| Thành phần | Trả lời câu hỏi | Ví dụ |
|---|---|---|
| `name` | Gọi công cụ nào? | `get_component_owner` |
| `description` | Tool làm gì, dùng khi nào? | Tra nhóm chịu trách nhiệm cho component |
| Arguments schema | Phải truyền dữ liệu gì? | `component` là string bắt buộc |

Ngoài khai báo gửi cho model, ứng dụng còn cần **implementation** - code thật thực hiện việc tra cứu.

### 9.1. Khai báo mô tả không phải phần triển khai

Một dạng định nghĩa tool trung lập:

```json
{
  "name": "get_component_owner",
  "description": "Tra team chịu trách nhiệm cho một component đã đăng ký.",
  "parameters": {
    "type": "object",
    "properties": {
      "component": {"type": "string"}
    },
    "required": ["component"],
    "additionalProperties": false
  }
}
```

Đây là ví dụ khái niệm, không phải payload nguyên xi cho mọi provider. API có thể đặt khai báo này trong một object `function`, hoặc dùng tên trường khác.

Schema cho model biết phải truyền `component`. Nó không tự tạo database ánh xạ component sang team.

### 9.2. Khai báo bằng decorator

Ý tưởng trong slide:

```python
from langchain.tools import tool


@tool
def get_component_owner(component: str) -> str:
    """Trả về team chịu trách nhiệm cho component."""
    ...
```

Decorator hỗ trợ biến một hàm thành công cụ theo giao diện thư viện. Tên hàm, docstring và type annotations có thể được dùng để tạo metadata và schema.

Dấu `...` là phần chưa triển khai, không phải logic tra cứu thực sự. Một bản mô phỏng bằng hàm Python thuần có thể là:

```python
COMPONENT_OWNERS = {
    "payment": "checkout-platform",
    "authentication": "identity-platform",
}


def lookup_component_owner(component: str) -> dict:
    owner = COMPONENT_OWNERS.get(component)
    if owner is None:
        return {
            "status": "not_found",
            "component": component,
            "owner": None,
        }
    return {
        "status": "ok",
        "component": component,
        "owner": owner,
    }
```

Bảng ánh xạ này chỉ là dữ liệu demo. Trong ứng dụng thật, hàm có thể đọc bảng phân công hoặc API nội bộ.

Khi thay kiểu kết quả từ `str` sang object, cần cập nhật annotation và mô tả tương ứng. Annotation `-> str` đơn thuần trong Python không tự ép mọi giá trị trả về thành string.

### 9.3. Description giúp model chọn đúng tool

Tên `get_data` không giúp model hiểu nó lấy dữ liệu gì. Một mô tả rõ nên nêu:

- Tool trả loại thông tin nào.
- Đầu vào là định danh gì.
- Những giới hạn quan trọng, ví dụ chỉ tra component đã đăng ký.

Model chọn tool dựa trên thông tin được cung cấp; không nên giả định nó biết toàn bộ code phía sau.

## 10. Luồng tool calling từ đầu đến cuối

Luồng trong slide gồm năm chặng:

1. Application gửi messages và tool definitions cho model.
2. Model trả tool call.
3. Application validate rồi thực thi nếu hợp lệ và được phép.
4. Application đưa tool result trở lại model.
5. Model dùng kết quả để tạo response tiếp theo.

Có thể viết ngắn:

```text
messages + tools
→ model đề xuất tool_call
→ application kiểm tra và thực thi
→ tool_result gắn đúng lời gọi
→ model trả lời từ dữ liệu vừa nhận
```

### 10.1. Chặng 1: Application cung cấp nhiệm vụ và công cụ

Ví dụ input:

> Nút thanh toán trả HTTP 500 với mọi thẻ Visa từ 14:30. Hãy triage issue và cho biết team nào cần xử lý.

Application cung cấp quy tắc phân loại và định nghĩa `get_component_owner`. Chỉ tên tool mà không mô tả, schema hoặc implementation là chưa đủ cho toàn bộ luồng.

### 10.2. Chặng 2: Model đề xuất lời gọi

Một biểu diễn minh họa:

```json
{
  "id": "call_owner_01",
  "name": "get_component_owner",
  "arguments": {
    "component": "payment"
  }
}
```

- `name` định danh loại công cụ.
- `arguments` chứa đầu vào.
- `id` định danh **lần gọi cụ thể**.

Một số API trả `arguments` là chuỗi JSON, một số SDK parse thành object. Application phải xử lý theo đúng giao thức, không mặc định mọi response có cùng hình dạng.

### 10.3. Chặng 3: Application kiểm tra và thực thi

Application phải xác nhận tên tool hợp lệ, tham số đúng và hành động được phép. Sau đó mới gọi implementation:

```python
lookup_component_owner("payment")
```

Với dữ liệu demo, kết quả là:

```json
{
  "status": "ok",
  "component": "payment",
  "owner": "checkout-platform"
}
```

Đây là dữ liệu do công cụ trả về, không phải do model tự đặt tên team.

### 10.4. Chặng 4: Ghép result với đúng tool call

Một biểu diễn tool message thường gặp:

```json
{
  "role": "tool",
  "tool_call_id": "call_owner_01",
  "content": "{\"status\":\"ok\",\"component\":\"payment\",\"owner\":\"checkout-platform\"}"
}
```

Trong ví dụ, `content` là chuỗi chứa JSON; provider khác có thể dùng cấu trúc khác. Điểm cốt lõi là result phải liên kết với đúng ID của lời gọi.

Nếu có hai lời gọi tra owner cho payment và authentication, chỉ dựa vào tên tool là không đủ: cùng một tool được gọi với hai tham số khác nhau. ID giúp không gán nhầm kết quả, kể cả khi xử lý trả về khác thứ tự.

Lịch sử gửi lại cũng cần thể hiện lời đề xuất tool call cùng kết quả tương ứng theo yêu cầu của API. Chỉ thêm một đoạn “owner là checkout-platform” có thể làm mất cấu trúc giao thức.

### 10.5. Chặng 5: Model dùng result để hoàn thành phản hồi

Sau khi nhận kết quả thật, model có thể nói:

> Component liên quan là payment; team phụ trách được công cụ tra cứu xác nhận là checkout-platform.

Để gán severity, model vẫn cần tiêu chí phân loại và đủ dữ liệu về sự cố. Tool tra owner không chứng minh mức độ nghiêm trọng.

Nếu component không tìm thấy, model không được tự bịa owner. Nó cần báo chưa tra được hoặc yêu cầu làm rõ tùy chính sách.

### 10.6. Không phải mọi lượt model đều có tool call

Tùy yêu cầu, cấu hình và dữ liệu có sẵn, model có thể trả lời mà không gọi tool, hoặc đề xuất một hay nhiều lời gọi. Ứng dụng phải phân biệt các dạng response.

Nếu một thông tin bắt buộc phải lấy từ hệ thống thật, việc cấp tool thôi chưa đủ để bảo đảm model sử dụng nó. Có thể cần quy tắc ứng dụng kiểm tra nguồn của thông tin trước khi chấp nhận kết quả.

## 11. Tool validation: Đúng kiểu chưa chắc đúng ý nghĩa

Slide nêu trường hợp:

```json
{
  "name": "get_component_owner",
  "arguments": {"component": "payment-api-v2"}
}
```

`component` đúng kiểu string, nhưng hệ thống có thể không có component nào tên `payment-api-v2`.

### 11.1. Các tầng kiểm tra

| Tầng | Điều cần kiểm | Ví dụ |
|---|---|---|
| Tên công cụ | Có nằm trong danh sách đã đăng ký không? | Không chấp nhận tool model tự đặt tên |
| Parse arguments | Dữ liệu có đọc được thành object không? | Chuỗi JSON bị thiếu ngoặc |
| Schema | Field, kiểu, enum có hợp lệ không? | `component` bị thiếu hoặc là số |
| Ngữ nghĩa | Giá trị có tồn tại và phù hợp không? | `payment-api-v2` chưa đăng ký |
| Quyền và chính sách | Được phép thực hiện trong phiên này không? | Có quyền đọc nhưng không có quyền xóa |
| Kết quả | Tool trả trạng thái rõ và dữ liệu mong đợi không? | Timeout khác với không tìm thấy owner |

Với tập component nhỏ, có thể dùng enum. Với tập lớn hoặc thay đổi thường xuyên, cần tra registry/database và xử lý trường hợp không tồn tại.

### 11.2. Lookup không tìm thấy khác với công cụ lỗi

```json
{"status":"not_found","component":"unknown","owner":null}
```

nghĩa là truy vấn theo hợp đồng đã chạy nhưng không tìm thấy mục đó.

```json
{"status":"error","code":"service_unavailable"}
```

nghĩa là công cụ chưa tra cứu thành công. Không nên biến lỗi dịch vụ thành kết luận “component không có owner”.

Output của tool cũng nên có hợp đồng rõ, vì nó trở thành đầu vào cho lần suy luận kế tiếp.

### 11.3. Tool call không cấp thêm quyền

Tool chỉ đọc owner ít tác động hơn tool gửi email hay cập nhật database. Tuy nhiên, nguyên tắc vẫn giống nhau: quyền do application/runtime xác định.

Model có thể sinh một yêu cầu hợp lệ về cấu trúc nhưng không được phép thực hiện. Khi đó ứng dụng phải chặn hoặc đi qua cơ chế phê duyệt phù hợp **trước hành động**, không phải sau khi đã thực hiện.

## 12. Ví dụ code: Ranh giới kiểm tra và thực thi tool

Đoạn dưới minh họa một dispatcher tối thiểu cho **một tool lookup**. Nó dùng bảng demo và hàm `lookup_component_owner` ở trên, không gọi API ngoài và không phải agent hoàn chỉnh.

```python
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class OwnerArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    component: str = Field(min_length=1)


def dispatch_tool(name: str, arguments: dict) -> dict:
    if name != "get_component_owner":
        return {"status": "error", "code": "unknown_tool"}

    try:
        args = OwnerArgs.model_validate(arguments)
    except ValidationError:
        return {"status": "error", "code": "invalid_arguments"}

    if args.component not in COMPONENT_OWNERS:
        return {
            "status": "not_found",
            "component": args.component,
            "owner": None,
        }

    # Ứng dụng thực thi hàm đã đăng ký.
    return lookup_component_owner(args.component)
```

Luồng đọc code:

1. Chỉ nhận đúng tool đã cho phép, không tự tra và gọi mọi tên mà model gửi.
2. Validate arguments bằng `OwnerArgs`.
3. Kiểm component có trong registry demo hay không.
4. Gọi implementation với dữ liệu đã được kiểm tra.
5. Trả trạng thái để model hoặc application biết kết quả.

Nếu arguments từ API là chuỗi JSON, cần parse bằng JSON parser hoặc `OwnerArgs.model_validate_json` trước theo thiết kế tương ứng. **Không dùng `eval` để biến output model thành lệnh thực thi.** Tool calling là gọi các hàm đã đăng ký với dữ liệu đã kiểm tra, không phải chạy tùy ý mọi code model viết ra.

Dispatcher ở trên chưa bao gồm hệ thống quyền nhiều người dùng, timeout hay chính sách xử lý sự cố mạng; các phần đó phụ thuộc môi trường thực thi. Với tool tạo tác động bên ngoài, cần bổ sung kiểm soát phù hợp thay vì coi ví dụ lookup là đủ cho mọi tool.

## 13. Kết hợp structured output với tool calling

Hai cơ chế không đối lập. Một ứng dụng có thể dùng tool để lấy dữ liệu thật rồi yêu cầu model tạo kết quả cuối có schema.

Ví dụ luồng Issue Triage:

1. Nhận mô tả sự cố và tiêu chí phân loại.
2. Model xác định thông tin cần có, đề xuất tra owner nếu phù hợp.
3. Application validate và gọi tool.
4. Model nhận kết quả tra owner, tạo phần triage theo schema.
5. Application validate đầu ra, đối chiếu dữ liệu owner với kết quả tool.
6. Chỉ sau đó mới đưa sang routing hoặc nghiệp vụ tiếp theo.

### 13.1. Không thêm field tùy tiện vào schema cũ

Schema IssueTriage ban đầu không có `owner`. Nếu muốn trả cả triage lẫn thông tin tra cứu, có thể định nghĩa một object bao ngoài:

```json
{
  "triage": {
    "status": "insufficient_data",
    "severity": null,
    "component": "payment",
    "needs_urgent_response": true,
    "reason": "Có lỗi thanh toán đang diễn ra, nhưng chưa đủ dữ liệu để gán severity theo tiêu chí của hệ thống."
  },
  "owner_lookup": {
    "status": "ok",
    "component": "payment",
    "owner": "checkout-platform"
  }
}
```

Đây là một **interface mới**, cần schema riêng cho object ngoài và phần lookup. Nó không phải một object IssueTriage đơn lẻ.

Ví dụ cố ý không tự gán P0/P1 cho lỗi Visa vì slide chưa cung cấp đầy đủ quy tắc phân loại. Đồng thời, `needs_urgent_response=true` minh họa việc yêu cầu kiểm tra sớm dù severity chưa được xác định; đó phải là chính sách được thiết kế rõ.

### 13.2. Có thể không cần model viết lại dữ kiện tool

Nếu tool đã trả owner chính xác, ứng dụng có thể ghép trường đó trực tiếp vào kết quả cuối sau kiểm tra. Không phải mọi dữ kiện đều cần đưa qua một lượt sinh văn bản khác.

Nếu cần model giải thích bằng ngôn ngữ tự nhiên, nó có thể sử dụng tool result. Nhưng dữ kiện quan trọng vẫn nên được đối chiếu: không được biến `checkout-platform` thành một tên team khác trong lúc viết lại.

### 13.3. Dữ liệu hợp lệ chưa tự cho phép thực hiện hành động

Một triage đúng schema có `needs_urgent_response=true` không tự cho phép gửi thông báo đến bất kỳ ai. Quy tắc ứng dụng quyết định hành động nào được phép, người nhận nào hợp lệ và có cần phê duyệt không.

Tương tự, lời gọi tool đúng schema cũng chưa đủ để vượt các giới hạn này. Schema kiểm dữ liệu; quyền hạn kiểm hành động; kiểm chứng nghiệp vụ đánh giá nội dung.

## 14. Bảng phân biệt tổng hợp

| Khía cạnh | Structured output | Tool calling |
|---|---|---|
| Mục tiêu | Trả kết quả có cấu trúc | Đề xuất hành động có cấu trúc |
| Schema mô tả | Object đầu ra ứng dụng cần | Arguments cho một công cụ |
| Ví dụ | Issue được phân loại với status, severity, reason | Đề nghị tra owner cho component payment |
| Bước ứng dụng thực hiện | Parse/validate rồi sử dụng dữ liệu | Validate, kiểm quyền, thực thi hoặc từ chối |
| Có tác động bên ngoài ngay khi model sinh ra không? | Không; tác động do code dùng kết quả quyết định | Không; phải có lớp thực thi |
| Lỗi vẫn có thể xảy ra | Dữ liệu đúng schema nhưng nội dung sai | Args đúng kiểu nhưng sai định danh hoặc không có quyền |
| Có thể dùng chung không? | Có, làm output cuối sau khi lấy dữ liệu bằng tool | Có, cung cấp dữ liệu cho kết quả có cấu trúc |

### 14.1. Một function call chưa đủ để thành agent

Ứng dụng có thể có một luồng cố định: model phân tích → lookup owner → model trả kết quả. Nó vẫn có thể là một LLM-powered app theo workflow định trước.

Để có agent nhiều bước còn cần goal, vòng lặp quan sát - hành động và điều kiện dừng. Phần này chỉ là cầu nối: structured output và tool calling tạo ra những interface để code kiểm soát, chưa tự tạo toàn bộ kiến trúc agent.

### 14.2. Những điều cần nhớ

1. **Đừng điều khiển nghiệp vụ bằng cách dò từ trong văn bản model.** Hãy định nghĩa interface dữ liệu rõ ràng.
2. **JSON, schema và sự thật là ba mức khác nhau.** Qua một mức không tự bảo đảm mức tiếp theo.
3. **Cho phép biểu diễn thiếu dữ liệu.** `insufficient_data` và null giúp hệ thống không ép model đoán nhãn.
4. **Pydantic và JSON Schema phải được đọc đúng cấu hình.** Nullable không đồng nghĩa optional; default và chuyển kiểu có thể thay đổi hợp đồng thực tế.
5. **Model đề xuất tool call; application thực thi.** Cần ghép result đúng ID và kiểm cả ý nghĩa, quyền lẫn trạng thái kết quả.
6. **Structured output và tools phối hợp để tạo một luồng có thể kiểm tra.** Model hỗ trợ hiểu và đề xuất, còn code chịu trách nhiệm chấp nhận dữ liệu và thực hiện hành động.
