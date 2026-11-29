# 语义保持：没改坏

润色可以改语法、搭配与行文，但不能改作者的主张强度，也不能改数据、单位、引用和图表指向。脚本会抽取这些受保护片段，并在改稿上复核。Agent 仍需逐句阅读，不能只依赖脚本。

## 必须原样守住的内容

- **数字**：整数、小数、百分数、科学计数法、范围、p 值、置信区间。不得四舍五入、换算或“约成整数”，除非 `task.md` 明确要求并在修改清单中说明。
- **单位**：与数字绑定的单位（°C、MPa、mmol g-1、wt% 等）不得改掉或改义。统一写法（如 `μ`/`u`、空格）仅在任务要求时进行，并记入清单。
- **引用编号与著者—出版年标记**：`[12]`、`[12-14]`、`(Li, 2021)`、`\cite{...}`、`[@Key]` 等不得丢失、错号或合并错位。
- **图表与公式指向**：Fig. 2a、Table 1、图2a、表1、Eq. (1)、`\ref{...}` 必须仍然指向原来的对象。
- **数学片段**：`$...$`、`$$...$$`、`equation` 环境等默认逐字保留。
- **DOI 与 URL**：不得改写或臆补。

## 限定强度守恒

下列类别是语言无关的主张强度。润色或翻译时，不得沿此阶梯上移或下移，也不得偷偷删掉限定词。

| 类别 | 英语例 | 汉语例 |
|------|--------|--------|
| possibility | may, might, possibly | 可能、或许 |
| appearance | appear to, seem to | 似乎 |
| suggest | suggest, imply | 提示、暗示 |
| indicate | indicate | 表明 |
| associate / consistent | associated with, consistent with | 与…相关、与…一致 |
| show | show, reveal | 说明、揭示 |
| demonstrate / confirm / prove | demonstrate, confirm, prove | 论证、证实、证明 |
| cause | cause, lead to, result in | 导致、引起 |
| approx | approximately, roughly, ca. | 大约、约为、左右 |
| bounds / only | at least, at most, only | 至少、至多、只有 |
| negation | not, no, cannot, failed to | 并非、没有、不能、未能 |
| quantifiers | all, some, most, few | 所有、部分、大多数、少数 |

常见失败：把 *may suggest* 改成 *demonstrates*，把“可能表明”改成“证明”，删掉 *approximately*，或把 *associated with* 改成 *caused*。这些都会被脚本记为 `hedge_class_shift`。

同一类别内的近义替换（*may* ↔ *might*）可通过检查，但仍应在清单中说明，并确认强度未变。

## 翻译任务

若 `task.md` 要求中译英、英译中或双语对照，不要求句面对齐，但仍须核对接力后的数字、单位、引用、图表号，以及限定类别是否对应（例如 *suggest* 对应“提示”，而不是“证明”）。
