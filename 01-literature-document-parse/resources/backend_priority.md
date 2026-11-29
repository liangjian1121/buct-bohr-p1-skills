# PDF 后端优先级与降级

评测镜像里实际装了什么，以运行时检查为准。若存在 `environment/resources.yaml`，先读它，再决定调用哪些预装工具。公开题面可能提到 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool；工具不在当前环境时如实记录，不要假装已经运行。

## 尝试顺序

1. 可导入的 Python 库：`pymupdf`（fitz）优先，其次 `pdfplumber`。它们通常能给出字号与框。
2. 若 PATH 上有 Poppler：`pdftotext -bbox-layout`（或 `-tsv`）提取词级框。
3. `pypdf` / `PyPDF2`：可以抽文本，但框往往不可靠，必须标记 `positions_estimated`。
4. 本包 `pdf_stdlib.py`：只用 Python 标准库解析文本层、ToUnicode 和位置。不支持的过滤器、加密件、无 ToUnicode 的 CID 字体要标明，不得猜字。

## 扫描件与 OCR

文本层很薄或缺失时，如果存在 `pdftoppm`+`tesseract` 或平台 `ocr-tool`，可以由 Agent 按页尝试 OCR。本流水线不会在没有真正跑 OCR 的情况下写入识别结果。失败则按页标记无法阅读。

## 禁止事项

- 不要为了“补全”而假设某二进制一定存在。
- 不要在加密 PDF 上猜测口令。
- 不要把某后端的失败结果伪装成成功全文。
