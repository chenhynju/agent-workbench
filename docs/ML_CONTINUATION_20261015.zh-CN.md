# 2026-10-15 M0–M2续跑状态（开发中）

本记录是正在执行的增量交接，不是完成或部署声明。未部署生产、未修改生产schema/权限/密码、未初始化Git、未运行seed。保护的Office共享文件未修改；复用其固定清洗和报告工具。

## 已实现的增量

- M0复用另一轮新增的原件策略、登记副本和共享引用保护。新增ML任务多数据版本依赖，预测输入到期也取消运行、隐藏结果并清理模型副本/输入/输出/归档/报告。主执行schema仍为4；ML子schema为3，新增表使用增量迁移及FORCE RLS，接口缺迁移时关闭。
- M1实验API/Nest/Next入口、严格方案、修订确认/hash冻结、真实Planner/Reviewer异步任务、独立训练/test/新版本预测任务、CPU预算预占结算、租约fencing、创建结果不确定的孤儿容器恢复、取消回收、持久文件空间预占。生产训练关闭。
- M2探索方案接入持久任务，KMeans/PCA/IsolationForest使用真实内部指标。新增实际误差行、ReportWriter与独立Reviewer、授权完整/引用归档、原始数据清洗→新训练容器→新test容器→新版本清洗/预测的固定复跑程序。报告复用既有Excel/Word/PPT固定工具，尚无本轮Office兼容/版式验收。
- 新清洗版本记录固定执行源码及SHA256；旧版本没有执行源码时完整包拒绝，引用包明确缺失。

## 已取得证据及失败边界

- `.test-runs/ml-expanded-core-final.log`：19项真实核心计算通过，97.51秒；包含回归/分类/划分及三种探索入口。Windows核心测试不证明业务容器、浏览器或生产池验收。
- `.test-runs/ml-console-expanded-lint.log`：Nest类型检查与Next lint通过。此后源码仍有增量，最终验证待收齐。
- `.test-runs/ml-real-vertical.log`：签名API→预算/持久任务→真实4fits→冻结→独立test已实际运行；整项失败，测试误差0.120922547611453，错误沿用了另一份合成数据的0.03阈值。现改为与此次真实Dummy基线比较，保留原失败。
- `.test-runs/ml-real-vertical-2.log`：健康检查超时503，整项失败。
- `.test-runs/ml-real-vertical-3.log`：容器创建RPC不确定，任务保持running未冒充完成。现延长有界创建与租约，登记不确定状态并恢复孤儿容器；完整复测待执行。
- 新版离线镜像先因NTFS构建上下文遍历超时终止；已改本地Linux磁盘构建，镜像构建成功。随后实际原件清洗入口发现engine没有issues_count键；已修复为真实issues长度。此轮复跑尚未PASS。
- 固定依赖从官方PyPI下载到`.test-runs/ml-replay-wheels`，不修改Office虚拟环境。训练/复跑均在独立无网络非root只读CPU容器，有限CPU/RAM/PID/临时磁盘，平台密钥不进入容器。已有合格旧入口证据不替代新版验证。

## 下一步（继续执行中）

1. 等待修复后runtime-source打包完成，再运行`scripts/start-qualified-ml-pool.sh`，验证clean/train/test/predict实际执行和原始v1行hash。
2. 使用新pool-config执行`tests/test_ml_vertical.py`，验证新版本预测、引用/完整归档、原件复跑、真实团队角色和预算结算。保存成功及失败证据，不以API200代替训练。
3. 完成当前生命周期/预算回归、真实隔离PG/FORCE RLS，及最终Nest/Next隔离构建。
4. 实际浏览器验证M0同账号A/B/A、失效/无权限，以及M1–M2完整业务入口。没有浏览器证据的项保持NOT_RUN。
5. 更新实施/测试/操作/运维及M0交接文档和一次性自动化记忆。M0/M1/M2目前都不标整体完成。
