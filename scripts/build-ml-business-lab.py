"""Reproducible synthetic business inputs. Never connects to a database or fits."""
import csv
import html
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/ml-business-lab-20261015'


def field(name, meaning, unit=None, kind='numeric'):
    return {'name': name, 'definition': meaning, 'unit': unit, 'kind': kind}


CASES = [
    ('01_delivery_eta', '配送耗时预估', '物流调度系统导出', 'regression', 'random', 'delivery_minutes', '分钟',
     '包裹出库后到首次成功签收的实际分钟数', '包裹出库、尚未开始配送时',
     [field('distance_km', '计划路线距离', 'km'), field('parcel_kg', '包裹重量', 'kg'), field('stops', '计划停靠站数', '站'), field('traffic_index', '出库时已知拥堵指数', '指数')], 'service', ['standard', 'express'], '按一票包裹估计配送耗时，为调度提供参考，不承诺个人送达时刻。'),
    ('02_retail_demand', '门店次日销量预估', 'POS日结与排班日历', 'regression', 'temporal', 'next_day_units', '件',
     '快照日之后一日的实际销售件数', '快照日闭店、次日开店前',
     [field('sales_last_7d', '快照日前7日销售量合计', '件'), field('next_price', '已确定的次日售价', 'CNY/件'), field('next_promo', '已确定次日促销开关', '0/1'), field('next_weekend', '次日是否周末', '0/1')], 'store_format', ['mall', 'street'], '为一个门店商品组合估计次日销量；库存充足，本包不模拟缺货导致的销量截断。'),
    ('03_energy_load', '厂房次日用电量预估', '电表日汇总与生产排程', 'regression', 'temporal', 'next_day_kwh', 'kWh',
     '快照日之后一日的实际电量', '次日生产开始前、排程已确定时',
     [field('planned_hours', '次日计划开机工时', '小时'), field('planned_units', '次日计划产量', '件'), field('forecast_temp_c', '当时取得的次日气温预报', '摄氏度'), field('last_day_kwh', '快照日已经结算的电量', 'kWh')], 'shift', ['single', 'double'], '估计次日厂房电量以支持排程，气温字段是当时可得预报而不是事后实测。'),
    ('04_support_hours', '企业客户工单工时预估', '客服工单与客户主档', 'regression', 'group', 'resolution_hours', '小时',
     '从工单受理到关闭的实际累计处理工时，不含排队时间', '工单受理且初始结构化字段已填好时',
     [field('affected_seats', '首次报障影响席位数', '席'), field('prior_tickets_30d', '客户过去30天工单数', '单'), field('integration_count', '已登记集成系统数量', '个'), field('initial_severity', '首次受理严重程度1至5', '等级')], 'support_tier', ['basic', 'premium'], '估计新客户工单的处理工时，同一客户的多张工单不能跨训练和测试。'),
    ('05_repair_effort', '设备维修工时预估', 'CMMS维修记录', 'regression', 'group', 'repair_hours', '小时',
     '维修工单从开工到恢复运行的实际工时', '开工前初步检查完成时',
     [field('age_months', '设备服役月数', '月'), field('vibration_mm_s', '开工前测得振动', 'mm/s'), field('fault_count_90d', '过去90日故障次数', '次'), field('complexity', '初检维修复杂度1至5', '等级')], 'machine_type', ['pump', 'conveyor'], '估计未见过设备的维修工时，仅作为排班辅助。'),
    ('06_freight_cost', '货运报价成本预估', 'TMS运输结算台账', 'regression', 'random', 'settled_cost_cny', 'CNY',
     '运输结束后实际结算的承运成本，不含税', '接单报价、实际结算前',
     [field('distance_km', '计划运输距离', 'km'), field('weight_ton', '货物重量', '吨'), field('pallets', '托盘数', '托'), field('fuel_index', '报价时公布燃油指数', '指数')], 'vehicle', ['厢式车', '冷藏车'], '估计新运单的承运成本，用于报价参考，不把最终发票金额作为输入。'),
    ('07_customer_churn', '订阅客户流失预警', 'SaaS客户使用快照', 'binary_classification', 'random', 'churn_30d', None,
     '快照日之后30天内终止付费且未续订记为churn，否则active', '客户月度快照生成时',
     [field('active_days_30d', '快照前30日活跃天数', '天'), field('usage_drop_pct', '过去两个已结束30日窗口用量降幅', '%'), field('tickets_30d', '过去30日工单数', '单'), field('tenure_months', '已付费月数', '月')], 'plan', ['starter', 'team'], '为客户成功团队排列人工回访优先级，不自动取消客户服务。'),
    ('08_late_shipment', '发货延误预警', 'WMS每日出库快照', 'binary_classification', 'temporal', 'late_7d', None,
     '快照后7天观察窗内是否超过已约定发货时限，late为延误，on_time为未延误', '订单已接受、尚未分拣时',
     [field('backlog_orders', '当时仓库待处理单量', '单'), field('staff_on_shift', '已排班人数', '人'), field('items', '本订单商品件数', '件'), field('hours_to_deadline', '受理时距离承诺发货截止的小时数', '小时')], 'warehouse_size', ['medium', 'large'], '预警新订单的发货延误风险，用于人工调度，不使用实际发货时间。'),
    ('09_return_risk', '商品退货风险预警', '电商订单与售后结果', 'binary_classification', 'group', 'returned_14d', None,
     '签收后14天内发起并被受理的退货记为returned，否则kept', '订单付款且尚未发货时',
     [field('order_value_cny', '已支付订单金额', 'CNY'), field('prior_return_pct', '此前已成熟订单的退货比例', '%'), field('item_count', '本次商品件数', '件'), field('size_variants', '本次涉及尺码种类', '种')], 'category', ['apparel', 'home'], '识别需要提前核实尺码或商品说明的订单，同一买家必须分组隔离。'),
    ('10_lead_conversion', '企业销售线索转化预估', 'CRM首次线索快照', 'binary_classification', 'random', 'won_30d', None,
     '线索建立后30天内首次签约记为won，否则not_won', '首次线索登记、销售跟进前',
     [field('company_seats', '线索登记时企业规模', '席'), field('demo_requests', '登记前已主动申请演示次数', '次'), field('site_visits_7d', '登记前7日官网访问次数', '次'), field('budget_kcny', '登记时客户主动声明预算', '千CNY')], 'channel', ['web', 'partner', 'event'], '辅助销售排定联系顺序，不使用事后销售阶段或合同金额。'),
    ('11_quality_grade', '生产批次质量分级', 'MES投料与终检台账', 'multiclass_classification', 'random', 'quality_grade', None,
     '批次最终实验室检验等级A、B或C，按相同已固定检验规程给出', '投料参数确定、终检之前',
     [field('temp_deviation_c', '设定温度相对工艺中心偏差', '摄氏度'), field('pressure_bar', '设定压力', 'bar'), field('material_moisture_pct', '投料前原料含水率', '%'), field('line_speed', '设定线速度', 'm/min')], 'material_type', ['resin_a', 'resin_b'], '提前估计批次质量等级，用于人工复核工艺，不替代终检。'),
    ('12_ticket_routing', '客服工单类别分流', '服务台结构化受理记录', 'multiclass_classification', 'group', 'resolved_category', None,
     '关闭后人工确认的归属为billing、technical或access', '首次受理、尚未派单时',
     [field('invoice_flags', '首次受理勾选账单问题数量', '项'), field('error_flags', '首次受理记录错误码数量', '项'), field('login_flags', '首次受理勾选登录问题数量', '项'), field('affected_users', '首次报障影响人数', '人')], 'product', ['desktop', 'cloud'], '根据结构化字段辅助分流，当前不做自由文本深度学习分类，同一客户必须隔离。'),
    ('13_stock_risk', '库存覆盖风险分级', 'ERP库存日快照', 'multiclass_classification', 'temporal', 'coverage_class_7d', None,
     '快照后7天结束时按实际可售库存/随后固定业务口径日需求分为low、balanced或excess，low小于3天，balanced为3至14天，excess大于14天', '每日闭店库存快照完成时',
     [field('stock_days_now', '用过去7日均销计算的当前库存天数', '天'), field('inbound_units_7d', '已确认未来7日到货量', '件'), field('sales_last_7d', '过去7日销售量', '件'), field('promo_next_7d', '未来7日已确定促销天数', '天')], 'product_group', ['fast', 'slow'], '预测未来覆盖风险等级以辅助补货；本包标签为模拟库存过程结果，不是当前库存阈值直接复制。'),
    ('14_new_site_sla', '新站点服务超时预警', '新站点验收与工单结果', 'binary_classification', 'temporal_group', 'breached_7d', None,
     '工单受理后7天内是否违反约定响应SLA，breached为违约，met为达标', '新站点工单首次受理时',
     [field('open_tickets', '站点当时未结工单数', '单'), field('available_engineers', '当时可用工程师数量', '人'), field('network_latency_ms', '受理时网络延时', 'ms'), field('initial_priority', '首次优先级1至5', '等级')], 'region_type', ['urban', 'remote'], '评估后续上线且未在训练出现的新站点；按时间和站点同时隔离。'),
    ('15_customer_segments', '客户行为分群', '匿名化客户行为汇总', 'exploration', None, None, None, None, '季度结束后分析时',
     [field('orders_90d', '季度订单数', '单'), field('spend_90d_cny', '季度消费金额', 'CNY'), field('recency_days', '距离最近订单天数', '天'), field('discount_share_pct', '使用折扣订单占比', '%')], None, [], '用KMeans分成3组，描述各组行为差异；簇编号不是价值等级，不报告准确率。'),
    ('16_sensor_pca', '设备传感器降维', '设备网关定时采样', 'exploration', None, None, None, None, '批量诊断分析时',
     [field('temp_c', '传感器温度', '摄氏度'), field('current_a', '电机电流', 'A'), field('power_kw', '瞬时功率', 'kW'), field('vibration_mm_s', '振动速度', 'mm/s'), field('pressure_bar', '压力', 'bar'), field('flow_l_min', '流量', 'L/min')], None, [], '将6维传感器压缩为2维用于可视化；展示解释方差，不能将主成分命名为故障原因。'),
    ('17_expense_anomalies', '费用报销异常筛查', '脱敏费用审批导出', 'exploration', None, None, None, None, '申请提交、人工审批前',
     [field('amount_cny', '本次申报金额', 'CNY'), field('items', '报销明细条数', '条'), field('weekend_share_pct', '周末发生费用占比', '%'), field('hours_since_receipt', '票据开具到提交间隔', '小时')], None, [], '用IsolationForest生成异常分数和待复核清单；异常不等于舞弊，没有人工标签不能报告准确率。'),
    ('18_campaign_leads', '活动有效线索量预估', '广告日预算表加活动主档', 'regression', 'group', 'qualified_leads_7d', '条',
     '活动日开始后7天内人工按统一口径确认的有效线索条数', '活动日开始前，日预算和活动主档已确定时',
     [field('planned_spend_cny', '活动日已批准预算', 'CNY'), field('audience_k', '当时计划覆盖受众规模', '千人'), field('prior_ctr_pct', '此前已结束活动点击率', '%'), field('landing_score', '活动开始前固定落地页检查分', '分')], 'channel', ['search', 'social', 'email'], '关联广告日预算与活动主档，估计新活动有效线索量，同一活动的多日记录不能跨集合。'),
]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def write_csv(path, rows, encoding='utf-8-sig'):
    with path.open('w', newline='', encoding=encoding) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_rows(number, meta, count, prediction=False):
    slug, _, _, task, strategy, target, *_ = meta
    features, category, levels = meta[9:12]
    rng = random.Random(20261015 + number * 100 + int(prediction))
    rows = []
    for i in range(count):
        z = [rng.random() for _ in range(6)]
        noise = rng.gauss(0, 1)
        # Independent batches: prediction records do not copy historical rows.
        row = {'record_id': f'{slug[:2]}-{"N" if prediction else "H"}-{i+1:05d}'}
        if strategy in {'group', 'temporal_group'}:
            row['entity_id'] = f'{slug[:2]}-{"NEW" if prediction else "E"}-{i//5:04d}'
        if strategy in {'temporal', 'temporal_group'}:
            if prediction:
                date = datetime(2026, 9, 1, tzinfo=timezone.utc) + timedelta(days=i//2)
            elif strategy == 'temporal_group':
                base = [datetime(2025, 2, 1, tzinfo=timezone.utc), datetime(2026, 1, 10, tzinfo=timezone.utc), datetime(2026, 5, 10, tzinfo=timezone.utc)][i//200]
                date = base + timedelta(days=(i % 200)//2)
            else:
                date = datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)
            row['snapshot_at'] = date.isoformat().replace('+00:00', 'Z')
        if number == 1:
            x = [round(1+29*z[0], 2), round(.2+9*z[1], 2), 1+int(10*z[2]), round(10*z[3], 2)]
            y = max(8, 12+2.2*x[0]+1.8*x[2]+2*x[3]+5*noise)
        elif number == 2:
            x = [70+int(500*z[0]), round(10+40*z[1], 2), int(z[2]>.65), int(z[3]>.7)]
            y = max(0, x[0]/7-0.5*x[1]+18*x[2]+8*x[3]+6*noise)
        elif number == 3:
            x = [round(4+18*z[0], 2), 100+int(900*z[1]), round(5+30*z[2], 2), round(200+800*z[3], 2)]
            y = max(0, 40+17*x[0]+.45*x[1]+2*x[2]+.12*x[3]+25*noise)
        elif number == 4:
            x = [1+int(200*z[0]), int(15*z[1]), int(12*z[2]), 1+int(5*z[3])]
            y = max(.2, .8+.012*x[0]+.3*x[1]+.6*x[2]+1.1*x[3]+noise)
        elif number == 5:
            x = [1+int(120*z[0]), round(.1+12*z[1], 2), int(10*z[2]), 1+int(5*z[3])]
            y = max(.2, .5+.018*x[0]+.5*x[1]+.4*x[2]+1.3*x[3]+noise)
        elif number == 6:
            x = [20+int(1000*z[0]), round(.2+12*z[1], 2), 1+int(20*z[2]), round(.8+.6*z[3], 2)]
            y = max(10, 80+1.2*x[0]+40*x[1]+7*x[2]+120*x[3]+45*noise)
        elif number == 7:
            x = [int(31*z[0]), round(-20+110*z[1], 2), int(12*z[2]), 1+int(48*z[3])]
            score = -1.0-.11*x[0]+.045*x[1]+.14*x[2]-.015*x[3]
            y = 'churn' if rng.random() < 1/(1+math.exp(-score)) else 'active'
        elif number == 8:
            x = [20+int(580*z[0]), 4+int(36*z[1]), 1+int(20*z[2]), 2+int(70*z[3])]
            score = -.7+.005*x[0]-.06*x[1]+.08*x[2]-.035*x[3]
            y = 'late' if rng.random() < 1/(1+math.exp(-score)) else 'on_time'
        elif number == 9:
            x = [round(30+1700*z[0], 2), round(70*z[1], 2), 1+int(8*z[2]), 1+int(5*z[3])]
            score = -3+.0005*x[0]+.05*x[1]+.12*x[2]+.16*x[3]
            y = 'returned' if rng.random() < 1/(1+math.exp(-score)) else 'kept'
        elif number == 10:
            x = [5+int(995*z[0]), int(5*z[1]), int(30*z[2]), round(5+195*z[3], 2)]
            score = -3+.001*x[0]+.55*x[1]+.045*x[2]+.008*x[3]
            y = 'won' if rng.random() < 1/(1+math.exp(-score)) else 'not_won'
        elif number == 11:
            x = [round(-10+20*z[0], 2), round(3+4*z[1], 2), round(.1+5*z[2], 2), round(20+60*z[3], 2)]
            score = abs(x[0])+.7*abs(x[1]-5)+x[2]+.03*x[3]+noise
            y = 'A' if score < 7 else 'B' if score < 11 else 'C'
        elif number == 12:
            x = [int(8*z[0]), int(8*z[1]), int(8*z[2]), 1+int(50*z[3])]
            scores = [x[0]+rng.gauss(0, .8), x[1]+rng.gauss(0, .8), x[2]+rng.gauss(0, .8)]
            y = ['billing', 'technical', 'access'][max(range(3), key=lambda k: scores[k])]
        elif number == 13:
            x = [round(1+25*z[0], 2), int(400*z[1]), 40+int(400*z[2]), int(7*z[3])]
            future_days = x[0]+x[1]/(x[2]/7)-7-1.3*x[3]+2*noise
            y = 'low' if future_days < 3 else 'balanced' if future_days <= 14 else 'excess'
        elif number == 14:
            x = [int(60*z[0]), 1+int(12*z[1]), round(10+240*z[2], 2), 1+int(5*z[3])]
            score = -1+.06*x[0]-.3*x[1]+.004*x[2]+.15*x[3]
            y = 'breached' if rng.random() < 1/(1+math.exp(-score)) else 'met'
        elif number == 15:
            cluster = i % 3
            centers = [[3, 300, 65, 75], [15, 2300, 15, 40], [35, 7500, 5, 10]][cluster]
            x = [round(max(0, c+rng.gauss(0, max(1, c*.15))), 2) for c in centers]
            x[0] = int(x[0])
            x[3] = min(100, x[3])
            y = None
        elif number == 16:
            a, b = rng.gauss(0, 1), rng.gauss(0, 1)
            x = [round(v, 3) for v in [60+5*a+noise, 20+3*a+.4*b, 40+6*a+b, 3+.4*b+.1*noise, 5+.5*a+.2*b, 80+8*b+noise]]
            y = None
        elif number == 17:
            x = [round(max(10, rng.gauss(500, 150)), 2), 1+int(5*z[0]), round(30*z[1], 2), round(2+100*z[2], 2)]
            if i % 31 == 0:
                x = [round(4000+6000*z[0], 2), 15+int(20*z[1]), round(80+20*z[2], 2), round(600+600*z[3], 2)]
            y = None
        else:
            x = [round(300+4700*z[0], 2), round(5+95*z[1], 2), round(.5+5*z[2], 2), 40+int(60*z[3])]
            y = max(0, .008*x[0]+.15*x[1]+2*x[2]+.3*x[3]+6*noise)
        row.update({f['name']: value for f, value in zip(features, x)})
        if category:
            # Campaign master attributes are constant within entity for valid joins.
            row[category] = levels[(i//5 if number == 18 else i) % len(levels)]
        if target and not prediction:
            row[target] = ((int(round(y)) if meta[6] in {'件', '条'} else round(y, 2)) if task == 'regression' else y)
        rows.append(row)
    return rows


def main():
    if OUT.exists():
        raise SystemExit(f'Refusing to overwrite existing lab: {OUT}')
    OUT.mkdir(parents=True)
    tasks = []
    xlsx_numbers = {1, 4, 7, 11, 16, 18}
    for number, meta in enumerate(CASES, 1):
        slug, title, source, task, strategy, target, unit, label, moment, features, category, levels, context = meta
        folder = OUT / slug
        folder.mkdir()
        rows = make_rows(number, meta, 600)
        future = make_rows(number, meta, 60, prediction=True) if target else []
        write_csv(folder / 'history.csv', rows)
        if future:
            write_csv(folder / 'new_batch.csv', future)
        special = []
        if number == 6:
            write_csv(folder / 'history_gb18030.csv', rows, 'gb18030')
            special.append('另附GB18030编码同内容文件，选择编码gb18030；不要与UTF-8版本同时上传。')
            (folder / '04_special_source_prompt.txt').write_text('只读取history_gb18030.csv，编码明确为gb18030，首行为表头。保留全部600行和列，不聚合。distance_km、weight_ton、pallets、fuel_index、settled_cost_cny转decimal，其余列保留字符串。清洗后用于货运成本预估，先给出方案待确认。不要同时上传等价UTF-8文件。\n', encoding='utf-8')
        if number == 18:
            master = [{'entity_id': row['entity_id'], 'channel': row['channel']} for row in rows[::5]]
            write_csv(folder / 'campaign_master.csv', master)
            write_csv(folder / 'campaign_daily.csv', [{k: v for k, v in row.items() if k != 'channel'} for row in rows])
            special.append('多源路径仅上传campaign_daily.csv和campaign_master.csv，按entity_id执行many_to_one左关联；预期600行、120个唯一活动主档键。history.csv是预关联快捷路径，两种路径择一。')
            (folder / '04_special_source_prompt.txt').write_text('上传顺序：文件0为campaign_daily.csv，文件1为campaign_master.csv，均UTF-8 BOM且首行为表头。以文件0为主表，按entity_id左关联文件1，基数many_to_one。主档entity_id必须唯一、120条；关联后必须600行，不允许笛卡尔积、聚合或静默丢行。保留record_id、entity_id和channel为字符串；planned_spend_cny、audience_k、prior_ctr_pct、landing_score、qualified_leads_7d全部转decimal。先给清洗方案待确认，最终明细应与快捷history.csv一致。不要再上传history.csv。\n', encoding='utf-8')
        columns = [field('record_id', '合成唯一记录ID；保留字符串前导零，不作为特征', kind='categorical')]
        if 'entity_id' in rows[0]:
            columns.append(field('entity_id', '合成实体标识；只用于隔离，不作为特征', kind='categorical'))
        if 'snapshot_at' in rows[0]:
            columns.append(field('snapshot_at', '快照UTC时刻；保留完整ISO8601含Z，仅作划分，不截断时区', kind='categorical'))
        columns += features
        if category:
            columns.append(field(category, '预测时已登记类别：'+'、'.join(levels), kind='categorical'))
        if target:
            columns.append(field(target, label, unit, 'numeric' if task == 'regression' else 'categorical'))
        names = [f['name'] for f in features] + ([category] if category else [])
        split = {'strategy': strategy} if strategy else None
        horizon = {2: 1, 3: 1, 8: 7, 13: 7, 14: 7}.get(number, 0)
        if strategy in {'group', 'temporal_group'}:
            split['entity_key'] = 'entity_id'
        if strategy in {'temporal', 'temporal_group'}:
            split.update(time_key='snapshot_at', validation_start='2026-01-01T00:00:00Z', test_start='2026-05-01T00:00:00Z', gap_days=horizon, label_horizon_days=horizon)
        positive = {7: 'churn', 8: 'late', 9: 'returned', 10: 'won', 14: 'breached'}.get(number)
        algorithm = {15: 'kmeans', 16: 'pca', 17: 'isolation_forest'}.get(number)
        sample_unit = ['一票出库包裹', '一个门店商品组合的日快照', '一个厂房的日排程快照', '一个客户的一张客服工单', '一台设备的一张维修工单', '一票运输运单', '一个独立客户的一次成熟月度快照', '一张已受理出库订单', '一个买家的一张订单', '一家企业的一条首次销售线索', '一个生产批次', '一个客户的一张首次受理工单', '一个商品的日库存快照', '一个新站点的一张服务工单', '一个独立客户的季度行为汇总', '一次设备传感器采样', '一张费用报销申请', '一个活动的一天预算及结果记录'][number-1]
        spec = {'task': task, 'goal': context, 'sample_unit': sample_unit, 'features': [dict(f, available_at='before_prediction', privacy='internal') for f in features] + ([{'name': category, 'kind': 'categorical', 'available_at': 'before_prediction', 'privacy': 'internal'}] if category else []), 'seed': 42, 'budget': {'fits': 4 if target else 1, 'wall_seconds': 120, 'memory_mb': 512, 'encoded_features': 1000}, 'resource_profile': 'local-cpu-development-v1', 'questions': []}
        for feature in spec['features']:
            feature.pop('definition', None)
        if target:
            spec.update(target=target, target_unit=unit, label_definition=label, prediction_time=moment, split=split, primary_metric='mae' if task == 'regression' else 'f1_macro', candidates=[{'algorithm': 'linear'}, {'algorithm': 'tree'}, {'algorithm': 'forest'}])
            if positive:
                spec['positive_label'] = positive
        else:
            spec.update(algorithm=algorithm, components=3 if number == 15 else 2)
        dictionaries = []
        for prediction in ([False, True] if target else [False]):
            dictionary = []
            for col in columns:
                name = col['name']
                if prediction and name == target:
                    continue
                role = 'feature' if name in names else 'target' if name == target else 'entity' if name == 'entity_id' else 'time' if name == 'snapshot_at' else 'excluded'
                entry = {'name': name, 'logical_dtype': 'decimal' if col['kind'] == 'numeric' else 'string', 'role': role, 'unit': col['unit'], 'definition': col['definition'], 'privacy': 'internal', 'available_at': 'after_prediction' if role == 'target' else 'before_prediction'}
                if role == 'target':
                    entry['label_definition'] = label
                dictionary.append(entry)
            value = {'schema_version': 1, 'columns': dictionary, 'allowed_purposes': ['view', 'predict', 'export_raw'] if prediction else ['view', 'train', 'llm_profile', 'export_raw', 'export_model', 'predict'], 'expires_at': datetime(2026, 11, 14, 23, 59, tzinfo=timezone.utc).timestamp()}
            write_json(folder / ('prediction_governance.template.json' if prediction else 'governance.template.json'), value)
            dictionaries.append(value)
        numeric = [col['name'] for col in columns if col['kind'] == 'numeric']
        source_prompt = ('读取history.xlsx的History工作表（或等价history.csv，二选一）。' if number in xlsx_numbers else '读取history.csv，UTF-8 BOM编码、首行为表头。')
        cleaning = source_prompt + '保留每一行与全部字段，不分组、不汇总、不抽样。将'+ '、'.join(numeric)+'转换为decimal；其余列保留字符串；空值保留为空，不用全表均值填充。record_id必须保持唯一，不得改成数值。不要产生或猜测标签。不要把数据直接训练，请先给我清洗方案审阅。'
        if 'snapshot_at' in rows[0]:
            cleaning += ' snapshot_at原值是含Z的UTC字符串，请原样保留，不使用丢失时区的日期转换。'
        ml_prompt = '这是合成业务试跑，不用于真实决策。'+context+'\n每行粒度：'+spec['sample_unit']+'。业务时点：'+moment+'。\n只用特征：'+', '.join(names)+'。record_id、entity_id、snapshot_at（若存在）均不是特征。\n'
        if target:
            ml_prompt += '目标列：'+target+'；标签定义必须原样使用：'+label+'。'+('单位：'+unit+'。' if unit else '')+('正类：'+positive+'。' if positive else '')+'\n划分要求：'+json.dumps(split, ensure_ascii=False)+'。主指标：'+spec['primary_metric']+'。包含Dummy基线，最多linear、tree、forest三个候选，总拟合不超过4次；预处理只在训练集拟合，先验证选模并冻结，再独立test。训练后用new_batch.csv登记的新版本批量预测，按record_id回连结果，不要求给新样本补标签。'
        else:
            ml_prompt += '使用'+algorithm+'，'+('3个簇' if number == 15 else '2个主成分' if number == 16 else '输出异常分数与标记')+'。只报告实际内部指标/投影/异常分数，不编造无标签准确率。'
        ml_prompt += '\n预算：独立本地CPU，512MB、120秒上限；不得调用办公Worker执行拟合。规划资料不够时先追问，我确认方案后再执行。报告应说明合成数据局限。'
        followup = '生成面向业务人员的Excel、Word、PPT及Markdown报告，引用实际完成任务的指标和行级结果，说明基线、误差与局限；导出授权完整包并复核附件hash。不得将当前合成结果解释为真实业务收益。'
        if not target:
            followup = '生成探索报告，解释内部指标与业务复核方式；不得把簇编号、主成分或异常标记当作真值，导出完整授权包并尝试原件复跑。'
        write_json(folder / 'experiment.spec.json', {'_instruction': '审阅参考，不是可直接提交API的完整payload；执行时必须绑定服务端真实dataset_ref及governance_hash。', **spec})
        write_json(folder / 'field_dictionary.json', columns)
        (folder / '01_cleaning_prompt.txt').write_text(cleaning+'\n', encoding='utf-8')
        (folder / '02_business_prompt.txt').write_text(ml_prompt+'\n', encoding='utf-8')
        (folder / '03_report_prompt.txt').write_text(followup+'\n', encoding='utf-8')
        checks = ['历史600行，record_id唯一；不得把汇总报表当训练明细。', '治理字段类型必须与清洗后的服务端schema一致，模板只作填表参考。', '只有合格独立本地CPU池可启动实际任务；生产训练保持禁用。']
        if target:
            checks += ['新批次60行且没有目标列；登记独立数据版本及预测用途后再预测。', '检查训练/验证/test至少各20行，分类各集合每类至少5行。', '评价系统是否真实完成与能否解释，不要求合成指标达到固定数值；预测文件不是预先写好的答案。']
        else:
            checks += ['无标签任务不做监督test、不报告准确率。', '无监督完整容器复跑此前受本地创建/回收超时影响，本任务用于复现和验收，不承诺已通过。']
        if strategy in {'group', 'temporal_group'}:
            checks.append('同一entity_id不得跨训练/验证/test，实体ID不入特征。')
        if strategy in {'temporal', 'temporal_group'}:
            checks.append('保留UTC时区、显式时间边界与标签观察窗间隔，允许边界样本被排除。')
        optional = 'history.xlsx与history.csv等价，只上传其中一个。' if number in xlsx_numbers else '使用history.csv。'
        readme = f'# {number:02d} {title}\n\n数据全部为固定种子生成的合成记录，不是公开采集或客户真实资料。\n\n## 业务背景\n\n来源模拟：{source}。{context}\n\n{optional}\n\n## 操作顺序\n\n1. 在数据分析上传历史文件，粘贴01_cleaning_prompt.txt，审阅后执行。\n2. 点击数据版本入口，核验600行、字段类型、来源与hash，按governance.template.json核对并发布治理。模板不是直接导入API。保留截止为2026-11-14 23:59 UTC，到期需重新审阅授权。\n3. 进入该版本实验，粘贴02_business_prompt.txt，核对追问、字段、划分、标签与预算，确认后执行。\n4. '+('先检查验证选择，再独立test；随后将new_batch.csv走同样清洗链路，数值特征转decimal，按prediction_governance.template.json登记预测用途，再执行新版本批量预测。' if target else '查看真实探索结果、行数和内部指标，不做无标签准确率。')+'\n5. 粘贴03_report_prompt.txt生成报告并尝试完整包/原件复跑。报告产物不代表Office/WPS视觉兼容验收。\n\n## 预期检查\n\n'+ '\n'.join('- '+s for s in checks+special)+'\n\n## 需要人工确认\n\n业务时点和标签定义已写入任务描述；若模型仍提出有理由的问题，应回答后重新审阅。不要通过修改hash或跳过权限让测试通过。\n\n## 字段字典\n\n|字段|含义|单位|\n|---|---|---|\n'+'\n'.join(f"|{c['name']}|{c['definition']}|{c['unit'] or '无'}|" for c in columns)+'\n'
        (folder / 'README.zh-CN.md').write_text(readme, encoding='utf-8')
        tasks.append({'number': number, 'id': slug, 'title': title, 'source': source, 'task': task, 'strategy': strategy, 'rows': 600, 'prediction_rows': len(future), 'target': target, 'xlsx': number in xlsx_numbers, 'columns': list(rows[0]), 'numeric': numeric, 'spec': spec, 'history': rows, 'new_batch': future, 'prompts': {'cleaning': cleaning, 'business': ml_prompt, 'report': followup}})
    # Support intermediate for the single artifact-tool workbook builder.
    write_json(OUT / 'authoring-input.json', tasks)
    write_json(OUT / 'catalog.json', [{k: v for k, v in t.items() if k not in {'history', 'new_batch', 'prompts'}} for t in tasks])
    overview = '# 18个机器学习业务试跑任务\n\n全部数据为合成模拟，固定随机种子，可重新生成；不需要外部下载、数据库连接或真实客户信息。业务来源多样，模型输出尚未生成。\n\n**建议先跑01配送耗时，再跑07流失预警、11质量分级；15–17为无监督专项，18为多源关联。**\n\n## 开始前\n\n登录具备数据与实验权限的本地测试环境，选择自己的测试组织；需具备经过资格验证的独立CPU池。浏览器登录页存在不代表后端或训练池已启动。本包不自动启动服务、安装依赖、修改数据库或调用付费模型。生产训练仍禁用。\n\n每个任务目录都有历史文件、三段可复制提示词、字段字典、治理模板、实验审阅参考和操作说明。15个监督任务另有60行无标签新批次。治理模板需对照清洗后的真实schema，实验参考需绑定真实版本/hash，不能原样冒充有效API请求。\n\n## 任务清单\n\n|编号|业务任务|模拟来源|任务类型|隔离策略|\n|---|---|---|---|\n'
    overview += '\n'.join(f"|{t['number']:02d}|[{t['title']}]({t['id']}/README.zh-CN.md)|{t['source']}|{t['task']}|{t['strategy'] or '不适用'}|" for t in tasks)
    overview += '\n\n## 成功标准\n\n能审阅并确认规划、真实独立CPU执行、有来源可追溯的指标/预测、报告如实陈述局限；不是API 200或一段文字声称成功。不以模拟指标推断真实业务收益。预处理拟合只能使用训练数据。监督任务验证选模后冻结模型，再运行独立test。无监督没有准确率。\n\n## 试跑记录\n\n使用trial-record.csv填写真实任务ID、版本ID、验证/test结果、预测行数、报告及复跑结果。起始均NOT_RUN。开始先查看剩余组织CPU/磁盘预算，逐个任务运行；本包不提高配额，不自动重试拟合。\n\n## 当前边界\n\n全部18项只完成输入准备和静态/划分检查，未因此宣称18项端到端通过。此前M0浏览器切换/到期、无监督完整容器复跑、Office/WPS视觉兼容仍有遗留。AI规划可能有必要追问，先审阅再执行。当前是传统机器学习任务，不包含深度学习。\n'
    (OUT / 'README.zh-CN.md').write_text(overview, encoding='utf-8')
    write_csv(OUT / 'trial-record.csv', [{'task': t['id'], 'status': 'NOT_RUN', 'dataset_version': '', 'plan_id': '', 'training_job': '', 'test_job': '', 'prediction_rows': '', 'report_result': '', 'replay_result': '', 'notes': ''} for t in tasks])
    cards = []
    for t in tasks:
        prompts = ''.join(f'<h3>{label}</h3><textarea readonly>{html.escape(t["prompts"][key])}</textarea>' for key, label in [('cleaning', '1. 清洗提示词'), ('business', '2. 业务实验提示词'), ('report', '3. 报告提示词')])
        links = f'<a href="{t["id"]}/history.csv">历史CSV · 600行</a>'
        if t['xlsx']:
            links += f' · <a href="{t["id"]}/history.xlsx">等价Excel</a>'
        if t['prediction_rows']:
            links += f' · <a href="{t["id"]}/new_batch.csv">预测新批次 · 60行</a>'
        cards.append(f'<details><summary>{t["number"]:02d} {html.escape(t["title"])} · {t["task"]}</summary><p>{html.escape(t["source"])} / {t["strategy"] or "无监督"}</p><p>{links} · <a href="{t["id"]}/README.zh-CN.md">业务说明及字段字典</a></p>{prompts}</details>')
    (OUT / 'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>18个业务试跑任务</title><style>body{max-width:1080px;margin:40px auto;padding:0 24px;font:16px/1.7 system-ui;color:#17243b;background:#f7f9fc}details{margin:12px 0;padding:16px 20px;background:white;border:1px solid #d9e1ed;border-radius:8px}summary{cursor:pointer;font-weight:650}textarea{width:100%;box-sizing:border-box;min-height:155px;padding:12px;font:14px/1.65 system-ui;color:#17243b;border:1px solid #b7c7dc}a{color:#164fa2}h1{font-size:28px}h3{font-size:16px}</style><h1>18个机器学习业务试跑任务</h1><p>全部为可复现合成数据。先跑01，再跑07和11；点击任务展开后复制提示词。此页面仅提供试跑资料，不会自动执行或调用模型。</p><p>CSV/Excel二选一上传；预测新批次必须另走清洗与数据版本治理。需要已就绪的本地服务、权限和合格CPU池。<a href="README.zh-CN.md">完整使用说明</a> · <a href="trial-record.csv">试跑记录</a></p>'+''.join(cards)+'</html>', encoding='utf-8')
    print(json.dumps({'output': str(OUT), 'tasks': len(tasks), 'historical_rows': 10800, 'prediction_rows': 900}, ensure_ascii=False))


if __name__ == '__main__':
    main()
