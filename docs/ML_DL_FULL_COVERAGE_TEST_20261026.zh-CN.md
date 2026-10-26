# ML/DL已集成算法全覆盖测试报告

日期：2026-10-26（北京时间）。测试代码提交`2926bff`。
[最终CI运行：40268226788](https://github.com/chenhynju/agent-workbench/actions/runs/40268226788)；三个作业成功，工件已下载并核验。

**结论：传统ML全部41个合法算法×任务组合通过；MLP三类可学习样例通过。原分类压力样例运行和恢复正确，但效果较差，不算业务效果合格。**

| 范围 | 场景 | 结果 |
|---|---:|---|
| 回归 | 13 | 真实候选自然胜出、冻结、独立test、新批预测通过 |
| 二分类 | 9 | 全部通过，合成test F1-macro 0.9666–1.0000 |
| 多分类 | 9 | 全部通过，合成test F1-macro 0.9744–1.0000 |
| 聚类/降维/异常 | 10 | 固定入口、真实拟合、逐行结果与模型hash通过 |
| PyTorch MLP | 3类任务×2种样例 | 可学习性、压力运行与epoch恢复分开记录 |

## 测试执行与隔离

- ML：98 passed，5.12秒，含41项全覆盖及原57项回归。
- Torch：33 passed，3.81秒，1 warning（joblib在隔离环境自动串行运行）。
- 主回归：164 passed / 24 skipped，23.04秒；不安装训练框架的Office环境跳过训练模块，由上述独立容器执行。
- 本地控制合同：40 passed，8.30秒，不执行fit。

实际inspect确认两个计算容器均无网络、只读根目录、非root、1 CPU、1 GiB内存、禁swap扩容、64进程、IPC none、capabilities全部移除、no-new-privileges、64 MiB临时目录；任务超时600秒。依赖构建阶段可联网，真正计算阶段断网，无平台密钥注入。没有借Office Worker训练。
版本：Python 3.12.15、scikit-learn 1.7.2、NumPy 2.3.3、Torch 2.13.0+cpu。
- ML镜像：`sha256:ae963f561d7569611af06b0f717e9d37a570a77566275f3cb4cce2f2c8dd3b31`。
- Torch镜像：`sha256:0c984f6cb2bf88dcfa8ae14eb3347e51c594ea5ddac52d3092612f09b906c66d`。

三类MLP checkpoint字节SHA256已核对；完整训练和epoch恢复后的模型hash相同、曲线一致。工件只含合成数据。

## MLP：效果与执行链分别看

| 任务 | 可学习样例独立test | 原压力样例独立test |
|---|---|---|
| regression | mae 0.034184，120行 | mae 0.319765，120行 |
| binary_classification | f1_macro 0.975207，121行 | f1_macro 0.400000，120行 |
| multiclass_classification | f1_macro 1.000000，121行 | f1_macro 0.291200，120行 |

两组结果均保留。分类压力样例F1为0.4000和0.2912，效果不合格；可学习样例的高分不能掩盖这一点。训练参数和验收阈值在运行前固定，test未用于早停或选最佳epoch。不能从合成样例推导真实业务收益。

## 覆盖范围与首轮失败

监督矩阵来自实际注册白名单。每项真实拟合Dummy+候选，候选在验证集自然胜出后才冻结，再独立test和预测。明确断言冻结者是被测算法，避免Dummy胜出却冒称候选完整闭环。
探索检查固定入口、row_id、模型hash、标签/投影/异常分数；另检验估计器真实predict/transform能力。层次、DBSCAN、谱聚类不伪造predict；不造无标签准确率。谱聚类图不连通会写入diagnostics。
原57项回归还检查训练内预处理、随机/实体/时间/时间实体划分、test隔离、篡改拒绝、资源上限、未收敛拒绝和正类评分方向；这不等于穷举所有算法×参数×划分。
首轮及补齐日志后的第二轮失败记录保留在CI。18项分类失败来自本次测试硬编码test=120行，而分层取整后实际121/122行；已修正为核对冻结清单的行数和逐行ID。未修改划分实现，未降低指标阈值。日志收集现已先保存原始输出和逐项工件，再判定退出码。

## 尚未验收

- 本次是合成数据计算内核白名单覆盖，不是生产全产品验收；未部署或开放生产训练。
- 没有穷举全部参数、极端数据或每种算法与所有划分；业务效果需真实数据独立验证。
- 新算法完整包冷启动复跑、真实浏览器流程、生产用途/留存与Office报告兼容仍需独立验收。
- 探索估计器支持新数据不代表公开探索预测API已实现。CNN/RNN/Transformer尚未集成，不算入覆盖分母。

## 查看证据和复现

- CI工件`ml-full-coverage-evidence`：逐项JSON、测试日志、3份监督合成CSV、容器/镜像inspect。
- CI工件`torch-cpu-core-evidence`：实际模型/checkpoint、曲线、指标、恢复和可学习样例。
- 本机工件目录：`.test-runs/ml-full-coverage-final/ml`与`.test-runs/ml-full-coverage-final/torch`；完整日志`.test-runs/ml-full-coverage-final-ci.log`。
- 源码：`tests/test_ml_full_coverage.py`、ML原回归文件、`tests/test_torch_core.py`；依赖锁、独立Dockerfile与CI参数均在仓库。重跑当前CI即可复现，禁止借Office环境fit。
- 报告生成：`python scripts/build-ml-full-coverage-report.py --evidence .test-runs/ml-full-coverage-final --run-id 40268226788 --commit 2926bff`。

## 41项逐一结果

| 任务 | 算法 | 测试集结果 | 冻结模型 | 新数据操作 |
|---|---|---|---|---|
| binary_classification | forest | F1-macro 1.000000 | forest | 固定协议新批预测通过 |
| binary_classification | gaussian_nb | F1-macro 0.983333 | gaussian_nb | 固定协议新批预测通过 |
| binary_classification | gradient_boosting | F1-macro 1.000000 | gradient_boosting | 固定协议新批预测通过 |
| binary_classification | knn | F1-macro 0.983278 | knn | 固定协议新批预测通过 |
| binary_classification | lda | F1-macro 0.974960 | lda | 固定协议新批预测通过 |
| binary_classification | linear | F1-macro 0.983333 | linear | 固定协议新批预测通过 |
| binary_classification | qda | F1-macro 0.966556 | qda | 固定协议新批预测通过 |
| binary_classification | svm | F1-macro 0.983278 | svm | 固定协议新批预测通过 |
| binary_classification | tree | F1-macro 1.000000 | tree | 固定协议新批预测通过 |
| exploration | agglomerative | {"algorithm":"agglomerative","cluster_count":3,"noise_count":0,"silhouette":0.9613155975619375,"meaning":"internal_structure_excluding_noise_not_accuracy","new_sample_prediction":false,"diagnostics":[]} | agglomerative | none（估计器；公开探索预测未实现） |
| exploration | dbscan | {"algorithm":"dbscan","cluster_count":3,"noise_count":0,"silhouette":0.9613155975619375,"meaning":"internal_structure_excluding_noise_not_accuracy","new_sample_prediction":false,"diagnostics":[]} | dbscan | none（估计器；公开探索预测未实现） |
| exploration | fast_ica | {"algorithm":"fast_ica","meaning":"embedding_not_supervised_accuracy"} | fast_ica | transform（估计器；公开探索预测未实现） |
| exploration | gmm | {"algorithm":"gmm","cluster_count":3,"noise_count":0,"silhouette":0.9613155975619375,"meaning":"internal_structure_excluding_noise_not_accuracy","new_sample_prediction":true,"diagnostics":[],"aic":-1087.9679382522909,"bic":-1032.21810339665,"converged":true} | gmm | predict（估计器；公开探索预测未实现） |
| exploration | isolation_forest | {"algorithm":"isolation_forest","meaning":"screening_requires_business_review"} | isolation_forest | predict（估计器；公开探索预测未实现） |
| exploration | kernel_pca | {"algorithm":"kernel_pca","meaning":"embedding_not_supervised_accuracy"} | kernel_pca | transform（估计器；公开探索预测未实现） |
| exploration | kmeans | {"algorithm":"kmeans","inertia":0.44409156594582044,"silhouette":0.9613155975619375,"meaning":"internal_cluster_structure_not_accuracy"} | kmeans | predict（估计器；公开探索预测未实现） |
| exploration | pca | {"algorithm":"pca","explained_variance_ratio":[0.9991954658539922,0.00044161714004712315]} | pca | transform（估计器；公开探索预测未实现） |
| exploration | spectral | {"algorithm":"spectral","cluster_count":3,"noise_count":0,"silhouette":0.9613155975619375,"meaning":"internal_structure_excluding_noise_not_accuracy","new_sample_prediction":false,"diagnostics":["neighbor_graph_disconnected_review_required"]} | spectral | none（估计器；公开探索预测未实现） |
| exploration | truncated_svd | {"algorithm":"truncated_svd","meaning":"embedding_not_supervised_accuracy","explained_variance_ratio":[0.999195465853992,0.00044161714004712304]} | truncated_svd | transform（估计器；公开探索预测未实现） |
| multiclass_classification | forest | F1-macro 0.991440 | forest | 固定协议新批预测通过 |
| multiclass_classification | gaussian_nb | F1-macro 0.982906 | gaussian_nb | 固定协议新批预测通过 |
| multiclass_classification | gradient_boosting | F1-macro 1.000000 | gradient_boosting | 固定协议新批预测通过 |
| multiclass_classification | knn | F1-macro 0.975573 | knn | 固定协议新批预测通过 |
| multiclass_classification | lda | F1-macro 0.982906 | lda | 固定协议新批预测通过 |
| multiclass_classification | linear | F1-macro 0.991452 | linear | 固定协议新批预测通过 |
| multiclass_classification | qda | F1-macro 0.983379 | qda | 固定协议新批预测通过 |
| multiclass_classification | svm | F1-macro 0.974355 | svm | 固定协议新批预测通过 |
| multiclass_classification | tree | F1-macro 0.991440 | tree | 固定协议新批预测通过 |
| regression | bayesian_ridge | MAE 0.000000 / RMSE 0.000000 / R² 1.0 | bayesian_ridge | 固定协议新批预测通过 |
| regression | elastic_net | MAE 1.677394 / RMSE 1.930565 / R² 0.8406625634214703 | elastic_net | 固定协议新批预测通过 |
| regression | forest | MAE 0.127534 / RMSE 0.162581 / R² 0.9988699790201375 | forest | 固定协议新批预测通过 |
| regression | gaussian_process | MAE 0.153445 / RMSE 0.264828 / R² 0.9970016906436017 | gaussian_process | 固定协议新批预测通过 |
| regression | gradient_boosting | MAE 0.099252 / RMSE 0.122650 / R² 0.9993568941851899 | gradient_boosting | 固定协议新批预测通过 |
| regression | kernel_ridge | MAE 0.153825 / RMSE 0.266483 / R² 0.996964103442748 | kernel_ridge | 固定协议新批预测通过 |
| regression | knn | MAE 0.191757 / RMSE 0.240497 / R² 0.9975273094094305 | knn | 固定协议新批预测通过 |
| regression | lasso | MAE 0.807459 / RMSE 0.935425 / R² 0.9625918082211704 | lasso | 固定协议新批预测通过 |
| regression | linear | MAE 0.011705 / RMSE 0.013470 / R² 0.999992243556309 | linear | 固定协议新批预测通过 |
| regression | ordinary_least_squares | MAE 0.000000 / RMSE 0.000000 / R² 1.0 | ordinary_least_squares | 固定协议新批预测通过 |
| regression | polynomial_ridge | MAE 0.011873 / RMSE 0.013715 / R² 0.99999195854116 | polynomial_ridge | 固定协议新批预测通过 |
| regression | svm | MAE 0.116780 / RMSE 0.207000 / R² 0.9981681506421521 | svm | 固定协议新批预测通过 |
| regression | tree | MAE 0.176439 / RMSE 0.219866 / R² 0.9979333581450701 | tree | 固定协议新批预测通过 |

数据、方案、划分、验证/独立test指标、预测样例与模型hash见CI工件和本机ML证据目录；精简汇总见本报告旁的summary.json；每类监督任务使用相同数据，并独立按预声明方案执行。
探索方法没有无标签准确率；transductive方法不伪造predict。MLP三类任务及恢复证据由独立torch工件提供。
