# 示例任务（不是正式案例）

请阅读本包中的两篇**彼此独立**的示例论文（`primary-material.json` 与 `secondary-material.json`），在同一张图谱中抽取实体与关系，为每个实质节点和边绑定 `source_id`、`paragraph_id` 和原文短引，并实际执行至少 3 个查询。

约束（与正式题面一致的接口演示，内容本身不是正式案例）：

- 根级 DOI / 标题 / 作者只属于第一篇，不得套到第二篇。
- 位置使用组织方风格的段落 ID（本示例中的 `paragraph_id`），不要自建“PDF 第 1 页”并称为原 PDF 页。
- 相同通用方法或材料术语，不代表两篇使用了相同物理样品、模型实例、数据集或实验条件。
- 不要把不同论文的条件、样本和数值结果合成一个结论。
- 记录跨篇候选同一概念的合并依据，以及不得合并的冲突或不同对象。
- 原文未报告的内容必须标明，不得编造。

请回答：

1. What methods does each paper use, and what evidence supports those uses?
2. Which concepts appear in both papers, and which must not be merged?
3. What quantitative rejection results does each paper report, and under what conditions?
4. Does either paper report a combined GO/rGO membrane tested on both methylene blue and NaCl in one experiment?
