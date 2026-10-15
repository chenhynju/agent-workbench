# M0–M2收尾与M3首批开发记录

日期：2026-10-15，America/Los_Angeles。本次用户明确授权收尾M0–M2并开始M3；此前“只规划、不启动M3”的文档为历史范围，已由本次授权更新。生产ML部署、GPU、付费资源及M4仍未启用。

## 本次续跑补录（11:30 PDT之后）

最新协议修复提交`19ee946`已推送；[CI 38795305537](https://github.com/chenhynju/agent-workbench/actions/runs/38795305537)全部通过：主回归152 passed/22 skipped（20.06秒）、传统ML 15 passed（1.92秒）、独立Torch 30 passed/1 warning（4.81秒）。工件下载至`.test-runs/m3-ci-protocol-19ee946/`，再次独立核对三类checkpoint SHA、epoch恢复模型hash/曲线一致及容器无网络、只读、1CPU/1GB、无宿主bind。以下旧CI结果保留以解释前后边界。

本地聚焦控制测试31 passed（4.73秒），全仓Ruff通过。全量本地首次运行初始化失败，首错为沙箱系统临时目录无法创建pytest编号目录；不是训练拟合失败。工作区basetemp沙箱重试仍长时间停顿；获准隔离方式重试开始正常执行，已输出15个通过标记，但本轮有界验证结束前未完成，已停止，不记完整通过。完整主回归以同提交Linux CI的152 passed/22 skipped为证据，不冒称Windows全量通过。

- 最后已完成的独立CI是[38751396729](https://github.com/chenhynju/agent-workbench/actions/runs/38751396729)，对应`ca59f89`：主回归136 passed/22 skipped（22.84秒）、传统ML 15 passed（5.55秒）、Torch 14 passed/1 warning（4.18秒）。后续代码改动不能沿用此结果冒称已通过计算验证。
- 模型、曲线、独立test及新批预测已下载到`.test-runs/m3-ci-artifacts-final-20261015/`，逐个校验checkpoint SHA256和恢复前后模型hash/曲线一致性。三个任务各120行独立test：回归MAE 0.319765/RMSE 0.449205；二分类macro-F1 0.4；多分类macro-F1 0.291200。分类结果偏弱，仅证明实际计算和指标链路，不证明业务可用或优于线性基线。
- 第一次补充工件的CI `38750382765`训练14项通过，但容器停止后tmpfs已卸载，导出失败。已改为在退出前通过有界压缩证据流导出，并由独立解析器核验；上述最后一次CI已完整通过。失败记录保留。
- 新隔离浏览器fixture登录成功，同账号正常A→B→A及快速B→A通过，切到B时清空A详情，返回A才恢复A版本。截图`.test-runs/m0-fast-aba-20261015.png`。该fixture版本是两行合成数据，不替代此前300行上传→清洗证据。
- 治理期限输入在自动化fill后显示改变，提交后仍是原期限；尚未区分输入事件与产品表单原因，因此到期浏览器场景仍未通过，不把时间推进或接口200当作UI验收。上次fixture有45分钟寿命，本次续跑已超过该期限，不能继续引用为在线环境。
- 本次补充M3固定执行协议的逐action字段白名单、必填字段、epoch边界及checkpoint封套检查。训练禁止带holdout/旧checkpoint，恢复必须带checkpoint和checksum，test/predict禁止训练参数。控制层校验不导入Torch；不替代控制器租户授权、父任务归属、冻结方案及fencing检查。

## 当前实现

新增`app/workbench/torch/`，提供不导入torch框架的严格TorchPlan、MLP架构/CPU/预算白名单、训练集拟合的JSON预处理、小表格回归/二分类/多分类、Dummy/线性基线、验证选best、独立test成员检查、新批次稳定row_id预测、完整训练状态与显式epoch边界暂停/恢复。

checkpoint绑定方案、划分、训练/验证数据hash、代码及CPU框架环境，使用显式weights_only加载；拒绝变更方案、输入或损坏checkpoint。保存优化器、torch/DataLoader/Python/NumPy RNG、best/last模型、早停及曲线；只存聚合基线指标，不把验证行真值塞入checkpoint。实际外部文件加载必须由控制器核对租户/父任务/fencing；本批不开放用户checkpoint上传接口。

复用ML数据引用、特征、标签、预算与划分合同；扩展parse_plan支持TorchPlan，导入控制合同不需要在Office环境安装torch。M3拟合只能在独立CPU环境，不能因为模型代码存在就让旧ML池或办公Worker执行。

## M0–M2本轮进展

- 已重新从原离线源码及锁定依赖资格检查clean/train/test/predict四个真实入口，当前本地ML镜像为`sha256:f574e9d206c4eba9858aa5061b40f31ed751aaff95435cee5cea7e39b1254baf`，不冒称旧镜像环境。
- KMeans真实API→隔离计算→完整包→原件复跑比较通过，`.test-runs/ml-kmeans-close-20261015.log`，1 passed/2 deselected，420.46秒。
- IsolationForest在`.test-runs/ml-explore-close-20261015.log`实际通过；同轮PCA失败发生在执行前只读Docker ps调用超过20秒，整轮1 passed/1 failed/1 deselected，450.05秒，不标整轮通过。
- 新增只读ps/inspect超时最多重试一次；create/start/rm不自动重试，未知执行仍需fencing与回收。`.test-runs/m3-inventory-control-20261015.log`：15 passed，2.41秒，其中包含只读/变更重试边界和Torch控制合同。
- Windows真实崩溃测试改为只终止测试启动的控制进程树，覆盖venv launcher后代；改动后的实际容器恢复结果尚待本轮复测。
- M0隔离浏览器栈再次创建新PG/角色/账号，但API在300秒内未就绪。目录`.test-runs/ml-browser-5b997175-3349-48dc-b55f-fb70d60b1bbe`。本次测试子进程和PG已停止，没有操作共享库。
- 独立只读启动探针`.test-runs/api-startup-import-probe-20261015.log`测得Nest核心导入84.521秒、AppModule导入482.570秒。增加显式`--slow-local-imports`测试开关，仅延长本机隔离fixture就绪等待及有界生命周期，不修改认证/生产请求超时。后续浏览器结果另记录。

## M3验证状态

- `.test-runs/m3-control-retry-20261015.log`：15 passed，131.23秒，控制合同、既有队列/预算/租约回归；没有在Office环境拟合模型。
- 独立Linux CPU依赖为PyTorch `2.13.0+cpu`，从官方CPU索引解析；输入`requirements-torch-cpu.in`，完整hash锁`requirements-torch-cpu.lock`。通过哈希校验后仅安装到`.test-runs/torch-cpu-site-20261015`离线镜像暂存，不安装CUDA或改Office依赖。
- `scripts/prepare-torch-runtime.py`制作隔离镜像源码/依赖上下文；`scripts/qualify-torch-cpu.sh`只使用已资格检查的临时Docker daemon，非root、只读根、无网络、1CPU/1GB/64pids/有界时长运行实际核心测试。
- 本机离线Torch镜像构建传输上下文超时，`.test-runs/torch-cpu-qualification-20261015.log`保留失败；本地Torch池不标合格。
- [真实CI 38748997656](https://github.com/chenhynju/agent-workbench/actions/runs/38748997656)全部通过：主回归136 passed/22 skipped（22.96秒），传统ML核心15 passed（2.26秒），独立Torch计算容器14 passed/1 warning（3.93秒）。真实跑了MLP回归/二分类/多分类、验证选best、120行独立test、新批预测、显式epoch暂停恢复一致性、泄漏/变更输入/损坏checkpoint/取消信号等检查。
- 已下载`.test-runs/m3-ci-evidence-20261015/`并独立核对container.json：network=none、readonly=true、1CPU、1GB、64pids、user=65534:65534、无宿主目录bind。joblib在禁用共享内存的隔离环境降为串行，符合本次单CPU profile，warning未作为并行能力证明。
- 以上是合成计算资格证据，不是租户公开API、完整模型导出或本地Torch池已经验收。补充模型/曲线/预测工件与实际CPU和wall时间分开计量后，将由下一次CI记录最终结果。

## 本批未完成项

M3仍缺公开API/Next训练入口、模型路由Planner适配、checkpoint独立持久化与原子提交、fenced任务resume/预算结算、Torch完整授权包冷启动复跑、真实取消/进程崩溃恢复与端到端浏览器验收。本批显式暂停后的epoch恢复不冒称已完成进程任意时点崩溃恢复。没有生产训练或GPU资格验收。

M0–M2仍保留未通过的浏览器权限/快速切换/到期/派生清理、报告环境冷启动复现和Office/WPS视觉兼容等门槛。当前状态应同时参照[此前精确交接](ML_REMAINING_20261015.zh-CN.md)与本文件，不将“开始M3”写成“M0–M3整体完成”。

## 下一步执行入口

1. 完成M3隔离CPU核心资格验证，失败时保留日志修复，不改成host fit凑通过。
2. PCA单项复测与真实控制器取消/崩溃回归顺序运行，避免不同测试DB并发控制同一个ML池。
3. 在已测冷启动时长内完成M0浏览器验收；测试结束仅关闭自己fixture。
4. 核心通过后再接现有API、RBAC、预算与队列，先01配送回归的真实治理数据纵向链，再07二分类/11多分类。依照[35项清单](ML_DL_DEVELOPMENT_CHECKLIST.zh-CN.md)逐项交付。
