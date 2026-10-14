# R4 受控表格机器学习详细设计

实施入口：[机器学习实施设计与新对话交接](ML_IMPLEMENTATION_HANDOFF.zh-CN.md)。该文件补当前代码桥接、wb_ml_*表名、API和逐文件计划；本分册保留原设计依据，不表示已开发。

日期：2026-10-13；状态：待实施。首版小规模CPU表格实验；不包括任意Notebook执行、自动业务决策或直接发布在线预测服务。训练服务与现有Office执行隔离，未配置合格资源池时入口显示不可执行。

## 1. 目标与完整流程

用户选择已清洗DatasetVersion→说明预测／探索目标→明确标签、样本单位、预测时点和评价指标→数据适用检查→划分／特征／候选与预算计划→确认→基线与有限训练→验证选择→冻结方案→独立测试→误差分析／报告／预测→实验包下载。

没有标签时可选聚类／PCA／异常筛查，不造标签；无需ML的简单统计回到分析工具。标签质量或样本不足时交付不足说明，而不是编造“准确率”。聚类不是天然业务类别，特征重要性与相关性不等同因果，异常分数不自动触发删除或处罚。

首版候选白名单：Dummy基线；Ridge/LinearRegression、LogisticRegression、DecisionTree、RandomForest、HistGradientBoosting；探索KMeans/PCA、IsolationForest。实际开放参数由算法registry与固定版本验证，不直接透传sklearn构造器kwargs。多标签、推荐系统、复杂时间预测先不纳入基础范围；时间划分用于明确预测时点的表格任务，不宣称专用预测能力。

## 2. ExperimentPlan合同

字段：schema_version、dataset_ref(id/hash)、task_type(regression/binary_classification/multiclass/clustering/anomaly/pca)、target／label_definition、prediction_time、entity_keys、feature_refs／excluded_columns、split_spec、preprocessing_spec、candidate_specs、metric_spec、selection_rule、budget、seed、privacy_policy、questions／assumptions。

split_spec含strategy(random_stratified/group/temporal)、train/validation/test比例或明确边界、group_keys、time_key、label_horizon、gap/purge规则、seed与固定row_id。比例和1、每区样本和类别支持、日期范围／group键完整性均校验；同实体跨区或未来字段进入特征会阻断。不能只按列名判断泄漏，还检查字段可用时点与用户业务声明。

预处理registry：SimpleImputer、StandardScaler、OneHotEncoder／受控类别映射、经验证特征选择；ColumnTransformer＋Pipeline。先切分，fit仅训练；CV每fold内部独立fit。稀有／未知类别、全空列、inf、超高类别数、字符串长度、稀疏矩阵维数、dense转换内存均预检。清洗版本只解决结构问题，不能提前全数据fit缩放／目标编码。

候选首版最多3种＋基线；参数组合最多10、CV最多5fold、资源限额按任务计算。不同算法公平使用同一划分与一致指标。首版默认不自动巨量搜索；LLM只能提出registry内选择与理由，不执行生成训练代码。

## 3. 划分与独立评估

保存split manifest及其hash；row_id在清洗后保持稳定，重复／近重复主体规则在划分前确认并group隔离。缺失标签样本进入独立未标注集，不填补标签。时间特征严格截止预测时点，标签窗口重叠按gap/purge避免泄漏；组内不拆分。边界不清楚needs_input，不静默随机切分。

训练内部CV／验证集用于候选、超参、特征和分类阈值选择。test由评估步骤读取，候选选择期间不给LLM／用户暴露其标签或分数；冻结candidate与pipeline后执行finalize一次。若依据测试结果再改方案，记录新实验并提示测试集已参与选择，不能继续称其独立验收；正式项目需保留新的独立holdout。操作权限与审计降低风险，但不能保证研究人员不会人为泄漏。

回归：MAE/RMSE、残差、区间／分组误差，MAPE遇0目标明确不可用。分类：混淆矩阵、precision/recall/F1、PR-AUC／ROC-AUC按任务与类别条件开放，极不均衡不只报accuracy；选择阈值依据业务代价，测试上不选阈值。探索：稳定性／轮廓等内部指标及样本解释，不能报告无真实标签的“分类准确率”。

数值结果由程序计算；LLM只依据指标与样本误差组织报告，有限脱敏样本不泄漏测试标签。证据不足允许“未优于基线／不适用”成为成功研究结论。

## 4. 数据模型与API

执行服务表：
- experiments(id,tenant,owner,dataset_version_id,plan_id,parent_experiment_id,schema_version,task_type,status,plan_hash,split_hash,code_digest,environment_digest,seed,budget_reserved,started/finished,final_candidate_id,finalized_at)。
- dataset_splits(id,tenant,owner,dataset_version_id,policy,manifest_ref,manifest_hash,heldout_access_policy)；权限可比Dataset更严格。
- experiment_candidates(id,experiment_id,algorithm_key,params_hash,attempt,stage,status,metrics_ref,model_ref,checkpoint_ref,resource_usage,failure_code)。
- experiment_events(id,experiment_id,sequence,event_type,actor,time,payload_redacted)；记录确认／测试访问／重试／取消／导出。

实验、候选、split与文件所有权／tenant约束及父RLS继承；不能用用户传owner/tenant选择数据。写元数据和费用为短事务；训练在外部job，不占PG事务。DatasetVersionimmutable，实验不会修改原版数据。

POST /api/v1/experiments/plans（DatasetRef＋goal）、GET/PATCH /plans/:id、POST /plans/:id/confirm、POST /experiments（confirmed_plan_id＋hash＋幂等键）、GET /experiments/:id、GET /experiments/:id/events（cursor）、POST /experiments/:id/cancel、POST /experiments/:id/finalize（冻结candidate hash）、POST /experiments/:id/export。导出权限与源数据策略再校验；resume使用冻结配置与支持的checkpoint，不改变算法参数。

预测作为独立批处理任务POST /experiments/:id/predict（新DatasetRef）；校验schema、特征顺序、未知类别、版本、资源及模型归属，预测输出不覆盖数据。上线API／模型发布审批是后续范围。

## 5. 执行与预算

专用ml-cpu队列与Worker，设计初始上限2万行／100原始列，编码后特征维数／非零元素／内存分别限额；每job候选数／fit次数／wall time／CPU秒／内存／临时磁盘／产物大小皆有上限。初始建议单job1CPU、2GB、15分钟、执行池并发1作为待压测配置，不在现有同机4GB服务上默认启用，必须实测并留办公余量。

n_jobs与BLAS线程数由资源模板限制，用户不能绕过。模型／超参有计算风险预检；计划先估算再预占，实际执行与模型用量分账，取消／失败保留已消耗，未知账单待核对，不能直接记0。

job隔离、只读授权输入、独立输出、默认无网络、无模型／DB／OAuth密钥；状态上传通过受限job通道而非把全权限数据库URL放进训练进程。对象存储URL按单输入短期授权；导出含客户数据时继承权限。

## 6. 存档与安全加载

实验包保存manifest、schema、清洗／特征／split计划、数据版本／hash、代码、环境锁／镜像digest、参数、seed、基线／候选／最终指标、预测、图表、脱敏日志、说明与权限允许的数据引用。

模型只加载服务自己生成、注册并校验hash／算法／环境／tenant的成果，首版拒绝用户上传pickle/joblib模型。skops或ONNX是后续受控导出候选，不因格式变化便称绝对安全；仍验证支持类型、资源和预测等价。当前官方资料明确pickle类加载有代码执行风险。[scikit-learn模型持久化](https://scikit-learn.org/stable/model_persistence.html)

数据删除／留存到期后，记录处理历史但完整复现可能不再可行；明确状态。实验包脱敏不等于模型不含隐私，权重／预测也按敏感成果管理。

## 7. 页面与逐文件职责

/analytics可进入建模；/experiments/new为目标／标签／划分／特征／候选／预算／确认；/experiments/[id]有数据与规则、阶段、候选对比、误差、资源、版本／导出。TestMetrics面板finalize前不显示隐藏测试结果；ModelWarnings.tsx明确不适用和基线未改善。

Python：app/workbench/ml/contracts.py、registry.py、eligibility.py、split.py、features.py、baseline.py、search.py、train.py、evaluate.py、predict.py、archive.py、repository.py、api.py、workflow.py。split保证row_id与划分；features只构建白名单Pipeline；evaluate是独立final测试入口；archive输出可复现包。

Nest：modules/experiments/{experiments.controller,experiments.service,dto}.ts；签名路由／权限点与前端同步。Next：ExperimentWizard.tsx、SplitReview.tsx、FeatureReview.tsx、AlgorithmCandidates.tsx、BudgetReview.tsx、ExperimentProgress.tsx、MetricComparison.tsx、ErrorAnalysis.tsx、ExperimentArchive.tsx；公开types/experiment.ts。

测试：tests/test_ml_split.py、test_ml_leakage.py、test_ml_pipeline.py、test_ml_metrics.py、test_ml_security.py、test_ml_recovery.py、test_experiment_rls.py。PG migration版本化新增上述表和策略；不运行演示seed。

## 8. 状态、边界与验收

状态draft／needs_input／confirmed／queued／preparing／training／selecting／awaiting_finalize／evaluating／completed／failed／cancel_requested／cancelled。预算预占失败拒绝排队；job超时／OOM／NaN／样本不足／类别缺失分别有错误码。候选失败可继续其他候选但报告完整；全失败不生成假指标。不能将已取消任务“恢复”到原进程，允许新attempt关联并重新预占预算。

ML-01原始／预处理不泄漏测试；02group／时间隔离；03单类／极少样本／缺标签／高类别数；04基线一致与指标黄金值；05test访问／finalize冻结；06恶意模型／脚本拒绝；07资源／重试／取消；08同固定环境复跑指标容差、输入／预测匹配；09新数据schema漂移与未知类别；10跨租户与导出政策；11数据到期后不伪称可完整复现；12基线未改善真实报告。

完成条件：模型能训练不是通过标准；正确划分／合理指标／基线对照／资源隔离／可回溯／实际重跑必须有证据。若导出Excel/PPT报告，另满足双Office标准，不能因为ML正确就跳过文档验收。
