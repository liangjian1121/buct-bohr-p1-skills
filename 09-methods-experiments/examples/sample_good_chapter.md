# 方法与实验（示例改写稿，非正式案例）

本稿只使用示例材料中已经出现的事实，用于本地自检。它不是组织方正式案例，也不是提交用的预制答案。

## 方法步骤

按实验记录，流程如下。每一步的输入、操作和判断条件分开写，不把多步压成一句。

1. 从本地目录 `data/toy_reviews_v0.3` 读取已预处理的评论数据，并确认样本数为 2000。材料未给出下载地址或许可证，数据获取方式仍为 [GAP]。
2. 按分层抽样（method=stratified）、划分比例 0.7/0.15/0.15、split_seed=42，得到训练集、验证集与测试集。
3. 在训练集上构建 1-2 gram 词袋，vocab_size=8000。
4. 用 Adam 与 batch_size=32 训练 LinearBagOfWords。配置文件中的最大 epochs 为 10，early_stopping_patience 为 3。学习率存在冲突，见下文，不得自行取舍。
5. 在验证集上按 accuracy 与 macro_f1 做早停；在测试集上报告三次独立运行（runs=3，种子从 42 起）的均值。

## 实验设置

训练、验证与测试按上节划分分开使用。硬件方面，配置与日志均写明 device=cpu，未出现 GPU。软件方面，Python 版本为 3.11，依赖为 scikit-learn==1.4.2 与 numpy==1.26.4。随机种子 seed=42。独立运行次数 runs=3。实验名称为 toy-textclf-demo，模型名称为 LinearBagOfWords，优化器为 Adam。weight_decay 在配置中为 0.0001。

日志记录在 epoch 7/10 时验证集 accuracy=0.81、macro_f1=0.79，并 early stopped at epoch 7（patience=3）。epoch 1/10 时日志为 accuracy=0.61、macro_f1=0.58。这些是日志中的观测，不是另行补写的结果。

## 参数与来源

正文数值与参数表对齐。其中学习率存在材料冲突，必须保留而不是写成单一取值：

- [CONFLICT] learning_rate：配置文件 sample_config.yaml 写 0.001，日志与命令行写 lr=0.0005（cli override of config learning_rate）。作者需确认正文应采用哪一个取值。
- batch_size=32，vocab_size=8000，ngram=1-2，epochs=10，early_stopping_patience=3，weight_decay=0.0001，split_seed=42，C=1.0（仅针对 TFIDF-SVM）。

## 数据集与划分

数据集名称为 ToyReviews-v0.3，version 为 0.3，路径为 data/toy_reviews_v0.3，n_samples=2000。划分比例 train/val/test 为 0.7/0.15/0.15，method 为 stratified，split_seed=42。各子集用途：训练集拟合词袋与分类器，验证集用于早停，测试集用于三次运行的最终报告。

## 对照实验

材料列出两个基线：MajorityClass，version local-1.0；TFIDF-SVM，version local-1.2，C=1.0。评价指标为 accuracy 与 macro_f1。材料未写明对照是否使用相同训练预算，也未给出统计检验方式，[CONFIRM] 在作者确认前，不能把“与基线比较”写成已经可比的结论。

## 可复现性与限制条件

日志中的命令为：`python train.py --config sample_config.yaml --lr 0.0005 --seed 42`。环境见上节。代码为本地副本，commit 未记录，[GAP] 代码版本无法从材料复原。

限制条件按实验记录落到具体失效场景：该玩具数据只含英文短评，若迁移到中文或其他领域，词袋特征可能失效。不要把这一条改写成空泛的“仍有不足”。
