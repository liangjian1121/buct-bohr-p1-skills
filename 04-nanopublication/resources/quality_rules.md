# 质量检查规则

检查必须可复现：每条标记都要写出依据（命中的词、缺失的条件、对不上的关系或找不到的来源）。脚本做机械检查；Agent 负责对照原文做最终取舍。

## 检查项

### overbroad（断言过宽）

- 证据或邻句中的条件/范围（温度、剂量、物种、in vitro、人群、时间、n 值）没有出现在断言中。
- 断言使用 `all` / `always` / `never` / `every` / `证明` / `一定` 等，而证据只覆盖有限条件，或原文只是 `may` / `suggest`。
- 把 in-vitro 或动物结果写成人体结论。

### insufficient_evidence（证据不足）

- `evidence.span` 不是原文片段，或在源文本中找不到。
- 片段缺少断言中的主体、客体或关键数字。
- 断言含有证据中不存在的数量、机制或对象。

### wrong_relation（关系类型错误）

- `relation` 不在受控词表中。
- 原文是 `associated with` / `suggest` / `may`，断言写成 `causes` 或确定的 `inhibits` 且未保留模糊性。
- 原文有 `did not` / `no increase` / `not reported`，断言极性却为正向事实。

### mixed_subjects（主体混淆）

- 一条断言里有两个可独立验证的主体和两套谓语，例如 “X inhibited Y and Z retained activity”。
- `subject` 字段把本应拆开的对象写成一个无法单独核验的混合物。
- 不要把共享同一谓语的名词并列（如 “Cellular assays and animal studies were not performed”）标成主体混淆。

### missing_source（来源缺失）

- 无法记录论文标题、作者、年份、版本或任何标识符，且没有可用的源文件 locator。
- 断言未绑定到单元/页码/文件。

## 处置

- 标记必须进入该断言的 `quality_flags` 和总表 `quality_report`。
- 存在阻断性问题（找不到证据、来源缺失、明显过宽或极性错误）的断言不能标为 `high` 置信。
- 不要为了消除标记而改写原文或补造证据；应缩小断言、补回条件，或把状态改为 `partial` 并列入 `uncertainty` / `manual_review`。
