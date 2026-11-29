# 结构化文献笔记模板（可复用，不是正式案例结果）

> 复制本模板后按当前论文填写。方括号是占位符。关键论断必须保留来源锚点。标注为 missing / uncertain / conflict / not_reported 的内容不是既成事实。

## 元信息

- case_id: [从运行时 case.json 复制，找不到则留空，不编造]
- source_file: [实际论文路径]
- status_hint: [success | partial | failed]

## 要素覆盖

- 研究问题: [supported / missing / ...]
- 数据: [supported / missing / ...]
- 方法: [supported / missing / ...]
- 结果: [supported / missing / ...]
- 结论: [supported / missing / ...]
- 限制: [supported / missing / ...]

## 论文卡片

| 字段 | 内容 | 置信度 | 锚点 |
|------|------|--------|------|
| title |  |  |  |
| authors |  |  |  |
| research_question |  |  |  |
| data |  |  |  |
| methods |  |  |  |
| main_findings |  |  |  |
| conclusions |  |  |  |
| limitations |  |  |  |

## 方法条件台账

| 类型 | 原文取值 | 锚点 |
|------|----------|------|
|  |  |  |

## 章节笔记（按原文顺序，保留原标题）

### [section_id] [原文标题]

- 本节作用:
- 章节承接: 上一节「」→ 本节 → 下一节「」
- 范围: page – ; para –
- 要点:
- 未读出的图/表/公式:
- 锚点:

## 知识点清单

| ID | 类型 | 名称 | 陈述 | 别名 | 置信度 | 锚点 |
|----|------|------|------|------|--------|------|
|  |  |  |  |  |  |  |

## 任务问答

### [问题 id]

- 问题:
- 回答: [证据不足则明确写不编造]
- 置信度:
- 锚点:

## 不确定、缺失与冲突

- 

## 人工复核

- 核对章节标题是否与原文一致，而不是套用 IMRaD 模板。
- 核对卡片中的数字、单位、变量、样本量与方法条件。
- 对 missing / uncertain / conflict / not_reported 项，仅在找回原文证据后改写。
- 编辑后请保留锚点并重新运行 `scripts/verify_notes.py` 与 `scripts/write_result.py`。
