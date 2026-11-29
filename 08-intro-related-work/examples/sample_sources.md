# 示例已有工作汇编（非正式案例，非真实论文）

以下三条都是本地夹具来源，不是真实发表文献。自检和文档之外不得把它们当作正式案例或真实论文引用。

## Line-wise keyword scan for notebook typo flags (EXAMPLE FIXTURE)

Authors: Example, A.; Sample, B.
Year: 2019
Venue: Example Workshop (fixture)
Citation key: example2019scan

Example and Sample (2019) 采用逐行词典扫描：只要某一行出现词表中的条目，就标记该行为拼写问题。该方法表明，词表命中可以在行级给出候选标记。适用条件：面向英文手写实验记录本中的词表内错误。局限：当周围行都干净时，孤立的词表命中常常是假阳性，该方法不能抑制这类孤立假阳性。

## Page-level typo density threshold (EXAMPLE FIXTURE)

Authors: Demo, C.
Year: 2021
Venue: Example Notes (fixture)
Citation key: demo2021density

Demo (2021) 采用整页密度阈值：若一页的拼写标记密度超过阈值，则标记整页。该工作表明，页级密度可以过滤掉过于稀疏的噪声。适用条件：在 8 页示例页面上设定阈值。局限：该方法不能把标记定位到具体行，并且会漏掉整体干净、但存在稀疏真错误的页面。

## Two-line confirmation rule (EXAMPLE FIXTURE)

Authors: Trial, D.; Fixture, E.
Year: 2022
Venue: Example Tech Report (fixture)
Citation key: trial2022confirm

Trial and Fixture (2022) 采用两行确认规则：只有当下一行也出现词表命中时，才保留当前行的标记。该工作表明，相邻行确认可以去掉部分孤立命中。适用条件：只在英文记录本上做了测试。局限：该方法会漏掉真实的单行错误，并且不能用于非英文记录本。
