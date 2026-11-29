# 写作04 Skill：参考文献与引用管理

本目录是「玻尔高校挑战赛」[写作04｜参考文献与引用管理](https://play.bohrium.com/challenge/product-arena-03-429cc14d/guide) 的参赛 Skill。只提交 Skill 及其必要资源；正式案例由平台提供并运行，包内不含正式答案。

目标有两个，并且成品要方便人工继续改论文：

- **对得上**：引用挂在需要来源的论断句上，条目真实，论断与文献匹配。
- **编得顺**：插入、删除、调序后，正文编号与文末文献表（以及图表注、附录）同步更新。

稳定文献键（citekey）是真源，数字编号是派生物。改稿后重新运行编号脚本即可，不必手工重排。默认文献格式为 GB/T 7714—2015。

## 目录

- `SKILL.md`：给 Agent 调用的说明（必读，含 YAML frontmatter 与评测必走路径）
- `scripts/run_pipeline.py`：评测主入口（prepare → Agent 判断 → finalize）
- `scripts/prepare_workspace.py`：把 `/input` 复制到 `/app/work`，不修改原始输入
- `scripts/dedup_refs.py`：可解释文献去重（含预印本/正式版、强证据中英文题名）
- `scripts/match_claims.py`：论断—文献草稿（只从给定文献库打分，不编造条目）
- `scripts/verify_sources.py`：DOI 格式与库内一致性核验；可选 Crossref，失败则标 unverified
- `scripts/sync_numbering.py`：编号与文献表同步、GB/T 7714 与 APA 格式化
- `scripts/convert_refs.py`：BibTeX / RIS / EndNote / CNKI / nbib 与目标规范互转
- `scripts/office_io.py`：用 zip+XML 抽取或有限度写回 `.docx`
- `scripts/write_result.py`：按 `case.json` 中的 `output_contract` 写 `result.json`
- `scripts/selfcheck_example.py`：仅用包内示例做本地自检
- `scripts/biblib.py`：文献解析（标准库）
- `rules/dedup-criteria.md`：去重判据
- `rules/style-notes.md`：GB/T 7714—2015 与 APA 的格式要点
- `examples/`：调用示例、格式样例、失败路径与失败模式说明（不是正式案例）

## 使用方法

评测环境中，本目录对应提交物 `/app/submission/`，安装后位于 `/skills/weekly-skill`。本地预览可把该路径换成本目录的绝对路径。详细步骤以 `SKILL.md` 为准。

1. 读取 `task.md` 与 `case.json`。若存在 `environment/resources.yaml`，先读再调用预装工具。
2. 运行 `scripts/run_pipeline.py --stage prepare`：复制输入、去重、核验、生成论断草稿和 before 指标。
3. Agent 按草稿完成「挂得对 / 对得上」，把引用写成 `[@citekey]` 或 `\cite{key}`，补全 `source_map.json`。不得跳过。
4. 运行 `--stage finalize`：编号同步、after 指标、证据文件，并用 `write_result.py` 写出 `result.json`。
5. 人工改稿后只改带 citekey 的主稿，再跑同步。

依赖：Python 3.10+，仅用标准库。在线 DOI 核验需要能访问 Crossref；访问失败时仍应完成并标记 `unverified`。

本地示例自检：

```bash
python scripts/selfcheck_example.py --skill-root .
```

## 限制与维护

- 不编造 DOI、页码或文献条目，不以猜测值覆盖文献库字段。
- 不去自动合并缺少强证据的歧义条目（包括无 DOI/翻译互指的中英文题名）。
- 不改写与引用无关的正文。
- `examples/` 下的材料只是接口示意，不能当作平台正式案例的答案。
- 案例的 `output_contract` 以运行时 `/input/case.json` 为准；写入 `result.json` 时必须保留官方字段。公开题面可能没有该字段，也不要预先编造。
- 官方挑战资源入口 `environment/resources.yaml` 属于评测镜像/资源包，本 Skill 不伪造其内容。若运行时存在，先读再调用预装工具。
- `.docx` 写回保真有限；可编辑主稿以 Markdown / `.tex` 为准。
- 新增格式或去重规则时，同步更新脚本、`rules/` 与 `examples/`，并纳入 `selfcheck_example.py`。

## 正式提交方式（仅说明，本目录未在本次优化中提交）

提交只能用 Playground CLI，不能用网页代替。本包不包含、也不写入任何 API token。token 如需使用，只从本机已有的环境变量或 `~/.config/playground/credentials.env` 读取，不要写进命令行、仓库或本 Skill。

先做不占计分次数的演练（可同时打出包查看内容）：

```bash
playground submit --challenge-id product-arena-03-429cc14d \
  --outputs /workspace/buct-writing-04-submission \
  --trace PATH/TO/SESSION.jsonl \
  --dry-run --bundle-out /workspace/playground-arm.zip
```

确认无误后再去掉 `--dry-run` 正式提交。`--trace` 必须是这次作答的真实 agent 会话日志（JSONL），不要编造 trace。3 个正式评分案例只在评测时由平台注入。
