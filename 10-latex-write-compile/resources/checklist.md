# 交付前自查清单

在把 `status` 写成 `success` 之前，确认：

- [ ] `/app/output/source/` 中有可继续编辑的完整源码，而不是只有 PDF、截图或片段
- [ ] 主文件已确定，且含有文档类与 `\begin{document}` / `\end{document}`（除非任务只要子文件，并已说明）
- [ ] 诊断列出了全部收集到的错误，每条尽量有文件、行号和根因，没有只保留第一条
- [ ] 公式编号、表格数值、交叉引用和文献键已与源码核对；未解决的项已写入缺口
- [ ] 任务要求的模板必填项已逐项覆盖或标明缺失
- [ ] `reproducibility.md` 记录了模板、宏包、字体、命令和轮次；未执行的步骤已标明
- [ ] 编译器不存在时没有编造 PDF 或成功状态
- [ ] `result.json` 含从输入复制的 `case_id`（若有）以及 `output_contract` 的全部字段，并含诚实的 `status`、`sources`、`uncertainty`、`change_records`
- [ ] 自动修改都写在 `changelog.md`，高风险改动未擅自执行
