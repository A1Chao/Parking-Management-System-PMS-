<div align="center">

<img src="docs/images/hero-banner.svg" alt="智慧停车管理系统 Hero Banner" width="100%" />

<br />

[![Python](https://img.shields.io/badge/Python-3.10%2B%20%7C%203.12-3776AB?logo=python&logoColor=white)](#技术栈选型)
[![Django](https://img.shields.io/badge/Django-4.2%20~%205.2-092E20?logo=django&logoColor=white)](#系统架构设计)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)](#54-数据库模型-er-与状态机流转)
[![HyperLPR3](https://img.shields.io/badge/LPR-HyperLPR3%20ONNX%20(CPU)-7C3AED)](#51-双模式车牌识别与离线-onnx-推理流水线)
[![Offline Ready](https://img.shields.io/badge/Deployment-100%25%20Offline%20Ready-059669)](#核心特性与设计亮点)

**面向校园、园区与政企停车场的 Web 智慧停车综合管理平台**  
集 **双模式车牌识别** · **动态自然日阶梯计费** · **月卡全周期管理** · **可视化分区车位图** · **交互式下钻数据看板** · **异常监控与审计日志** 于一体，静态资源与深度学习权重 **100% 本地化离线可运行**。

[核心特性](#核心特性与设计亮点) · [架构设计](#系统架构设计) · [功能与权限](#功能模块与角色权限) · [核心机制图解](#核心引擎与业务流程详解) · [快速部署](#快速开始本地部署指南) · [API 速查](#路由与-api-接口速查) · [自动化测试](#自动化测试) · [常见问题](#常见问题与排障-faq)

</div>

---

## 目录

- [核心特性与设计亮点](#核心特性与设计亮点)
- [系统架构设计](#系统架构设计)
  - [技术栈选型](#技术栈选型)
- [功能模块与角色权限](#功能模块与角色权限)
  - [九大业务模块详解](#九大业务模块详解)
- [核心引擎与业务流程详解](#核心引擎与业务流程详解)
  - [5.1 双模式车牌识别与离线 ONNX 推理流水线](#51-双模式车牌识别与离线-onnx-推理流水线)
  - [5.2 车辆出入场道闸核心判定流程](#52-车辆出入场道闸核心判定流程)
  - [5.3 纯函数计费引擎与跨自然日切分算法](#53-纯函数计费引擎与跨自然日切分算法)
  - [5.4 数据库模型 ER 与状态机流转](#54-数据库模型-er-与状态机流转)
- [项目目录结构](#项目目录结构)
- [快速开始（本地部署指南）](#快速开始本地部署指南)
  - [默认演示账号](#默认演示账号)
- [环境变量与业务参数配置](#环境变量与业务参数配置)
- [路由与 API 接口速查](#路由与-api-接口速查)
  - [统一 Ajax 响应规范](#统一-ajax-响应规范)
- [自动化测试](#自动化测试)
- [常见问题与排障 (FAQ)](#常见问题与排障-faq)
- [上传 GitHub / 生产部署检查清单](#上传-github--生产部署检查清单)

---

## 核心特性与设计亮点

1. **全链路 100% 离线本地化部署**  
   前端依赖（Bootstrap 5、Bootstrap Icons 字体、ECharts 5）与后端车牌识别深度学习权重（3 个 ONNX 模型）通过一键脚本拉取至项目本地目录，内置离线防联网守卫（`_ensure_hyperlpr_offline_guard`），在内网或完全断网环境下均可毫秒级响应运行，不依赖任何第三方云端 API 或外部 CDN。
2. **摄像头实时抓拍 + 本地传图双模式车牌识别**  
   支持浏览器原生 WebRTC（`navigator.mediaDevices.getUserMedia`）视频流实时抓拍与本地 JPG/PNG 图片上传双通道输入；基于 `HyperLPR3` ONNX Runtime 纯 CPU 推理，支持 **7 位普通蓝/黄牌**、**8 位小型/大型新能源绿牌** 以及 **挂/学/警/港澳/使领** 等特种车牌识别与国标正则校验。
3. **零硬编码的纯函数跨日阶梯计费引擎**  
   计费算法独立封装于 `utils/billing.py` 纯函数中，所有费率参数实时读取自数据库 `BillingRule` 表（管理员可在后台随时调整并立即生效）。完整支持 **有效月卡免单**、**精确到秒的免费时长窗口**、**首小时固定费**、**按计费单位（15 分钟）向上取整递增**、**单日封顶保护** 以及 **跨自然日 `00:00` 自动切分独立计费并输出分日账单明细**。
4. **严密的道闸边缘场景与异常闭环机制**  
   全面覆盖真实车场边缘工况：**60 秒同车牌幂等去重**（防抖不重复建单）、**重复入场拦截报警**、**车场满位拒绝入场**、**低置信度识别自动转人工弹窗核验**、**新能源车优先分配 EV 充电车位**、**出口无入场记录现场补录结算并自动闭环异常**、**超时未出场（默认 >24h）自动扫描预警**。
5. **交互式运营看板与图表下钻联动**  
   基于真实 SQL 聚合构建实时 KPI 卡片、**近 7 日营收趋势折线图**（支持点击任意日期节点下钻弹窗查看当日收费流水明细）、**在档车型分布饼图**、**近 30 天 24 小时进场时段分布柱状图**，以及待处理异常与临期月卡预警面板。
6. **双角色 RBAC 权限控制与全量操作审计**  
   区分 **管理员（`admin`）** 与 **值班收费员（`operator`）** 两级权限边界，配合全局登录白名单中间件、防重放动态图形验证码，以及覆盖登录、出入场、补录、人工改价、批量作废、Excel 导入导出、系统配置等 **17 类动作的操作审计日志**（记录操作人、对象单号、变更前后明细与来源 IP）。

---

## 系统架构设计

系统采用清晰的分层解耦架构，将 **浏览器交互层 → 安全与权限拦截层 → 业务视图层 → 纯函数核心引擎与公共服务层 → 本地化存储层** 逐层隔离，保证核心计费与车牌识别逻辑可独立复用与单元测试。

<div align="center">
  <img src="docs/images/system-architecture.svg" alt="系统分层架构与请求流转图" width="100%" />
</div>

### 技术栈选型

| 层次 | 技术组件 | 版本要求 | 在项目中的核心职责 |
| --- | --- | --- | --- |
| **Web 框架** | Python + Django | Python `3.10+`（推荐 `3.12`）、Django `4.2 ~ 5.2` | URL 路由分发、ORM 数据建模、ModelForm 校验、Session 会话与模板渲染 |
| **关系型数据库** | MySQL + PyMySQL | MySQL `8.0+`、PyMySQL `1.1+` | 承载 8 张核心业务表（`utf8mb4` 字符集，`STRICT_TRANS_TABLES` 严格模式）；单元测试支持切换 SQLite |
| **车牌识别引擎** | HyperLPR3 + ONNX Runtime + OpenCV | `hyperlpr3>=0.1.3`、`onnxruntime>=1.16`、`opencv-python>=4.8` | 线程安全懒加载单例，纯 CPU 运行车牌检测、底色分类与字符序列识别 |
| **图像处理与报表** | Pillow + OpenPyXL | `Pillow>=10.0`、`openpyxl>=3.1.2` | 动态绘制抗干扰图形验证码；月卡批量导入模板生成、解析与停车台账 Excel 导出 |
| **前端 UI 与可视化** | Bootstrap 5 + ECharts 5 + 原生 JS | Bootstrap `5.3.3`、Bootstrap Icons `1.11.3`、ECharts `5.5.1` | 响应式后台界面、WebRTC 摄像头抓拍、Fetch Ajax 统一通信、`?partial=1` 局部表格无刷新更新 |

---

## 功能模块与角色权限

系统内置基于 `UserProfile` 的双角色访问控制体系：收费员聚焦于一线道闸出入场核验、补录结算与日常看板监控；管理员拥有全量主数据管理、特权改价、批量作废、Excel 导入导出、车场费率配置及操作日志审计权限。

<div align="center">
  <img src="docs/images/rbac-modules.svg" alt="RBAC 双角色权限边界与九大功能模块矩阵" width="100%" />
</div>

### 九大业务模块详解

1. **安全登录与图形验证码（`/login/`、`/captcha/`）**
   - Pillow 实时生成含干扰线与噪点的 4 位图形验证码（自动剔除 `0/O/o`、`1/I/l` 等易混淆字符）。
   - **单次防重放**：每次登录校验后立即从 Session 销毁当前验证码，防止暴力重放攻击；内置 `next` 参数站内相对路径校验，防范开放重定向漏洞。
2. **数据统计看板（`/`、`/dashboard/`）**
   - 顶部展示今日入场、今日出场、当前在场/总车位（含实时饱和度百分比）、今日实收金额、待处理异常数、即将到期月卡数 6 项核心指标。
   - 三大 ECharts 可视化图表：**近 7 日收入与车流双维趋势图**（点击折线数据点即可异步拉取并弹出当日完整结算流水）、**建档车辆车型占比饼图**、**24 小时进场波峰分布柱状图**。
3. **车辆入场抓拍识别（`/gate/entry/`）**
   - 支持 **开启浏览器摄像头实时抓拍** 或 **拖拽/选择本地车辆图片** 上传识别，自动返回识别车牌号、车牌底色类型、置信度百分比、推理耗时（ms）及原图归档预览。
   - 支持手工指定空闲车位或交由系统智能分配（新能源车自动优先匹配空闲充电车位），右侧实时局部刷新最近 10 条入场流水。
4. **车辆出场计费与结算（`/gate/exit/`）**
   - 出口抓拍识别或手动输入车牌后，自动检索在场记录并展示 **入口抓拍图 vs 出口抓拍图同屏对比**、精确停车时长及按自然日拆分的费用算式明细。
   - 若未匹配到在场单，自动登记“无入场记录”异常并在当前页无缝切换至 **人工补录入场时间实时试算** 模式；管理员在结算时额外拥有 **实收人工改价** 权限。
5. **停车记录与财务台账（`/records/`）**
   - 支持按车牌关键字、记录状态（在场/已收费/免费/月卡/异常/已作废）、起止日期区间组合筛选，分页自动保留筛选条件。
   - 支持查看单笔详情弹窗（含双端抓拍图、识别置信度与完整计费链路）、在场单人工补录结算、已结算单管理员改价（强制填写改价原因并追加至计费明细）、勾选批量作废（同步释放占用的车位）及 **按当前筛选条件一键导出格式化 Excel 台账**。
6. **车辆档案管理（`/vehicles/`）**
   - 管理校园/园区固定车辆与黑名单档案（车牌号国标正则校验、车主姓名、手机号、6 类车型、车辆照片上传、正常/黑名单/停用状态），实时联动展示该车当前是否持有有效月卡。
7. **月卡全生命周期管理（`/monthly-cards/`）**
   - 支持新办月卡、编辑、删除、**临期预警筛选**（默认提前 7 天高亮提醒）、**单卡一键续费**（自动在原到期日与今日的较大值基础上顺延天数并累加金额）、**多选批量延期**。
   - 支持 **下载标准 Excel 导入模板** 与 **Excel (`.xlsx`) 批量导入**：若车辆尚未建档则自动根据车牌位数（8 位自动识别为新能源车）补建车辆档案；若该车已存在有效期内月卡则智能跳过并输出导入成功/跳过/错误行号统计报告。
8. **可视化分区车位图（`/spaces/`）**
   - 按区域（如 `A区`、`B区`、`新能源区`）网格化直观呈现每个车位的类型（标准车位 / 新能源充电车位 / 无障碍车位）、实时状态（空闲绿 / 占用红 / 维护灰）及当前停放车牌号。
   - 支持单个新增/编辑车位、**按区域前缀一键批量生成编号车位**（如 `A-001 ~ A-020`，超出车场总容量时自动同步扩容 `total_spaces`），以及快捷切换车位维护/空闲状态。
9. **异常监控台账、系统设置与操作审计（`/anomalies/`、`/settings/`、`/logs/`）**
   - **异常台账**：集中纳管 `无入场记录`、`重复入场`、`超时未出场`、`识别低置信`、`车位已满` 5 类异常，支持一键手动触发超时在场扫描，填写处理说明后闭环标记为“已处理”或“已忽略”。
   - **系统设置**：可视化动态配置车场名称、总车位数、识别低置信度阈值、防重幂等秒数、超时报警小时数，以及免费分钟数、计费单位、首小时价、续时单价、单日封顶金额。
   - **操作日志**：按动作类型与关键字检索全站 17 类关键操作流水，满足财务与安全合规追溯。

---

## 核心引擎与业务流程详解

### 5.1 双模式车牌识别与离线 ONNX 推理流水线

`utils/plate.py` 封装了完整的图像解码、线程安全懒加载 ONNX 推理与国标车牌后处理逻辑：

<div align="center">
  <img src="docs/images/lpr-pipeline.svg" alt="双模式图像采集与离线 ONNX 车牌识别推理流水线" width="100%" />
</div>

- **离线防联网机制**：`hyperlpr3` 原生库在首次导入时会检测用户主目录下的 `.hyperlpr3/20230229` 目录，若不存在会尝试访问外部失效链接导致异常。本项目通过 `_ensure_hyperlpr_offline_guard()` 预先建立本地标记目录，并将 `LicensePlateCatcher(folder=...)` 显式指向项目内 `models_weights/hyperlpr3` 目录，确保 **零网络请求启动**。
- **候选排序与置信度分流**：当画面中同时出现多个车牌候选框时，引擎优先按 **`国标车牌正则合法性 (valid_format)` → `识别置信度 (confidence)`** 降序择优；若最优结果置信度低于车场设定阈值（默认 `0.75`）或不符合国标格式，系统不会抛出报错，而是自动记录 `low_confidence` 异常并将候选车牌回填至前端人工核验框。

---

### 5.2 车辆出入场道闸核心判定流程

`parking/views/gate.py` 在数据库事务（`transaction.atomic()`）保护下执行严密的出入场状态判定：

<div align="center">
  <img src="docs/images/gate-workflow.svg" alt="车辆入场与出场道闸核心判定流程图" width="100%" />
</div>

---

### 5.3 纯函数计费引擎与跨自然日切分算法

`utils/billing.py` 中的 `calculate_parking_fee(entry_time, exit_time, rule, is_monthly_card)` 不耦合任何 Django Request 或 ORM 查询，输入任意入出场时间与规则对象即可获得确定性的 `BillingResult`：

<div align="center">
  <img src="docs/images/billing-timeline.svg" alt="停车计费引擎算法与跨自然日切分图解" width="100%" />
</div>

**默认计费规则（校园标准规则，后台可随时热更新）：**
- **月卡优先**：车辆在有效期内持有激活状态月卡 → 全程 **`0.00` 元**（状态记为 `monthly`）。
- **免费窗口**：总停留秒数 `≤ 15 分钟 × 60 = 900 秒` → 免费放行 **`0.00` 元**（状态记为 `free`）；第 `901` 秒（15 分 01 秒）起触发计费。
- **自然日切分**：若总时长超过免费窗口且跨越零点（`00:00:00`），按自然日切分为多个独立日片段分别计算后求和。
- **单日片段阶梯与封顶**：
  - 片段时长按 `15 分钟` 为一计费单位向上取整：`计费分钟 = ceil(片段秒数 / 900) × 15`。
  - `计费分钟 ≤ 60`：固定收取首小时费用 **`5.00` 元**。
  - `计费分钟 > 60`：首小时 **`5.00` 元** + 超出部分每 15 分钟 **`0.50` 元**（即 `2.00 元/小时`）。
  - 单自然日累计超过 **`30.00` 元** 时按 **`30.00` 元** 封顶。

---

### 5.4 数据库模型 ER 与状态机流转

`parking/models.py` 共定义了 **8 张核心业务数据表**（配合 Django 内置 `auth_user` 用户认证表）：

<div align="center">
  <img src="docs/images/data-model-er.svg" alt="核心数据库模型关系 ER 与停车记录状态流转图" width="100%" />
</div>

| 数据表名 (`db_table`) | ORM 模型类 | 核心职责说明 |
| --- | --- | --- |
| `parking_user_profile` | `UserProfile` | 与 `auth_user` 一对一关联，扩展用户角色（`admin` 管理员 / `operator` 收费员）与联系电话 |
| `parking_lot` | `ParkingLot` | 车场全局运行参数：车场名称、总车位数、识别低置信阈值、同车牌幂等防重秒数、超时未出场阈值 |
| `parking_billing_rule` | `BillingRule` | 动态计费规则参数：免费分钟数、计费最小单位、首小时单价、后续每小时单价、单日封顶金额 |
| `parking_space` | `ParkingSpace` | 车位级台账：所属区域（`zone`）、车位编号（`code` 唯一）、车位类型（标准/新能源/无障碍）、占用状态与当前车牌 |
| `parking_vehicle` | `Vehicle` | 车辆主档案：唯一车牌号索引、车主姓名、手机号索引、6 类车型、车辆照片路径、正常/黑名单/停用状态 |
| `parking_monthly_card` | `MonthlyCard` | 月卡档案：关联车辆、生效与到期日期、办卡累计金额、状态（有效/已过期/已作废）及到期剩余天数计算 |
| `parking_record` | `ParkingRecord` | **核心停车流水台账**：唯一单号（`PK...`）、关联档案与车位、出入场时间、时长、实收金额、分日计费明细文本、双端抓拍图与置信度、6 种生命周期状态、3 类数据来源 |
| `parking_anomaly` | `Anomaly` | 异常监控台账：5 类异常类型、关联停车单、异常现场抓拍图、待处理/已处理/已忽略状态、处理人与处理说明 |
| `parking_operation_log` | `OperationLog` | 安全审计台账：记录 17 类业务动作的操作账号、目标类型、对象标识、详细变更描述、客户端来源 IP 与时间戳 |

---

## 项目目录结构

```text
smart-parking/
├── manage.py                         # Django 命令行管理入口
├── requirements.txt                  # Python 依赖包清单
├── .env.example                      # 环境变量配置模板（复制为 .env 使用）
├── .gitignore                        # Git 忽略规则（已排除 .env、media/ 等敏感与运行文件）
├── scripts/
│   └── download_offline_assets.py    # 一键本地化前端静态库与 HyperLPR3 ONNX 权重脚本
├── docs/
│   └── images/                       # README 配套高清 SVG 矢量架构图与流程图
│       ├── hero-banner.svg           # 项目顶部视觉横幅
│       ├── system-architecture.svg   # 五层系统架构与请求流转图
│       ├── rbac-modules.svg          # 双角色权限与九大模块矩阵图
│       ├── lpr-pipeline.svg          # 双模式采集与离线 ONNX 车牌识别流水线图
│       ├── gate-workflow.svg         # 出入场道闸核心业务判定流程图
│       ├── billing-timeline.svg      # 计费引擎时间阶梯与跨自然日演算图
│       └── data-model-er.svg         # 8 张业务表 ER 关系与状态机流转图
├── models_weights/
│   └── hyperlpr3/20230229/onnx/      # 本地离线车牌识别 ONNX 模型权重目录
│       ├── y5fu_320x_sim.onnx        # 车牌目标检测模型
│       ├── litemodel_cls_96x_r1.onnx # 车牌颜色与单双层分类模型
│       └── rpv3_mdict_160_r3.onnx    # 端到端车牌字符序列识别模型
├── smart_parking/                    # Django 项目全局配置包
│   ├── __init__.py                   # PyMySQL 驱动注册与版本兼容适配
│   ├── settings.py                   # 轻量 .env 加载器、MySQL/SQLite 配置与业务常量
│   ├── urls.py                       # 根路由与开发态 media 文件托管
│   ├── wsgi.py                       # WSGI 部署入口
│   └── asgi.py                       # ASGI 部署入口
├── utils/                            # 与视图解耦的纯工具与核心算法包
│   ├── plate.py                      # HyperLPR3 离线单例推理封装 + 国标车牌正则校验
│   ├── billing.py                    # 纯函数停车计费引擎（支持跨自然日切分与明细生成）
│   ├── captcha.py                    # Pillow 抗干扰动态图形验证码生成器
│   └── response.py                   # 统一 Ajax JSON 响应封装（ajax_ok / ajax_err）
├── parking/                          # 核心业务应用
│   ├── models.py                     # 8 张核心业务表 ORM 模型定义
│   ├── forms.py                      # 车辆、月卡、车位、车场与计费规则 ModelForm 校验
│   ├── services.py                   # 智能分车位、释放车位、超时异常扫描、操作审计日志服务
│   ├── middleware.py                 # 全局未登录白名单拦截中间件
│   ├── decorators.py                 # @admin_required 权限装饰器与 @ajax_view 异常兜底装饰器
│   ├── context_processors.py         # 全局模板上下文（当前角色权限、车场信息、待办异常角标）
│   ├── urls.py                       # 全站页面与 /api/ 接口路由表
│   ├── tests.py                      # 计费纯函数、车牌正则与出入场全链路集成测试套件
│   ├── management/commands/
│   │   └── init_demo_data.py         # 幂等初始化默认账号、40个分区车位与近7日运营演示数据
│   └── views/                        # 按领域拆分的模块化视图层
│       ├── auth.py                   # 登录、注销、防重放图形验证码接口
│       ├── dashboard.py              # 运营统计看板与折线图单日下钻流水接口
│       ├── gate.py                   # 入口识别放行、幂等/满位拦截、出口配对试算、补录与改价结算
│       ├── vehicle.py                # 车辆档案 CRUD 与搜索局部刷新
│       ├── monthly_card.py           # 月卡 CRUD、一键续费、批量延期、Excel 批量导入与模板下载
│       ├── records.py                # 停车台账多维筛选、Excel 导出、补录、改价与批量作废
│       ├── anomalies.py              # 5 类异常台账筛选、手动超时扫描与处理闭环
│       ├── spaces.py                 # 可视化分区车位图、批量建车位与状态快捷切换
│       └── system.py                 # 车场参数与计费规则热更新、操作审计日志查询
├── templates/                        # Django HTML 模板目录
│   ├── base.html                     # 全局侧边栏布局与公共交互弹窗骨架
│   └── parking/                      # 各模块页面模板及 partials/ 局部刷新表格片段
└── static/                           # 全本地化前端静态资源
    ├── css/app.css                   # 自定义界面样式与车位卡片视觉主题
    ├── js/app.js                     # Fetch Ajax 封装、表单字段级错误渲染、Toast 提示工具
    └── vendor/                       # 离线本地化的 Bootstrap 5、Bootstrap Icons 与 ECharts 5
```

---

## 快速开始（本地部署指南）

### 环境准备

- **Python**：`3.10` 及以上版本（推荐 `Python 3.12`）
- **MySQL**：`MySQL 8.0` 及以上版本
- **现代浏览器**：Chrome / Edge / Firefox（如需使用摄像头实时抓拍，请务必通过 `http://127.0.0.1:8000` 或 `http://localhost:8000` 安全上下文访问）

### 1. 克隆项目并创建虚拟环境

```powershell
git clone https://github.com/A1Chao/Parking-Management-System-PMS-.git
```

```powershell
cd Parking-Management-System-PMS-
```

```powershell
python -m venv .venv
```

Windows PowerShell 激活虚拟环境：

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS / Linux 激活虚拟环境：

```bash
source .venv/bin/activate
```

### 2. 安装 Python 依赖

```powershell
pip install -r requirements.txt
```

### 3. 一键就绪离线前端资源与车牌识别 ONNX 模型权重

若仓库克隆后 `static/vendor/` 或 `models_weights/` 尚未包含离线文件，运行内置多镜像下载脚本（已存在的文件会自动跳过）：

```powershell
python scripts/download_offline_assets.py
```

### 4. 创建 MySQL 8.0 数据库并配置 `.env`

登录 MySQL 执行建库语句（推荐使用 `utf8mb4` 编码）：

```sql
CREATE DATABASE IF NOT EXISTS smart_parking
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

将根目录下的 `.env.example` 复制为 `.env`，并按本机 MySQL 账号密码修改：

```powershell
Copy-Item .env.example .env
```

### 5. 执行数据库迁移并生成演示数据

```powershell
python manage.py migrate
```

执行幂等演示数据初始化命令（可安全重复执行，会自动创建默认账号、车场与计费规则、A区/B区/新能源区共 40 个车位、10 辆建档车、4 张不同状态月卡、近 7 日历史停车收费流水、4 辆在场车及待处理异常样本）：

```powershell
python manage.py init_demo_data
```

### 6. 启动服务并访问系统

```powershell
python manage.py runserver 127.0.0.1:8000
```

打开浏览器访问：**`http://127.0.0.1:8000/`**

### 默认演示账号

| 角色类型 | 用户名 | 默认密码 | 适用场景与权限说明 |
| --- | --- | --- | --- |
| **系统管理员** | `admin` | `admin123` | 拥有全站所有模块权限：含车场/计费配置热更新、车辆与月卡管理、Excel 导入导出、可视化车位图、出场与台账人工改价、批量作废、异常处理及操作审计日志 |
| **值班收费员** | `operator` | `operator123` | 一线岗亭作业权限：查看数据统计看板及图表下钻、入口抓拍识别放行、人工确认低置信车牌、出口识别配对结算、无入场记录补录结算、查询停车记录 |

---

## 环境变量与业务参数配置

项目内置轻量级 `.env` 解析器（位于 `smart_parking/settings.py`），无需额外安装 `python-dotenv`。所有支持的配置项如下：

| 环境变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | 内置开发密钥 | Django 加密签名密钥，生产环境请务必替换为高强度随机字符串 |
| `DJANGO_DEBUG` | `1` | 调试模式开关（`1` / `true` 开启，生产环境请设为 `0`） |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | 允许访问的域名或主机 IP 列表，多个值用英文逗号分隔 |
| `MYSQL_HOST` | `127.0.0.1` | MySQL 数据库主机地址 |
| `MYSQL_PORT` | `3306` | MySQL 数据库端口 |
| `MYSQL_DATABASE` | `smart_parking` | 数据库名称 |
| `MYSQL_USER` | `root` | 数据库用户名 |
| `MYSQL_PASSWORD` | `123456` | 数据库连接密码 |
| `USE_SQLITE` | `0` | 设为 `1` 时切换至本地 `db.sqlite3`（主要用于无 MySQL 环境下的快速单元测试） |
| `PLATE_CONFIDENCE_THRESHOLD` | `0.75` | 车牌识别最低自动放行置信度阈值（初始化车场时的默认值，后续可在“系统设置”动态修改） |
| `ENTRY_IDEMPOTENCY_SECONDS` | `60` | 同一车牌重复触发入场识别的幂等防抖窗口秒数（后台可动态修改） |
| `PARKING_OVERTIME_HOURS` | `24` | 在场车辆触发“超时未出场”异常报警的小时阈值（后台可动态修改） |
| `MONTHLY_CARD_WARN_DAYS` | `7` | 月卡临期预警提前天数（到期剩余天数 `≤ 7` 天时在看板与月卡页高亮预警） |
| `HYPERLPR_MODEL_DIR` | `models_weights/hyperlpr3` | 本地离线 ONNX 模型权重根目录路径 |

---

## 路由与 API 接口速查

### 页面与核心 API 清单

| 所属模块 | 请求方式 | 路径 | 权限要求 | 功能描述 |
| --- | --- | --- | --- | --- |
| **认证会话** | `GET / POST` | `/login/` | 公开白名单 | 账号密码 + 图形验证码登录（兼容表单与 Ajax 提交） |
| **认证会话** | `GET / POST` | `/logout/` | 已登录 | 注销会话并写入登出审计日志 |
| **认证会话** | `GET` | `/captcha/` | 公开白名单 | 动态生成 PNG 图形验证码并刷新 Session 答案 |
| **数据看板** | `GET` | `/` 或 `/dashboard/` | 收费员 / 管理员 | 运营统计看板主页 |
| **数据看板** | `GET` | `/api/dashboard/stats/` | 收费员 / 管理员 | 获取实时 KPI 与三大 ECharts 图表聚合 JSON |
| **数据看板** | `GET` | `/api/dashboard/day-detail/?date=YYYY-MM-DD` | 收费员 / 管理员 | 折线图点击联动：查询指定日期的结算收费明细流水 |
| **入口道闸** | `GET` | `/gate/entry/` | 收费员 / 管理员 | 车辆入场抓拍识别工作台（支持 `?partial=1` 刷新右侧列表） |
| **入口道闸** | `POST` | `/api/gate/entry/recognize/` | 收费员 / 管理员 | 上传抓拍 Base64 或图片文件，执行车牌识别与自动入场判定 |
| **入口道闸** | `POST` | `/api/gate/entry/confirm/` | 收费员 / 管理员 | 低置信度人工确认车牌或纯手工录入车牌入场 |
| **出口道闸** | `GET` | `/gate/exit/` | 收费员 / 管理员 | 车辆出场识别计费工作台（支持 `?partial=1` 刷新最近出场） |
| **出口道闸** | `POST` | `/api/gate/exit/recognize/` | 收费员 / 管理员 | 出口抓拍识别、配对在场单并实时试算费用 |
| **出口道闸** | `POST` | `/api/gate/exit/preview/` | 收费员 / 管理员 | 人工输入车牌查询配对，或无入场记录时按补录时间试算费用 |
| **出口道闸** | `POST` | `/api/gate/exit/settle/` | 收费员 / 管理员 | 确认收款结算放行（`normal` 正常结算 / `backfill` 补录结算；管理员可传 `adjusted_amount` 改价） |
| **停车台账** | `GET` | `/records/` | 收费员 / 管理员 | 停车记录多条件筛选与分页列表 |
| **停车台账** | `GET` | `/records/export/` | **仅管理员** | 按当前 URL 筛选条件导出 `.xlsx` 停车记录财务报表 |
| **停车台账** | `GET` | `/api/records/<pk>/` | 收费员 / 管理员 | 查询单笔停车记录完整详情、双端抓拍图与计费算式 |
| **停车台账** | `POST` | `/api/records/<pk>/backfill/` | 收费员 / 管理员 | 对在场或异常记录人工补录出入场时间并重算结算 |
| **停车台账** | `POST` | `/api/records/<pk>/adjust-price/` | **仅管理员** | 对已结算记录人工修改实收金额并追加审计备注 |
| **停车台账** | `POST` | `/api/records/batch-void/` | **仅管理员** | 批量作废勾选的停车记录并同步释放关联占用车位 |
| **车辆档案** | `GET` | `/vehicles/` | **仅管理员** | 车辆档案搜索、车型过滤与分页管理页 |
| **车辆档案** | `POST` | `/api/vehicles/save/` | **仅管理员** | 新增或编辑车辆档案（含车辆照片上传与车牌正则校验） |
| **车辆档案** | `GET / POST` | `/api/vehicles/<pk>/` · `/delete/` | **仅管理员** | 获取单车详情 / 删除车辆档案 |
| **月卡管理** | `GET` | `/monthly-cards/` | **仅管理员** | 月卡列表（支持全部 / 有效 / 即将到期 / 已过期筛选） |
| **月卡管理** | `POST` | `/api/monthly-cards/save/` | **仅管理员** | 新增或编辑月卡（校验到期日不早于生效日） |
| **月卡管理** | `POST` | `/api/monthly-cards/<pk>/renew/` | **仅管理员** | 单张月卡一键顺延续费 |
| **月卡管理** | `POST` | `/api/monthly-cards/batch-extend/` | **仅管理员** | 勾选多张月卡一键批量延期指定天数 |
| **月卡管理** | `GET / POST` | `/monthly-cards/template/` · `/api/monthly-cards/import/` | **仅管理员** | 下载月卡 Excel 导入模板 / 批量导入 `.xlsx` 月卡数据 |
| **可视化车位** | `GET` | `/spaces/` | **仅管理员** | 分区可视化车位状态网格图 |
| **可视化车位** | `POST` | `/api/spaces/save/` · `/api/spaces/batch-create/` | **仅管理员** | 新增/编辑单车位 / 按区域前缀批量生成车位 |
| **可视化车位** | `POST` | `/api/spaces/<pk>/status/` · `/delete/` | **仅管理员** | 快捷切换车位状态（空闲/维护中） / 删除空闲车位 |
| **异常与系统** | `GET / POST` | `/anomalies/` · `/api/anomalies/<pk>/handle/` | **仅管理员** | 异常监控台账列表 / 填写说明标记异常已处理或已忽略 |
| **异常与系统** | `POST` | `/api/anomalies/scan-overtime/` | **仅管理员** | 手动触发超时未出场在场车辆扫描 |
| **异常与系统** | `GET / POST` | `/settings/` · `/api/settings/lot/` · `/api/settings/billing/` | **仅管理员** | 车场运行参数与动态计费规则配置保存 |
| **异常与系统** | `GET` | `/logs/` | **仅管理员** | 17 类系统操作审计日志分页检索页 |

### 统一 Ajax 响应规范

全站所有 `/api/*` 接口由 `@ajax_view` 装饰器与 `utils/response.py` 统一封装，始终返回 **HTTP 200** 与标准 JSON 结构，前端无需处理不可控的 HTML 500 报错页：

```json
// 1. 业务成功响应
{
  "status": true,
  "data": { "id": 12, "amount": "7.00" },
  "error": null,
  "message": "车辆 京A88888 出场放行成功，实收 7.00 元"
}

// 2. 表单校验或业务拦截响应（支持字段级精准标红提示）
{
  "status": false,
  "data": null,
  "error": "表单校验未通过，请修正标红字段",
  "errors": {
    "plate_number": ["请输入有效的中国车牌号（如 京A88888 或 粤BD12345）"]
  }
}
```

---

## 自动化测试

项目在 `parking/tests.py` 中内置了覆盖核心算法与业务闭环的自动化测试套件，包含：
- **纯函数计费单元测试（`BillingPureFunctionTests`）**：验证 15 分钟内免费、16~60 分钟首小时计费、61 分钟按 15 分钟向上取整续费、15 小时触发单日 30 元封顶、跨零点双自然日分段计费、有效月卡免单。
- **国标车牌校验单元测试（`PlateValidationTests`）**：验证普通蓝牌、小型/大型新能源绿牌、教练学牌、空格圆点清洗，以及禁用字母 `I` 和位数异常拦截。
- **全流程业务集成测试（`ParkingWorkflowIntegrationTests`）**：验证未登录白名单拦截与图形验证码登录、车辆与月卡字段级错误校验、Excel 批量导入自动跳过已有有效月卡、60 秒入场幂等去重、超时重复入场异常、满位拒绝入场异常、出口无入场记录补录结算闭环异常、看板单日流水下钻接口。

**方式一：使用已配置的 MySQL 数据库运行测试**

```powershell
python manage.py test parking
```

**方式二：无需启动 MySQL，使用内存级 SQLite 快速运行测试（适合 CI / GitHub Actions）**

```powershell
$env:USE_SQLITE="1"; python manage.py test parking
```

---

## 常见问题与排障 (FAQ)

<details>
<summary><b>1. 点击“开启摄像头”提示浏览器不支持或无法调起摄像头？</b></summary>

现代浏览器（Chrome / Edge / Firefox）规定 `navigator.mediaDevices.getUserMedia` 仅在 **安全上下文（Secure Context）** 下可用。
- 本地访问请务必使用 `http://127.0.0.1:8000/` 或 `http://localhost:8000/`（不要使用局域网 IP 如 `http://192.168.x.x:8000/` 的纯 HTTP 访问）。
- 若需跨设备局域网使用摄像头抓拍，请通过 Nginx / Caddy 配置 HTTPS 反向代理，或直接使用页面自带的 **“上传本地车辆照片”** 模式。
</details>

<details>
<summary><b>2. 车牌识别提示“本地离线车牌识别权重未就绪”？</b></summary>

请确认项目下的 `models_weights/hyperlpr3/20230229/onnx/` 目录中包含 `y5fu_320x_sim.onnx`、`litemodel_cls_96x_r1.onnx`、`rpv3_mdict_160_r3.onnx` 三个模型文件。若缺失，只需在联网机器上执行一次 `python scripts/download_offline_assets.py` 即可拉取完整离线权重，之后整目录拷贝至任何离线机器均可直接运行。
</details>

<details>
<summary><b>3. Django 5.2 使用 PyMySQL 为什么不需要额外安装 mysqlclient (C 编译器)？</b></summary>

项目已在 `smart_parking/__init__.py` 中内置了 `pymysql.install_as_MySQLdb()` 与版本兼容声明，纯 Python 即可直连 MySQL 8.0，在 Windows / Linux / macOS 上均免去编译 C 扩展的繁琐步骤。若 MySQL 8.0 使用了 `caching_sha2_password` 认证插件，`requirements.txt` 中已包含所需的 `cryptography` 依赖。
</details>

<details>
<summary><b>4. 为什么 `settings.py` 中设置了 `USE_TZ = False` 并采用 `Asia/Shanghai`？</b></summary>

校园/园区停车场属于典型的单时区本地业务场景，跨自然日计费切分边界（`00:00:00`）与看板按自然日统计（`TruncDate` / `ExtractHour`）严格对齐本地墙上时钟。采用本地时间存储于 MySQL `DATETIME` 字段可直接避免跨时区转换导致的午夜切分偏移问题，无需额外在 MySQL 中导入系统时区表。
</details>

---

## 上传 GitHub / 生产部署检查清单

- **敏感配置隔离**：`.gitignore` 已默认忽略 `.env`、`media/`（现场抓拍图库）、`*.sqlite3` 与 `.venv/`，上传 GitHub 前请确认未将真实数据库密码写入 `.env.example` 或源码中。
- **生产环境加固**：正式上线部署时，请在服务器 `.env` 中将 `DJANGO_DEBUG=0`，更换高强度 `DJANGO_SECRET_KEY`，配置实际的 `DJANGO_ALLOWED_HOSTS`，执行 `python manage.py collectstatic` 并使用 Gunicorn / uWSGI + Nginx 托管静态资源与 HTTPS。
