# 常见根因目录（供诊断对照）

这是查错时的对照表，不是正式案例的标准答案，也不保证覆盖全部 TeX 报错。

| 日志或静态信号 | 类别 | 常见根因与处置 |
|----------------|------|----------------|
| `File 'foo.sty' not found` | missing_package | 发行版未安装该宏包。高置信时只补源码里已使用的常用宏包；不能安装系统宏包。 |
| `File 'foo.cls' not found` | missing_template | 模板类缺失或未放到工作目录。不要伪造期刊/学位论文模板。 |
| `Environment align undefined` | missing_environment | 通常缺 `amsmath`。同类：`theorem`→`amsthm`，`tikzpicture`→`tikz`，`tabularx`→`tabularx`。 |
| `Undefined control sequence` | undefined_command | 命令拼写错误或未加载提供该命令的宏包（如 `\toprule` 需要 `booktabs`）。 |
| `Missing $ inserted` | math_mode | 正文里的 `_`、`^` 或数学命令未进入数学模式。 |
| `Citation 'key' undefined` | undefined_citation | 键不在 `.bib`，或还没有跑 `bibtex`/`biber` 并再编译两轮。 |
| `Reference 'lab' undefined` | undefined_reference | 标签缺失、拼写不同，或还需一轮编译。若源码中根本没有该标签，加轮次也无法解决。 |
| `Label multiply defined` | duplicate_label | 同一个 `\label` 出现多次。 |
| `Option clash for package` | package_clash | 重复加载且选项不同。不要再加一次同一宏包。 |
| Font not found / not loadable | missing_font | 字体未安装；`fontspec` 下不要改用并不存在的替代字体冒充。 |
| Overfull `\hbox` | layout_overflow | 表格或公式超出行宽。应调整列格式或断行，而不是只 `\scalebox`。 |
| Emergency stop / no output PDF | fatal | 看更早的错误，不要把它当成唯一根因。 |
