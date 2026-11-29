# 调用示例（示例数据，不是正式案例）

这些文件只用来演示完整接口和失败路径，**不是**平台正式案例，也不是提交答案。示意输出必须标明为示例。

## 输入

- `sample_manuscript.md`：带 `[@citekey]` 的示例稿，含应去重的重复引用、段中论断、一处证据不足的句子、图表注引用，以及一条中英文合并条目的引用。
- `sample_library.bib`：预印本与正式版、中英文题名（有/无强证据）、不宜自动合并的歧义条目、正文未引用条目。
- `sample_endnote.txt`、`sample_cnki.txt`：格式转换示例。`sample_endnote.txt` 保存的是同一份 EndNote XML 示例（UTF-8 文本）；扩展名用 `.txt`，是因为平台预检不接受 Skill 资源中的 `.xml` 文件。评测案例输入里的 `.xml` / `.bib` 仍由脚本按内容解析。
- `sample_numeric.md`：只有 `[1]`、尚未改写成 citekey 的稿件。
- `broken_library.bib`：无法解析的文献库，用于部分结果路径。
- `failure_modes.md`：失败模式与维护说明。

## 推荐：一条流水线

在本 Skill 根目录下，把示例当作假想的 `/input`（仍然不是正式案例）：

```bash
python scripts/run_pipeline.py \
  --skill-root . \
  --input-dir /path/to/input \
  --work-dir /tmp/citation-skill-demo/work \
  --output-dir /tmp/citation-skill-demo/out \
  --stage all \
  --network off
```

若稿件还没有 citekey，先 `--stage prepare`，由 Agent 完成 `source_map` 并改写 `manuscript.citekeys.*`，再 `--stage finalize`。

分步调用也可以：`dedup_refs.py` → `match_claims.py` →（Agent 判断）→ `sync_numbering.py` → `write_result.py`。格式转换可用 `convert_refs.py`，`.docx` 抽文本可用 `office_io.py`。

完整自检（仅示例数据，不是正式案例）：

```bash
python scripts/selfcheck_example.py --skill-root .
```

## 预期（示例）

- `Chen2020` 与 `Chen2020arXiv` 合并为一条，正式版为 canonical，旧键仍可用；年份冲突写入 `field_conflicts`。
- `Liu2023zh` 与 `Liu2023en`：备注中有英文题名和 DOI 互指，**自动合并**，依据写入去重报告。
- `Zhao2017zh` 与 `Zhao2017en`：同年、一中一英，但无 DOI/翻译互指，**只建议、不自动合并**。
- `Wang2018a` 与 `Wang2018b` 题名相近、作者同年，但 DOI 不同，**不得自动合并**。
- 正文与图注引用重排为连续编号；未被引用的 `Unused1999`、两篇 Wang 与两篇 Zhao 不进入文献表。
- 「该催化剂的选择性据说极高」没有对应文献，同步后仍不应凭空补引，并出现在 `review_flags`。
- 在可编辑主稿中删掉全部 `[@Li2021]` 后再次运行同步，编号应变为 `Chen2020=[1]`、`Liu2023en=[2]`，`Li2021` 离开文献表。
- EndNote XML 示例（`sample_endnote.txt`）/ CNKI 文本能转到 BibTeX，并保留示例 DOI；损坏文献库路径应写出 `status=partial` 或 `failed` 的 `result.json`，且不编造 `case_id`。
