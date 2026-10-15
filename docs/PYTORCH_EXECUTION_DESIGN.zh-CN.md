# R5 PyTorch数据管线、训练与复现详细设计

2026-10-15已获用户授权开始M3；首批CPU训练核心已实现并通过隔离计算CI，公开API/页面和持久化恢复等尚未交付，见[当前实际实施状态](ML_M3_IMPLEMENTATION_STATUS.zh-CN.md)。下文为原设计合同，不代表已全部实现。

实施入口：[机器学习实施设计与新对话交接](ML_IMPLEMENTATION_HANDOFF.zh-CN.md)，M3落实本设计；当前未安装/发布训练池，文件清单为待新增项。

日期：2026-10-13；状态：待实施。继承R4的DatasetVersion、划分、防泄漏、预算和实验存档。首批只开放小型表格MLP分类／回归模板；图片／文本／复杂时间序列、分布式训练与任意用户模型代码是后续专项。

## 1. 用户与执行流程

已确认学习目标→选择PyTorch模板→检查数据／特征／标签／shape→资源与算法参数计划→与传统基线方案并列→确认→DataLoader→训练／验证→最佳checkpoint→冻结→独立测试→预测／误差→脚本／Notebook说明／实验包。

深度学习不默认优于树模型，最终报告必须有同划分传统基线与资源对照；可以结论为“不值得采用神经网络”。没有合格CPU/GPU资源池或未验收环境时入口阻断，不能在现有办公Worker安装torch后不限量训练。

## 2. TorchPlan合同与模板registry

TorchPlan：schema_version、dataset／split／preprocessing refs、template_key/version/code_digest、feature_schema、target_schema、model_config、loss_key、optimizer_config、scheduler_config、loader_config、training_config、resource_profile、reproducibility_policy、checkpoint_policy、export_policy。

首批MLP模板参数限制：input_dim由schema算出而非用户任意填；hidden_dims数量和大小设上限、activation仅registry集合、dropout范围、输出维数由任务／标签映射决定。分类loss与标签类型／shape一致；回归明确目标缩放与反变换，模型预测精度和业务报表舍入分别说明。用户字符串不能作为Python类名／import路径执行。

epoch、batch_size、learning_rate、weight_decay、seed、patience、gradient_clip、num_workers等按profile限额；非有限数值／范围错误422，预算超限429或needs_input。optimizer首批Adam／SGD，scheduler先固定或ReduceLROnPlateau等已测试模板；不通过自由JSON创建任意callback。

## 3. Dataset／DataLoader设计

Dataset只读取不可变数据版本与划分清单；映射稳定row_id到样本，返回features、target、row_id。特征顺序、dtype、维数、类别映射、缺失值规则固定；缺列／重复列／未知类别按已确认策略处理，不自动重新fit。

数值特征转换、标准化和编码fit仅训练，scikit-learn预处理或等价受控参数导出后由Torch消费；训练／推理复用同一版本。模型可用float32，但原始业务金额／标识数据不被覆盖。检查tensor finite、标签合法范围、目标类型、input/target shape与loss兼容。

DataLoader：训练shuffle、验证／测试不shuffle；CPU首版num_workers=0，GPU后续配置workers／pin_memory通过负载验收后开放。generator seed、worker_init_fn受控；collate函数固定模板，禁止上传函数；drop_last只按模型需求明确配置，验证／测试不能丢样本。预测按row_id恢复输入顺序，不以batch位置猜对应关系。

首版分块／内存映射数据由固定格式读取；高维／过大／稀疏转dense预估先拒绝，不能加载后OOM再宣称数据不合格。图片扩展需文件manifest、解码尺寸／通道限制及训练增强／测试固定转换，文本扩展需固定tokenizer版本与许可，均另专项验收。

## 4. 训练与评价

初始化模型／种子→train模式→zero_grad→forward→loss→backward→可选受控clip→step→验证eval/no_grad→记录epoch指标→scheduler／早停→保存checkpoint。每阶段检查NaN／Inf、梯度异常、样本计数和资源。

最佳模型只依据验证指标，test不进入早停／epoch／阈值选择；最终test使用冻结best checkpoint和预处理。损失加权按实际样本数汇总，不把不同batch的均值直接平均；分类／回归指标与R4统一定义。train／validation曲线、训练时间、参数数／资源、传统基线、误差／不确定性边界进入报告。

混合精度／梯度累积／GPU确定性为可选模板配置，只有验收后开放；记录scaler／累积边界，首版不承诺任意GPU算子确定性。出现不支持确定性算子明确failed或用户重新确认另profile，不静默关闭。OOM不能无限减batch重试：只有计划允许的有限batch候选可重试，记录新的attempt／参数／预算，否则失败。

## 5. Checkpoint与恢复合同

checkpoint包含model state_dict、optimizer／scheduler状态、epoch完成边界、early_stop／best metric状态、CPU／CUDA RNG状态、DataLoader generator seed／状态、Python／NumPy RNG的受控JSON表示、预处理与split hash、代码／环境digest、资源profile、版本与完整性manifest。

首版只承诺epoch边界恢复；中途崩溃重跑未提交epoch。不得宣称精确mid-batch恢复；以后加入sampler／optimizer-step／gradient accumulation状态再单独验收。checkpoint和epoch提交为不可变文件＋manifest，先写临时、完成hash校验再提交元数据，避免读取半截模型。

恢复时核对租户／实验／输入／划分／算法／预处理／库与代码版本；参数变化创建新实验而非伪装resume。不同device／环境恢复属于显式迁移，需要声明复现范围和再验收。冻结配置的job失败重试有新attempt及预算预占，旧fencing token不能上传新的checkpoint或结算。

## 6. 模型加载、资源与隔离

仅加载服务自身生成并注册、hash验证、属于授权实验的checkpoint；首版不接受用户上传.pt/.pth/pickle或远程模型代码。torch.load使用明确weights_only与map_location的受控策略，但它不是允许任意文件进入加载器的理由；文件大小／tensor数／shape／资源限制和来源验证仍必需。

CPU与GPU专用队列；每job只获得本次输入与写输出范围，没有数据库／LLM／OAuth密钥，网络默认关闭。缓存的预训练模型未来由独立下载审批流程建立可信registry，不在训练任务中按用户URL下载。

resource_profile锁定OS、Python、PyTorch／CUDA／驱动、device种类、容器digest、CPU/内存／显存／GPU数／wall time／临时空间上限。初始表格CPU模板限小样本／低维、epoch≤50、单任务并发1作为待压测默认提案；GPU启用前需独立环境和成本验收，不给现有2核／4GB同机服务默认增加训练负载。

GPU缺失不静默改CPU；GPUOOM不静默改算法；预占预算／实际GPU时长与模型Token分开记账。取消发送给job管理器，进程组／容器已停止且GPU资源释放后才标cancelled。设备掉线、驱动不兼容、worker丢失、磁盘不足、checkpoint损坏均有独立错误码。

## 7. 数据模型、API与页面

复用experiments／candidates／splits／events，增加experiment_checkpoints(id,experiment_id,candidate_id,tenant,owner,attempt,epoch,kind,last_or_best,state_hash,storage_ref,manifest_ref,code_digest,environment_digest,status,created)；GPU资源分配记录job_resource_allocations(job_id,pool,device,lease,fencing_token,status,usage_ref)由调度器管理，用户不可传任意设备路径。表与RLS版本化migration，父资源tenant一致。

公开API：POST /experiments/plans/torch；GET /compute/profiles（只返回允许资源和可用状态）；POST /experiments/:id/resume（checkpoint_id／hash）；GET /experiments/:id/checkpoints；POST /experiments/:id/predict；POST /experiments/:id/export。其他确认／启动／取消／finalize复用R4合同。resume必须由服务核对checkpoint，不能提交本地文件路径。

页面复用实验向导，增加TorchTemplatePicker.tsx、TensorSchemaReview.tsx、TrainingOptions.tsx、ComputeProfilePicker.tsx、LearningCurves.tsx、CheckpointTimeline.tsx、ResumeReview.tsx；显示epoch进度、验证曲线、实际资源和错误。test面板finalize前隐藏；训练完成不自动“部署模型”。

## 8. 逐文件职责与产物

Python拟新增app/workbench/torch/contracts.py、registry.py、dataset.py、preprocessing.py、loader.py、models.py、losses.py、trainer.py、metrics.py、checkpoint.py、evaluate.py、predict.py、export.py、workflow.py；隔离执行入口torch_job.py。trainer不含HTTP／DB凭据；checkpoint管原子提交与恢复；export生成受控脚本和解释Notebook。

共享jobs/resources.py管理device与时限；Nest experiments DTO增加torch模板类型及checkpoint代理，路径／资源白名单同步；前端types/torch-experiment.ts镜像公开合同。生产torch依赖使用独立镜像／锁，不塞进普通Office镜像；CPU／GPU镜像分别测试。

实验包：manifest、schema、split refs、preprocessing params、config、dataset.py、train.py、evaluate.py、predict.py、model架构版本、trusted state_dict／checkpoint、依赖锁／镜像digest、指标／预测、训练曲线、README／Notebook。代码清楚演示Dataset／DataLoader／tensor／loss／训练／验证／加载流程；Notebook是可复核说明，不允许用户任意单元格在生产执行。

## 9. 复现定义与验收

固定数据／划分／代码／环境／seed可要求相同CPU profile下指标和预测在声明容差内一致；不同硬件／版本不承诺按位相同。容差由固定样本和业务要求制定并记录，不能拿很大容差掩盖算法错误。

TOR-01shape／dtype／label错误；02验证与测试不丢样本；03训练-only fit；04有限样本指标黄金值；05固定环境重复训练；06epoch中断恢复、完整checkpoint和best选择；07损坏／外来模型拒绝；08NaN／OOM／超时／磁盘与GPU缺失；09取消释放资源与旧worker fencing；10预测row_id顺序／新schema／未知类；11跨租户／导出留存；12传统基线与test不参与选择；13导出脚本在干净锁定环境重跑；14CPU／GPUprofile各自证明兼容，未跑不勾选。

完成门槛：真实训练／独立评估／checkpoint恢复／导出重跑／预算与隔离证据齐全；研究结果可以不优于基线，但报告必须诚实。生成的Excel/PPT汇报仍另做WPS与Microsoft验收。

## 10. 官方实现依据

[Dataset与DataLoader](https://docs.pytorch.org/tutorials/beginner/basics/data_tutorial.html)、[保存与加载](https://docs.pytorch.org/tutorials/beginner/saving_loading_models.html)、[复现限制](https://docs.pytorch.org/docs/stable/notes/randomness.html)。具体版本在实施时锁定，不使用资料中的示例版本作为项目已安装版本。
