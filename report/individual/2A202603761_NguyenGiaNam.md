# Báo cáo cá nhân — Day18 Track3 · Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên — Nguyễn Gia Nam
- MSSV — 2A202603761
- Repo hiện tại — [Basrot/K5-L3B-Track3-Day18-NguyenGiaNam-2A202603761-MemorySystems4Agent](https://github.com/Basrot/K5-L3B-Track3-Day18-NguyenGiaNam-2A202603761-MemorySystems4Agent)
- Phiên bản chạy ngày 02/12/2026 — mã CP1–CP5 được kiểm chứng trên nhánh `feature/memory-systems-lab` và lưu tại commit `1d57036f9ac2fef7e4321ddfb2354c7a17f0ec9f`.
- Môi trường — Windows, PowerShell, Python 3.11.9 và pytest 8.4.2. Các agent trong benchmark và test chạy offline.

Chạy từ thư mục gốc của repo. Có thể cài các gói trong danh sách của đề để dựng lại môi trường.

```powershell
python -m pip install -r lab/config/requirements.txt
python lab/tools/check_frozen.py
python lab/tools/test_lab.py lab/tests/autograder -q
python lab/tools/test_lab.py lab/tests/student -q
python lab/tools/test_lab.py -q
python lab/src/benchmark.py
python lab/src/benchmark.py
```

## Thiết kế CP1–CP3

- **Short-term memory** lưu tin nhắn user và assistant theo thread trong RAM. Baseline giữ toàn bộ lịch sử, lấy dữ kiện gần nhất từ các tin nhắn user trong thread khi có câu hỏi recall. Thread mới bắt đầu với lịch sử rỗng. [BaselineAgent](../../lab/src/agent_baseline.py)
- **Persistent memory** lưu UTF-8 vào một tệp `User.md` cho mỗi user. Mỗi trường có dạng `- key: value`. User ID được mã hóa hex để tạo tên thư mục riêng, sau đó đường dẫn đã resolve được kiểm tra nằm dưới thư mục hồ sơ. Khi trích được khẳng định mới cho một trường, Advanced thay giá trị cũ của trường đó. Câu hỏi, câu đùa và địa điểm đi họp bị lọc theo mẫu câu. Các thread Advanced được tách bằng cặp user và thread ID. [UserProfileStore](../../lab/src/memory_store.py) · [AdvancedAgent](../../lab/src/agent_advanced.py)
- **Compact memory** tính tổng token ước lượng của summary và lịch sử trong thread. Khi vượt ngưỡng và có tin nhắn cũ để nén, manager giữ nguyên các tin nhắn gần nhất. Summary mới giữ giá trị mới nhất của các trường hồ sơ, kế thừa dữ kiện cũ và giữ một số trích đoạn ngắn. Bộ đếm tăng mỗi lần thực sự nén tin nhắn cũ. [CompactMemoryManager](../../lab/src/memory_store.py)

Cả hai agent dùng cùng estimator. Sau khi bỏ khoảng trắng ở hai đầu, số token là số ký tự chia 4 và làm tròn lên. Trong Advanced, câu trả lời recall lấy dữ kiện từ summary và tin nhắn gần đây, rồi ưu tiên hồ sơ trên đĩa. Một đính chính được học ở thread khác vì vậy vẫn được dùng khi quay lại thread cũ hoặc tạo instance mới.

## Hai bảng benchmark CP4

### Standard benchmark

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2436 | 10957 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2555 | 18046 | 0.893 | 4.571 | 289 | 0 |

### Long-context stress benchmark

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2562 | 21274 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2621 | 8578 | 1.000 | 5.000 | 235 | 9 |

Hai lần chạy độc lập cho log giống nhau từng byte. Mỗi suite tạo thư mục state tạm riêng cho từng agent. Hồ sơ được giữ giữa các conversation của cùng suite. Hai agent nhận cùng input theo cùng thứ tự. Mỗi câu recall chạy ngay sau conversation tương ứng, trong một thread mới. [Benchmark runner](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

- **Agent tokens only** cộng toàn bộ nội dung user và assistant một lần, gồm các lượt recall. **Prompt tokens processed** cộng ngữ cảnh của từng lượt. Baseline tính toàn bộ lịch sử và tin nhắn user hiện tại. Advanced tính hồ sơ, summary và các tin nhắn gần đây, trong đó có tin nhắn hiện tại. Cả hai cộng tất cả thread huấn luyện và recall.
- **Cross-session recall** lấy trung bình điểm các câu recall. Câu trả lời và chuỗi kỳ vọng được chuẩn hóa Unicode NFC và `casefold()` trước khi so khớp chuỗi con. Mỗi câu nhận 1 điểm khi khớp đủ chuỗi, 0,5 khi khớp một phần và 0 khi không khớp hoặc danh sách kỳ vọng rỗng.
- **Response quality** lấy trung bình điểm chất lượng của các câu recall. Với mỗi câu, điểm bằng 5 nhân số chuỗi kỳ vọng xuất hiện chia tổng số chuỗi kỳ vọng. Danh sách kỳ vọng rỗng cho 0 điểm.
- **Memory growth** đo số byte hồ sơ trên đĩa sau trừ trước khi chạy cho tất cả user trong suite. **Compactions** cộng số lần nén trên tất cả thread, gồm cả recall.

## Phân tích và test CP5

Ở Standard, Advanced đạt recall **0,893**, trong khi Baseline đạt **0,000** khi các câu recall sang thread mới. Các thread ngắn chưa kích hoạt nén. Advanced mang hồ sơ vào từng prompt, nên xử lý **18.046** token prompt so với **10.957** của Baseline, tăng khoảng **64,7%**. Hồ sơ tăng **289 byte**. Ở Stress, Advanced nén **9 lần**, đạt recall **1,000** và giảm token prompt khoảng **59,7%**, từ **21.274** xuống **8.578**. Hồ sơ tăng **235 byte**. Hai mức tăng hồ sơ là số đo cuối suite, chịu ảnh hưởng của việc cập nhật giá trị cũ trong cùng một trường.

Trong Standard, ba trong số 14 câu recall được nửa điểm. Hai câu ở `conv-02` trả về “bullet ngắn” nhưng bộ chấm tìm cụm “ngắn gọn”. Ở `conv-10`, lời góp ý “còn tự nhiên hơn” đã thay toàn bộ giá trị phong cách cũ, làm mất sở thích trả lời ngắn gọn. Hai trường hợp cho thấy so khớp chuỗi có thể bỏ qua cách diễn đạt tương đương, trong khi heuristic cập nhật hồ sơ có thể làm mất một phần sở thích còn hiệu lực. Một câu trả lời chứa cả dữ kiện đúng và dữ kiện cũ sai cũng có thể được điểm cao. Summary giữ dữ kiện chọn lọc và một số trích đoạn, nên chi tiết của tin nhắn cũ có thể mất. Token trong báo cáo là ước lượng của mô phỏng offline, không đo chất lượng LLM hoặc chi phí API thực tế.

Bốn test cá nhân dùng `tmp_path` cho dữ liệu kiểm tra. [Mã test](../../lab/tests/student/test_agents.py)

1. Kiểm tra hồ sơ UTF-8 trên đĩa, thay đúng lần xuất hiện đầu, trả `False` khi không tìm thấy, mở lại hồ sơ bằng store mới và giữ hồ sơ người khác độc lập.
2. Kích hoạt nhiều lần nén, giữ nguyên hai tin nhắn gần nhất và tên Bảo Trân đã xuất hiện từ đầu. Thread khác không tăng bộ đếm nén.
3. Dùng hội thoại ngoài dataset để kiểm tra Baseline nhớ Mai Chi trong cùng thread và quên ở thread khác. Advanced đọc lại tên sau khi tạo instance mới và dùng Utrecht sau đính chính, dù sau đó có câu hỏi nhắc lại Leiden. Câu trả lời cũng tách khỏi hồ sơ của user thứ hai.
4. Cho hai agent xử lý cùng chuỗi tin nhắn dài. Hai agent có cùng tổng token hội thoại trước lượt kiểm tra, còn Advanced dùng ít token prompt hơn, có nhiều lần nén và vẫn trả lời được tên Hà Vy.

Trong lúc kiểm tra CP1, câu “giờ tôi chuyển sang sống ở Utrecht” ban đầu còn sinh dữ kiện nghề nghiệp do mẫu “chuyển sang” khớp cả phần nơi ở. Mẫu nghề được bổ sung bộ lọc động từ chỉ nơi ở. Ca thử riêng sau sửa xác nhận câu này chỉ cập nhật trường nơi ở. Kiểm tra cuối có **27 test autograder pass**, **4 test cá nhân pass**, **51 test pass** trong toàn bộ suite, và **39/39** file khóa khớp. [Log autograder](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Bonus và tự đánh giá

Chưa thực hiện confidence threshold, memory decay hoặc live mode. Điểm bonus tự đánh giá **0/10**.

Điểm bắt buộc ước tính **98/100** theo bằng chứng hiện có. C1 5/5, C2 10/10, C3 15/15, C4 10/10, C5 15/15, C6 8/10, C7 10/10, C8 10/10, C9 5/5 và C10 10/10. Trừ ở C6 vì cập nhật phong cách có thể ghi đè sở thích ổn định. [Rubric](../../docs/RUBRIC.md)

## AI, tài liệu tham khảo và khó khăn

Codex hỗ trợ đọc đề, triển khai bốn module, viết bốn test cá nhân, chạy kiểm tra và soạn báo cáo từ log. Kết quả được kiểm chứng bằng autograder, test cá nhân, ca ngoài dataset và hai lần chạy benchmark. Phần cần nắm để giải thích là vì sao hồ sơ bền vững tăng chi phí prompt ở thread ngắn, và khi nào nén lịch sử bù lại chi phí đó ở thread dài. [Quy trình checkpoint](../../docs/CHECKPOINTS.md) · [Hợp đồng triển khai và phép đo](../../docs/contracts.md)
