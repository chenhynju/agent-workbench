# ML/DL算法目录与交付边界

更新：2026-10-26，北京时间。本文结合当前可执行白名单与官方资料整理；“内核实现”不代表现网已开放训练。生产训练继续关闭，新增算法必须重新验证独立CPU镜像。

## 用户关键词与任务

“高次过程”暂按**高斯过程**理解；如果指高阶多项式，则对应多项式回归。“降样机核技巧”暂按**支持向量机与核技巧**理解。多元线性回归表示多个输入变量，并不是另外一套训练框架；非线性回归是一类问题，可以由多项式、核方法、树或神经网络解决。GMM中的EM是估计参数的方法，不能重复算作另一种聚类产品。

用户入口应是“预测金额/耗时”“识别风险/类别”“客户分群”“压缩特征”“筛查异常”，然后确认样本单位、目标、预测时点和可用字段。系统提出候选，用户审阅后确认。算法名作为可解释的高级选项，不要求用户先成为机器学习工程师。

## 当前可执行内核目录

下列“新增”指本次源码扩展，真实计算证据另列于文末。所有监督算法沿用训练内拟合预处理、验证选模、冻结后独立test、新版本预测合同；每次Dummy加最多3候选，不执行无界搜索。

| 任务 | 算法 / 标识 | 业务与限制 | 状态 |
|---|---|---|---|
| 回归 | 多元OLS / `ordinary_least_squares` | 连续目标、可解释线性关系；共线性需检查 | 新增 |
| 回归 | Ridge / `linear` | L2正则，多个相关特征的稳健基线 | 原有 |
| 回归 | Lasso / `lasso` | L1稀疏系数；不能把非零系数解释为因果 | 新增 |
| 回归 | ElasticNet / `elastic_net` | L1/L2混合，显式有界比例 | 新增 |
| 回归 | 多项式Ridge / `polynomial_ridge` | 2或3阶、交互项；扩维前检查内存和特征预算 | 新增 |
| 回归 | BayesianRidge / `bayesian_ridge` | 贝叶斯线性估计；当前报告点预测，未交付区间校准 | 新增 |
| 回归 | KernelRidge / `kernel_ridge` | 核非线性；训练≤1000行、编码宽度≤128 | 新增 |
| 回归 | GaussianProcess / `gaussian_process` | 小样本非线性；训练≤500行、宽度≤32，固定RBF，无优化器重启 | 新增 |
| 回归/分类 | SVR/SVC / `svm` | linear/rbf/poly核，训练≤2000行、宽度≤128，迭代上限2000 | 新增 |
| 回归/分类 | KNN / `knn` | 缩放后距离、近邻1–31，训练≤2000行、宽度≤128 | 新增 |
| 分类 | LogisticRegression / `linear` | 二/多分类线性基线 | 原有 |
| 分类 | GaussianNB / `gaussian_nb` | 连续特征高斯条件分布假设；不是文本词频专用NB | 新增 |
| 分类 | LDA / `lda` | 高斯判别、共享协方差，自动收缩 | 新增 |
| 分类 | QDA / `qda` | 类别独立协方差，默认正则0.1；少样本/共线性需谨慎 | 新增 |
| 回归/分类 | DecisionTree / `tree` | 深度≤12、叶节点≥2；非线性规则 | 原有 |
| 回归/分类 | RandomForest / `forest` | 最多100棵、单线程；降低单树方差 | 原有 |
| 回归/分类 | HistGradientBoosting / `gradient_boosting` | 最多100轮；关闭内部早停，避免隐藏验证集 | 新增 |
| 聚类 | KMeans / `kmeans` | 指定簇数；偏好紧凑簇、受尺度影响 | 原有 |
| 聚类 | GMM / `gmm` | EM、对角协方差、一次初始化、最多100轮、≤2000行 | 新增 |
| 聚类 | Agglomerative / `agglomerative` | ward/average/complete凝聚层次、≤1000行 | 新增 |
| 聚类 | DBSCAN / `dbscan` | eps、min_samples有界；≤2000行；噪声标签-1 | 新增 |
| 聚类 | Spectral / `spectral` | 近邻图、≤500行；偏重本批数据结构 | 新增 |
| 降维 | PCA / `pca` | 线性投影与解释方差比例 | 原有 |
| 降维 | TruncatedSVD / `truncated_svd` | 截断分解；当前平台预处理仍为稠密，不能宣传超大稀疏文本支持 | 新增 |
| 降维 | KernelPCA / `kernel_pca` | RBF非线性投影、≤1000行；不伪造解释方差比例 | 新增 |
| 降维 | FastICA / `fast_ica` | 独立源分解、≤5000行、300轮；不收敛明确失败 | 新增 |
| 异常 | IsolationForest / `isolation_forest` | 异常分数与标记，需业务复核 | 原有 |

监督训练统一总样本≤20000、输入≤100字段。探索统一≤20000行、编码宽度≤100，另受上表更小限额限制。预算不是效果保证；小数据和更多算法不一定优于简单基线。默认数值缺失中位数填补、标准化、类别OneHot，监督学习只在训练集拟合。高斯判别/高斯NB对编码特征的统计假设仍需要Reviewer检查。

未收敛的监督迭代模型、GMM和ICA不会作为成功模型交付。SVC关闭`probability=True`，避免额外隐藏交叉验证；二分类AP使用方向正确的decision score，**该分数不是校准概率**。

聚类报告轮廓系数、簇数、噪声数；GMM另有AIC/BIC与归属概率。DBSCAN轮廓系数排除噪声，全噪声/单簇时返回空值。以上都不是“无标签准确率”。层次、DBSCAN、谱聚类没有通用新样本predict；当前公开批量预测流程面向监督模型，GMM内核支持predict并不代表已完成探索模型预测产品接口。

## 常见算法的后续补充清单

这些条目**尚未集成验收**，不能出现在可执行白名单里。

| 类别 | 候选 | 接入前置条件 |
|---|---|---|
| 提升树 | XGBoost、LightGBM、CatBoost | 各自依赖/许可/镜像、资源上限、同划分公平比较、归档复跑 |
| 贝叶斯分类 | MultinomialNB、BernoulliNB、ComplementNB | 文本/计数/二值非负输入合同；不能直接复用标准化后负数输入 |
| 线性稳健与计数 | Huber、Quantile、Poisson、Tweedie | 目标分布、损失、非负约束与指标明确 |
| 大规模聚类 | MiniBatchKMeans、BIRCH | 流式/增量合同、批顺序与恢复证据 |
| 密度聚类 | OPTICS、HDBSCAN | 复杂度、噪声解释、新样本规则、依赖版本验收 |
| 降维/可视化 | NMF、t-SNE、UMAP | NMF非负输入；区分仅可视化与可供新数据transform的模型 |
| 异常检测 | LOF、OneClassSVM | LOF训练内离群与novelty模式区别；禁止统一伪装predict |
| 特征与解释 | 训练内特征选择、置换重要性、SHAP | 只在适当数据分区计算；解释非因果，记录计算预算 |
| 搜索与校准 | 有界CV、随机搜索、Optuna、概率校准 | trial×fold实际计费、取消恢复；test不能参与调参或阈值选择 |
| 特殊业务 | 预测时序、生存分析、推荐、因果推断 | 另建任务合同、泄漏检查和指标；不是增加一个算法字符串 |

## 通用深度学习怎么做

“通用”采用**统一控制面 + 分任务受控模板 + 独立计算镜像**。不开放任意Python上传或把模型自由生成代码直接交给生产Worker。复用组织RBAC、模型路由、签名、账本、预算、幂等、租约fencing、人工确认和审计；训练库仅承担数值计算。

现有`app/workbench/torch`已包含表格MLP协议与CPU计算实现。TorchPlan约束1–2隐藏层、每层2–128节点、dropout≤0.5、最多50epoch，Adam/SGD、梯度裁剪、验证早停、epoch边界checkpoint恢复；默认DataLoader workers=0。它不是任意模型训练平台，API/UI、完整产品纵向与部署仍需独立验收。

| 次序 | 任务模板 | 建议工具与模型族 | 必须交付的额外合同 |
|---|---|---|---|
| 1 | 表格回归/二分类/多分类 | PyTorch MLP，保留Dummy与传统线性基线 | 数值/类别处理、loss/shape、真实epoch曲线、冻结test与checkpoint |
| 2 | 图片分类 | torchvision的ResNet/EfficientNet/MobileNet迁移学习 | 图片清单/许可、尺寸/通道、近重复隔离、固定增广与权重来源 |
| 3 | 文本分类/向量 | Transformers + 固定许可的预训练encoder | tokenizer版本、长度截断、语言与隐私、按实体/时间划分 |
| 4 | 时序预测 | 先简单业务基线，再TCN/LSTM/GRU/Transformer模板 | 窗口、预测步长、缺失时点、时间滚动验证与标签可用时点 |
| 5 | 表征/异常 | Autoencoder、去噪Autoencoder | 重构误差阈值在训练/验证确定，不能声称无标签识别准确率 |
| 6 | 后续专项 | 目标检测、分割、推荐、图网络 | 各自数据/标签/评估与设备预算，不能共用表格验收替代 |

先用PyTorch明确实现可审计循环；Lightning、Optuna、MLflow可后续逐个评估，不能替代平台权限、预算或恢复状态机。不引入这些依赖也能完成当前表格模板。ONNX只对验证过的模板作为可选导出，不承诺所有模型均兼容。当前继续仅使用隔离CPU，不采购GPU，不承诺大模型从零训练或不限量微调。

所有模板必须归档原件授权、数据/标签版本、实际源码、依赖锁/镜像、划分、配置、预处理、模型/checkpoint、指标/预测、操作步骤；完整包需要干净环境复跑，引用包明确缺失输入。

## 实现、测试与上线分别记录

- 本次新增算法位于`contracts.py`、`train.py`、`explore.py`、固定`entrypoint.py`，不增加第三方依赖；仍锁定scikit-learn 1.7.2。官方网页可能已更新，不据此自动升级锁。
- 算法目录由`registry.py`提供，实验页按任务筛选候选；扩展算法必须匹配控制面与镜像的源码hash，旧镜像拒绝执行。旧Candidate JSON保持原字段，避免改变已有v1冻结hash。
- 首次独立ML CI：提交`ecda956`，运行`40241814030`的`ml-core`真实计算步骤通过。后续提交扩大固定入口与评分方向验证，最终结果见[本次验证记录](ML_ALGORITHM_EXTENSION_20261026.zh-CN.md)。
- 前端编译、内核计算、运行池认证、真实浏览器业务链、生产部署是不同证据。新增算法尚未在生产开放；PyTorch模板不能因单元/容器计算通过就标为产品全量完成。

## 官方依据

算法族与适用边界参考[scikit-learn监督学习目录](https://scikit-learn.org/stable/supervised_learning.html)、[无监督目录](https://scikit-learn.org/stable/unsupervised_learning.html)、[线性模型](https://scikit-learn.org/stable/modules/linear_model.html)、[SVM](https://scikit-learn.org/stable/modules/svm.html)、[高斯过程](https://scikit-learn.org/stable/modules/gaussian_process.html)、[聚类](https://scikit-learn.org/stable/modules/clustering.html)和[高斯混合](https://scikit-learn.org/stable/modules/mixture.html)。深度学习的Dataset、训练与保存基础参考[PyTorch官方基础教程](https://docs.pytorch.org/tutorials/beginner/basics/intro.html)。工具选择是本项目的工程安排，不是官方对本项目完成度的背书。
