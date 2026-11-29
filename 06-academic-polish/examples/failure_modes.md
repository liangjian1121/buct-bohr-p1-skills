# 失败路径（示例，不是正式案例）

以下情形脚本应给出诚实的 `partial` 或 `failed`，并写入 `review_flags.md` / `limits`，不得编造缺失内容或 `case_id`。

1. **稿件缺失**：`/input` 中没有可抽取文本的稿件，也没有嵌入在 `case.json` 里的原文。prepare 写出空的 `manuscript.original.md` 和缺口说明；finalize 不得假装已经润色。
2. **编码无法按 UTF-8 直接打开**：`text_io.py` 会依次尝试 utf-8-sig、utf-8、gb18030、utf-16。仍失败则按替换解码并记录编码。
3. **PDF / Word 抽取失败**：记录限制，提示使用平台 `pdf-text-tool` / `ocr-tool` / `office-renderer`；不要声称已经还原排版。
4. **整段重写导致限定词升级或数字被改**：`guards.py verify` 报 `hedge_class_shift` 或 `number_missing`，`result.json` 不得写 `success`。
5. **修改清单缺类型或理由**：finalize 将对应序号列入人工确认，状态降为 `partial`。
6. **改稿出现原文没有的句子或删掉原句**：写入 `possible_invented_content` / `possible_dropped_content`，需要人工确认。
7. **术语表内部冲突或改稿未使用规范写法**：写入术语报告，不擅自发明新术语。
8. **`case.json` 没有 `case_id`**：`write_result.py` 将该字段留空并警告，绝不编造。
9. **目标文体不明或任务同时要求翻译**：在 `case_summary.json` 的 `constraints` 中标记；翻译模式下按限定类别（而不是英文表面词）核对强度。
