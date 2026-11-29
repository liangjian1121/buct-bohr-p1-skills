# 实验记录（示例，非正式案例）

本文档只用于说明 Skill 接口，不是组织方正式案例，也不是真实实验记录。

## 步骤

1. 从本地目录 data/toy_reviews_v0.3 读取已预处理的评论数据，确认样本数为 2000。
2. 按分层抽样、划分比例 0.7/0.15/0.15、split_seed=42 得到训练、验证与测试集。
3. 在训练集上构建 1-2 gram 词袋，vocab_size=8000。
4. 用 Adam、batch_size=32 训练 LinearBagOfWords，最大 epochs=10，early_stopping_patience=3。学习率以配置文件和命令行为准，二者如不一致必须标出，不得自行取舍。
5. 在验证集上按 accuracy 与 macro_f1 做早停，在测试集上报告三次独立运行（runs=3，种子从 42 起）的均值。

## 环境

- Python 3.11，设备为 cpu，依赖见 sample_requirements.txt。
- 代码为本地副本，commit 未记录。

## 对照

- MajorityClass local-1.0
- TFIDF-SVM local-1.2，C=1.0
- 材料未写明对照是否使用相同训练预算。

## 数据获取

- 未给出下载地址或许可证。数据只提供本地路径 data/toy_reviews_v0.3。

## 已知限制

- 该玩具数据只含英文短评，若迁移到中文或其他领域，词袋特征可能失效。
