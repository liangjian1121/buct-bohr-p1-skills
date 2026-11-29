# 质量检查

脚本 `validate_graph.py` 会执行这些检查。关键结论不得在缺检查的情况下写成既成事实。

| 检查 | 说明 |
|------|------|
| missing_evidence | 实质节点或边缺少 `source_id`、`paragraph_id` 或短引。 |
| quote_not_in_paragraph | 短引在对应段落中找不到（先按空白归一，再必要时忽略大小写并发出警告）。 |
| wrong_type | 实体或关系类型不在 `schema.json` 中。 |
| mixed_subject | 把第一篇的 DOI、标题或作者套到第二篇，或证据 `source_id` 与节点所属论文不一致。 |
| invented_node | 节点名称或短引无法在语料或清单元数据中找到。 |
| pdf_page_claimed | 把自建页码称为原 PDF 页。 |
| cross_paper_value_fusion | 一个节点或结论混合了两篇的数值、样品或条件。 |
| same_paper_as_two_sources | 相同 DOI 或标题被当成两篇论文。 |
| stance_mismatch | 把“previous studies”等转述写成作者自述。 |
| unreported_as_fact | 原文写明未报告的内容被写成已报告事实。 |
| insufficient_queries | 实际执行的查询不足 3 个，或查询没有子图/证据/无法确定记录。 |

处置：

- 检查失败写入 `validation.json` 与 `result.json` 的 `uncertainty` / `gaps`。
- 有关键错误时 `status` 应为 `partial` 或 `failed`，并在 `limits` 说明。
- 不要为了让检查通过而改短引或补造节点。应删除无证据项，或把问题标出来。
