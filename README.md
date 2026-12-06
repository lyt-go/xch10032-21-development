# 水文水资源监测系统

水文工程师、测站值守员和数据分析师共同管理水文测站的流量水位监测，记录水质采样数据和洪水预警，核验报汛数据后编制水资源公报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/reply.py     办件答复回执：按答复号查卷宗、补发、回执、领取
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据（支持单事务多模块）
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 测站登记 | `station_register` | 测站档案 | 测站编号、测站名称、所在流域 |
| 水位监测 | `water_level` | 水位数据 | 关联测站、水位值、警戒水位 |
| 流量监测 | `flow_rate` | 流量数据 | 关联测站、流量值、流速 |
| 雨量监测 | `rainfall_monitor` | 雨量数据 | 关联测站、时段雨量、日雨量 |
| 水质监测 | `water_quality` | 水质数据 | 采样断面、采样深度、水温 |
| 泥沙测验 | `sediment_test` | 泥沙数据 | 关联测站、含沙量、输沙率 |
| 洪水预警 | `flood_warning` | 预警信息 | 预警编号、影响流域、预警等级 |
| 报汛电报 | `report_telegram` | 报汛档案 | 发报测站、发报时间、水情要素 |
| 仪器校准 | `instrument_calib` | 校准记录 | 仪器名称、仪器编号、校准参数 |
| 地下水监测 | `groundwater_level` | 地下水位 | 监测井号、井位坐标、地下水埋深 |
| 水资源公报 | `water_resource` | 公报档案 | 公报年份、公报范围、水资源量 |
| 水库运行 | `reservoir_oper` | 调度档案 | 水库名称、库水位、库容 |
| 流域调查 | `basin_survey` | 调查报告 | 调查流域、调查内容、地貌特征 |
| 应急演练 | `emergency_drill` | 演练记录 | 演练方案、参与单位、演练科目 |
| 资料整编 | `hydrology_archive` | 整编档案 | 整编年度、整编项目、原始数据 |
| 污染事件 | `pollution_event` | 事件档案 | 事件编号、发生河段、污染物 |
| 经费预算 | `expend_budget` | 预算台账 | 预算项目、预算年度、预算金额 |
| 公众服务 | `public_service` | 服务记录 | 服务内容、服务对象、服务方式 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 办件答复回执（公众服务 ↔ 资料整编）

公众服务可凭**办件答复号（原答复号/送达号）**查询历史所用整编档案，把原件与后来
单位更正补发的材料分开立卷、分开查询。领域规则：

- 首次答复生成不可变的原答复号（如 `BJ-2026-STAT003-A01`），凭原号总能取回当时所发的表号与版本。
- 同站同年的独立办件按 A、B、C…… 分配序号，互不串号；办件 B 的材料不能作为办件 A 的已发答复。
- 单位更正补发挂在原答复下；**同一版档案在同一办件只记一份**可查处置，重复补发被拒绝。
- 送达回执可能延迟甚至不返回，回执登记幂等；补发回执未返回时，另一窗口仍可凭原答复号继续办理领取。
- 窗口领取幂等（同窗口重复领取沿用既有凭据），并给出**本次凭据**与**下一次可领取凭据**，序号不撞号。
- 资料整编通过办件索引消费公众服务的发送事实，审查档案引用时区分 `original`（原发送依据）与 `corrected`（勘误后的材料）。

### 专用接口（前缀 `/api/reply`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/reply/lookup?reply_no=` | 公众服务入口：按答复号查卷宗、发送事实链、档案引用与下一领取凭据 |
| POST | `/api/reply/dispatch` | 窗口首次发送答复，生成原答复号 |
| POST | `/api/reply/reissue` | 单位更正补发（同版只记一份） |
| POST | `/api/reply/receipt` | 送达回执确认（延迟/重复均幂等） |
| POST | `/api/reply/pickup` | 凭原答复号窗口领取（回执未返回也可办） |
| POST | `/api/reply/archive-link` | 整编档案关联办件索引，区分原件/勘误 |
| GET | `/api/reply/cases/{case_id}/facts` | 整编消费的本办件发送事实 |
| GET | `/api/reply/archive-index` | 整编视角办件索引总览 |

前端入口：导航「办件答复回执查询」（路由 `/reply-lookup`，视图 `ReplyLookupView.vue`）。

### 测试

```bash
cd backend
.venv/bin/python -m unittest tests.test_reply_receipt -v
```

