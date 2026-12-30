# 嘉立创 EDA 模块化原理图与 PCB Skill

给出芯片型号、功能需求或参考图片后，先查询本地库并核对器件资料。缺少完整应用图时，从引脚表、工作模式和应用资料推导接法，说明工程选值和待确认项。方案确认后在嘉立创 EDA 绘制。生成的模块须经本人验收，才加入本地 SQLite 模块库供下次复用。

项目用于 **#嘉立创EDA AI生态热身赛**。这是社区 Skill，不代表嘉立创官方设计或实物验证。

## 包含内容

- [元件助手](eda_agent/README.md) 支持 [Windows 桌面版](启动桌面版.cmd) 和 [本机网页版](启动元件助手.cmd)。首次使用桌面版先运行 [安装桌面环境.cmd](安装桌面环境.cmd)。按型号或立创编号查资料，自动截取参考原理图，支持手动框选和导出 HTML、PNG、CSV。创建嘉立创个人库器件前需本人核对具体版本。

- [PCB 布局布线与审板](skills/jlc-pcb-layout/SKILL.md) 支持从本仓库的原理图网表提取位号和网络，给指定器件分区试排，为普通信号搜索路径，检查铜线连接并输出版本核对卡。详见[七个上游项目的取舍](skills/jlc-pcb-layout/references/sources.md)。内置自动路径针对简单双层矩形板；实机写板需本人核对，复杂板按专项流程复核。

- [新芯片统一绘制流程](skills/jlc-image-schematic/references/chip-flow.md) 将查库、参考图检索、常用料筛选、布局和布线预检集中在准备阶段。本人核对方案后才执行，支持断点回读和续画。可从[示例配置](skills/jlc-image-schematic/assets/chip-recipe.json)开始。

- [快速找原厂参考图](skills/jlc-image-schematic/references/reference-search.md) 支持按型号复用本地资料、并行查手册和评估板、中文与英文图题排序、离线 OCR 和自动裁图。独立参考库保存在本机 `local-library/references.sqlite3`，不随 Git 分发。

- [`jlc-image-schematic`](skills/jlc-image-schematic/SKILL.md)：图片与型号输入、手册交叉核对、选料、绘图、网表与 DRC 验收。
- [`jlc-module-library`](skills/jlc-module-library/SKILL.md)：已确认模块的本地版本库、位号重排和复用。
- [绘图辅助工具](skills/jlc-image-schematic/scripts/README.md) 支持按位号生成局部预览、分版本缓存本机 API 文档和统计 Codex 单次任务用量。
- [设计依据与离线复核](skills/jlc-image-schematic/references/design-evidence.md) 提供 [MAX3485ESA 计划示例](skills/jlc-image-schematic/assets/design-plan.json)，可在绘制前记录逐脚预期，导出后比对网表、选料表和装配 BOM。
- [批量绘制](skills/jlc-image-schematic/references/batch.md) 可读取新设计和库计划，自动放置、连线、设置标签、复核并导出。仅向已确认的空白独立图页写入。
- [快速复用与断点续画](skills/jlc-image-schematic/references/batch.md#快速复用) 支持一次查多个型号、自动避开已用位号、分阶段计时。新设计支持[合并填写同料号同接法的器件](skills/jlc-image-schematic/references/batch.md#简写计划)。
- [自动布局](skills/jlc-image-schematic/references/batch.md#自动布局) 从逐脚连接和库符号计算位置、旋转、网络标签和正交路径，可离线生成 MAX3485ESA 的 SVG 预览。
- [`TP4056 与 TPS54560 场景`](examples/acceptance-cases.md)：可直接用于验收 Skill 的输入示例。
- [`tests/test_library.py`](tests/test_library.py)：验证入库摘要、导线组连通约束和重用时位号平移。

依赖嘉立创 EDA 专业版桌面客户端（支持 CLI 的版本）、[嘉立创 EDA CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 和 Python 3。实际 API 参数以本机 `lceda-pro --help`、`lceda-pro doc api` 为准。

## 使用

### 换一个大模型接手

打开 [其他大模型使用说明](其他大模型使用说明.md)。其中提供可直接使用的提示词、按功能查元件、联网收集资料、分板块导出，以及拓印、绘图和 PCB 的核对步骤。

### 离线试排 PCB

在仓库根目录运行下面的命令。合成样板包含固定件、错位电阻、禁布区、上下层焊盘和指定路径。输出 `before.svg`、`preview.svg`、`plan.json` 和 `方案核对.md`。重复试验请换新目录。

```powershell
python -X utf8 -B skills/jlc-pcb-layout/scripts/pcb.py plan skills/jlc-pcb-layout/assets/demo.json --out tmp/pcb-demo
```

使用自己的网表、采集板图和保存后复查见 [PCB 工作流](skills/jlc-pcb-layout/references/workflow.md)。离线工具只需 Python 3.10+，编辑器模拟测试另用 Node.js。

### 换一个大模型继续拓印

打开[跨模型拓印指南](TRACING.md)，把提示词和参考截图交给能运行本机命令的助手。同一页可放多个模块。先用 `frames` 查看图框编号、标题和位号，再用 `capture --frame N` 采集指定框。核对后每框单独入拓印库。按框导出的新记录仅含所选框的源码片段，旧记录可能保留整页源码。

[独立拓印库](local-library/traces.sqlite3)包含 [ESP32C3 模组示例](examples/esp32c3-trace.png)，可以按型号、名称或立创编号查询。拓印用于保留和学习画法，正式库仍需本人验收。

### 在另一台电脑继续使用

安装 Git 和 Python 3.10 或更高版本，在 PowerShell 中执行以下命令。查询、提取模块和运行测试只用 Python 标准库。

```powershell
git clone https://github.com/bennak213/jlc-eda-tools.git
Set-Location jlc-eda-tools
$tool = 'skills/jlc-module-library/scripts/library.py'
python -X utf8 -B $tool lookup STM32F103C8T6 ESP32-S3R8
python -X utf8 -B -m unittest discover -s tests -v
```

本次快照包含 26 个已验收模块和三条绘图偏好。查看[应用场景和图纸（含本次新增的 5 款 MCU 最小系统）](local-library/SCENARIOS.md)。用 Codex 打开仓库根目录即可读取工作区规则。实际绘图还需在新电脑安装嘉立创 EDA 专业版和 `easyeda-cli` 技能，登录后打开目标工程。原云端工程仍需通过 EDA 账户打开。

### 按用途选择模块

同一芯片可有多个电路。先查用途和使用条件，确认本次供电、接口、负载和功能相符后再选择具体变体。例如 LM358DR2G 当前收录的是 5 V 双路同相放大器，增益为 2。需要有源滤波器时应另行设计。旧版记录可通过 notes 查看适用条件。

```powershell
python -X utf8 -B $tool scenes LM358DR2G
python -X utf8 -B $tool scenes --function 电流
```

- `local-library/modules.sqlite3` 保存正式模块和偏好，`local-library/review/` 按芯片型号保存审核历史。
- `output/` 保存导出图、物料表、网表、检查结果及手册。`tmp/` 中随仓库提供的是历史调试资料，部分脚本含原工程图页标识和本机路径，请勿在新工程直接运行。
- 换机前先在原电脑提交并推送需要同步的改动，在另一台电脑执行 `git pull --ff-only`。SQLite 文件无法由 Git 自动合并，请避免在两台电脑同时修改数据库。仓库公开，提交前请核对新增文件和绘图偏好。

### 绘制和复用

需要复用已验收模块时，可以直接说明型号、功能及本次差异。AI 先核对场景和可选功能，匹配时按验收版提取布局。下面的命令在本地检查一版 STM32 最小系统，不连接编辑器。

```powershell
python -X utf8 -B skills/jlc-image-schematic/scripts/reuse.py check STM32F103C8T6 --function SWD --version 1 --at 400 480 --out tmp/first-f103
```

将本仓库的 `skills/jlc-image-schematic` 与 `skills/jlc-module-library` 两个目录放进 Codex 的技能目录，或直接在本仓库工作区使用。安装 CLI Skill 后，在对话中调用 `$jlc-image-schematic`，提供图片、完整芯片型号、目标工程和图页；也可以只描述功能，由 Skill 查找参考设计。用户给定物料优先，其余物料由 Skill 按额定余量、封装、价格和库存选择。

例如：

> 使用 `$jlc-image-schematic`，按我附的 TPS54560DDAR-JSM 参考图，在「ai测试」新建一页画 24V 输入、5V/5A 输出方案；NC 保留占位但不装配。

本地模块库命令（在仓库根目录执行）：

```powershell
python -X utf8 -B skills/jlc-module-library/scripts/library.py list
python -X utf8 -B skills/jlc-module-library/scripts/library.py list TP4056
python -X utf8 -B skills/jlc-module-library/scripts/library.py pull TP4056 '400mA-双灯-紧凑版' tmp/reuse --at 690 445 --used U1 R1 C1
```

候选和审核记录按芯片型号存放在 `local-library/review/<型号>/`，同一型号的不同版本共用一个目录。给 `stage` 传入候选文件名时，工具会自动建立型号目录，一起保存候选 JSON、原理图 PNG 和物料表 CSV，并输出候选路径。看过具体预览、BOM、网表与 DRC 并明确确认后，才用该路径执行 `approve`。审核和入库操作不会自动推送到 GitHub。

## 验收标准

1. 展示与完整型号匹配的手册页码、可得的图或表、连接依据和差异。记录未采用项，分清测试负载、外部电源和板上物料。
2. 位号在工程所有图页唯一；BOM 含立创编号、厂家、型号、封装和关键规格。阻容默认先试 0603，功率/电压/有效容值不满足时扩大封装。
3. NC/DNP 元件在原理图和 PCB 中留位，装配 BOM 排除；截图与 BOM 同一版本。
4. 逐脚网表与审核的参考电路一致，本图页严格 DRC 无错误；预览紧凑且器件、位号和文字不重叠。
5. 用户验收后的具体版本才允许入本地库。原理图通过检查仍需 PCB 布局、热设计和实物测试。

## 本地测试

以下命令不连接 EDA。第一条检查 MAX3485ESA 示例，第二条运行测试。安装 Node.js 后可一并执行模拟 EDA 的批量写入和预览测试。

```powershell
python -X utf8 -B skills/jlc-image-schematic/scripts/batch.py check skills/jlc-image-schematic/assets/design-plan.json --layout skills/jlc-image-schematic/assets/batch-layout.json
python -X utf8 -B -m unittest discover -s tests -v
```
