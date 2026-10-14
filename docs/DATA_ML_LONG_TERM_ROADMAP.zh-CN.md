# 数据清洗、机器学习与 PyTorch：远期场景规划

日期：2026-10-13。状态：远期需求与设计提案；没有新增训练代码、安装ML依赖或上线模型训练，不替代近期Office交付优先级。

可实施详细设计已细化为[受控机器学习](CONTROLLED_ML_DESIGN.zh-CN.md)与[PyTorch执行](PYTORCH_EXECUTION_DESIGN.zh-CN.md)，共享依赖和实施顺序见[总索引](OFFICE_DATA_DESIGN_INDEX.zh-CN.md)。本文件作为需求源与远期范围保留。

## 1. 原始需求

> 1）用户拿到数据后可以进行一轮清洗，得到一个可以被机器学习工具集处理的数据文件
> 2）拿到数据文件后，选择合适的常用机器学习/深度学习算法，完成对数据的整理，分析，归纳。并形成可回溯的数据处理过程存档，包括如何使用pytorch处理数据集

用户参考资料：https://github.com/Visualize-ML 与 https://github.com/fengdu78/Coursera-ML-AndrewNg-Notes.git 。2026-10-13已读取主页／README，未全面审阅或运行其代码。以下为需求推导，不表示所有算法已获实施授权或已验证。

## 2. 与现有项目的关系

近期主线仍为Word编辑、Excel业务报表、PPT原生成果。Excel清洗／字段映射／数据质量／计算版本可成为远期Dataset底座；分析图和实验结果可交付到Excel／Word／PPT。现有pandas单表分析不等同机器学习训练服务。

明确区分：整理描述数据、预测未知结果、无监督分组、识别异常。自然语言不能代替目标变量、预测时点、使用边界和评估指标。没有标签时不能自动编造监督学习任务，不能把聚类结果当成真实客户类别，也不能从相关性声称因果。

## 3. 场景A：形成可处理的数据包

流程：上传→解析结构→数据画像→业务目标／字段映射→清洗计划预览→受控执行→质量核对→新数据版本与存档。

支持CSV／XLSX起步，后续Parquet；保留原始数据、稳定row_id、列类型、字段字典、单位／时区／日期语义、标签定义、缺失／重复／异常清单及处理理由。不自动删除统计离群值，不静默删除缺标签样本；有意义的业务异常保留并标记。

“能被ML工具读取”与“适合某个学习任务”分开验证。数值编码、类别映射、图片／文本引用和目标格式依算法而定；不存在适用于所有算法的通用清洗表。

产物：cleaned.parquet或cleaned.csv、schema.json、quality_report.json／md、cleaning_plan.json、lineage.json、原始文件hash和清洗脚本。敏感标识保留／移除有明确政策；建模不需要将全部原始行发送给LLM。

重要边界：不依赖分布学习的类型／格式规范化可在全表进行；拟合型处理（填补、缩放、编码、特征选择、离群阈值）进入训练Pipeline，在划分后仅训练数据fit。跨划分重复主体或记录要用group／时间规则隔离，防止先随机切分产生泄漏。模型数据包可额外包含划分清单、预处理参数与训练就绪矩阵。

## 4. 场景B：目标驱动的受控实验

先确认问题、标签、可用字段、样本单位、预测时点、数据规模、代价与计算预算，再提供有限候选方案及理由。不是凭模型输出选一个“最好算法”。

| 任务 | 起步候选 | 必须比较与解释 |
| --- | --- | --- |
| 数值预测 | 均值／业务基线、线性／Ridge、树或梯度提升 | MAE／RMSE等任务指标、误差分布、相对基线提升 |
| 分类 | 多数类基线、逻辑回归、树／随机森林 | Precision／Recall／F1、PR曲线、混淆矩阵；阈值按业务选 |
| 分组与降维 | KMeans、PCA，必要时DBSCAN | 稳定性、分组特征／样本、敏感性；不把内部评分当业务正确性 |
| 异常筛查 | 业务阈值、IsolationForest | 异常样本、理由／分数、人工复核；不自动删除或处罚 |
| 时间预测 | 季节／最近值基线，再评估专用模型 | 时间回测、预测区间／误差、实际可用特征；不是随机切分 |
| 深度学习 | 小型MLP；后续特定图片／文本预训练模型 | 与传统基线比较、训练曲线、资源和数据需求、泛化证据 |

普通表格数据先做传统基线，PyTorch不是默认更好。至少分train／validation／test；超参数在验证／训练内部交叉验证选择，测试集只做最终评估，禁止反复用测试分数调参。相同主体采用分组划分，时间任务避免使用未来信息。记录类不均衡、样本不足与适用限制；证据不足可以交付“无法可靠建模”。

## 5. PyTorch可交付流程

1. Dataset读取固定版本数据与划分清单，返回类型／shape明确的特征、标签及必要row_id。
2. DataLoader负责batch、训练打乱、worker和随机种子；验证／测试独立，记录配置。
3. 预处理只fit训练集，保存编码、缩放、特征顺序／shape和未知类别策略；推理复用相同规则。
4. 模型、loss、optimizer、学习率、batch_size、epoch和device由已批准模板与配置产生；检查NaN／Inf、形状与标签类型。
5. 训练／验证循环记录指标；早停与最佳checkpoint依据验证集，不依据测试集。
6. 保存model state_dict、结构配置、预处理参数、checkpoint和依赖锁；由受控代码加载，不执行用户提交的任意pickle或远程模型代码。
7. 固定测试评估与样本误差分析；导出预测及报告；恢复checkpoint后核对结果。
8. 交付Dataset／DataLoader、训练、评估、预测脚本与Notebook说明，用户能在已说明环境重跑。Notebook用于说明，任务系统执行受控入口。

记录Python／库／CUDA版本、设备、seed／deterministic选项、数据和划分hash；同一固定环境可以要求指标容差一致，不承诺不同设备／版本按位完全相同。

## 6. 回溯与复现存档

不只保存聊天历史和最终图片。每次Experiment绑定DatasetVersion、清洗／特征Pipeline版本、代码或镜像digest、运行配置、模型版本、父实验和审批记录。

建议实验包：

```text
experiment/
  manifest.json              # ID、输入hash、时间、状态、工具与环境
  schema.json                # 字段／特征／标签／单位／类型
  cleaning_plan.json         # 操作与业务理由
  lineage.json               # 输入到输出、行／列变更摘要
  splits.json                # train/val/test的row_id或对象索引
  config.yaml                # 算法、参数、seed、预算
  preprocessing/             # 受控参数／编码与版本
  src/                       # 可重跑清洗／训练／评估／预测脚本
  requirements.lock
  checkpoints/               # 状态与权重，不接受不可信上传执行
  metrics.json
  predictions.parquet
  figures/
  report.md
  run.log                    # 脱敏日志
```

原始／清洗数据可以是权限控制对象存储中的版本引用，不必在每份实验包复制。导出按权限裁剪敏感数据；来源删除／到期后可保留处理记录，但不能声称还能完整复现。记录取消／失败／资源超限实验，账本与产物状态保持一致。

MLflow可作为参数／指标／成果记录候选；Dataset与文件版本、租户权限和数据血缘仍需我们管理，不能因安装MLflow便称完整可回溯。

## 7. 基础设施和权限

复用Next／Nest身份、任务与预算控制；Python承担清洗／实验。训练任务使用独立队列与隔离Worker，按CPU／GPU资源调度，不在API请求中训练。API／Office转换／训练分资源池，防止长训练拖垮线上办公。

当前部署配置为同机小容量CPU服务，没有已验收GPU训练环境。前期限定小数据、少量CPU模型；GPU、长训练和深度学习另行评估机器、预算、供应商地域及数据传输政策，不能简单安装PyTorch后放到现有服务器不限量运行。

必需：任务级CPU／内存／磁盘／GPU时间限额、并发与超参搜索预算、取消／checkpoint恢复、默认网络关闭、工具白名单、无生产密钥环境、对象存储及留存删除。训练数据可能被模型记忆，模型权重与预测输出也按敏感成果授权。

## 8. 逐阶段实施与验收

| 阶段 | 范围 | 验收门槛 |
| --- | --- | --- |
| M0 | 清洗／数据包／血缘 | 行数、类型、业务口径可核对；原件保留；相同规则可重跑 |
| M1 | 受控scikit-learn表格实验 | 基线、合理划分、防泄漏、有限候选、独立测试、可导出复现 |
| M2 | PyTorch表格模板与独立Worker | Dataset/DataLoader、训练／验证、checkpoint恢复、资源预算与复现报告 |
| M3 | 图片／文本／时间序列等专项 | 标签／许可／样本政策、专用预处理、GPU环境、专项评估与漂移检查 |

首个试点建议：选择明确标签的表格分类／回归，或无标签的分组探索；不要同批承诺全套算法。自然语言例子：“清洗这份已授权订单数据，保留重复候选；以订单创建时可取得的字段预测交付天数，按时间划分数据，比较简单基线与两种受控模型，输出预测、误差和可重跑实验包。”交付天数标签是否真实、预测时点是否有字段泄漏必须先检查。

## 9. 参考资料的使用方式

- [Visualize-ML](https://github.com/Visualize-ML)及[Machine Learning Made Visual with Python](https://github.com/Visualize-ML/Machine-Learning-Made-Visual-with-Python)：启发算法解释、图表、可视化和示例任务；不是生产服务或执行隔离实现。
- [吴恩达课程笔记](https://github.com/fengdu78/Coursera-ML-AndrewNg-Notes)：其README介绍监督／无监督、模型选择与误差分析，适合设计用户理解和验证流程；是较早课程笔记，不当作当前PyTorch工程API依据。
- [scikit-learn常见陷阱](https://scikit-learn.org/stable/common_pitfalls.html)：Pipeline与防数据泄漏依据。
- [PyTorch Dataset／DataLoader](https://docs.pytorch.org/tutorials/beginner/basics/data_tutorial.html)：数据管线依据。
- [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking/)：实验记录候选。

引用教学思想与复制代码／图片／教材是不同动作。实际复用前逐仓库／文件核对许可、署名、第三方教材和数据限制；公开可读不等于可商用嵌入。本轮没有复制这些仓库代码或教材。
