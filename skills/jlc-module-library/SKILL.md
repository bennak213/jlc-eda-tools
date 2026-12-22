---
name: jlc-module-library
description: 在嘉立创 EDA 画原理图模块时优先查本地 SQLite 已确认库，复用布局和选料，生成后经本人确认再收录。适用于模块查找、重绘、入库和版本管理。
---

## 工作区与检索

命令从本工作区根目录执行。PowerShell 示例

```powershell
$tool = 'skills/jlc-module-library/scripts/library.py'
python -X utf8 -B $tool lookup STM32F103C8T6 ESP32-S3R8 --out tmp/review-01
python -X utf8 -B $tool list
python -X utf8 -B $tool scenes LM358DR2G
python -X utf8 -B $tool scenes --function 电流
python -X utf8 -B $tool preferences
python -X utf8 -B $tool list TP4056
python -X utf8 -B $tool pull TP4056 '400mA-双灯-紧凑版' tmp/reuse-01 --at 690 445 --used U1 R1 C1
```

- 每次先查库。已知型号时优先运行一次 `lookup <型号> [更多型号]`，同时读取已验收场景、notes、警告统计、未命中型号和当前偏好。按归档型号或完整厂商型号精确查找。需要看原版时加 `--out 新目录`，预览路径见各项 preview。仅知道用途时用 `scenes --function <关键词>`。旧记录没有场景字段时读 notes 和设计依据。
- 型号仅用于找候选。即使只查到一个版本，也要先明确本次用途。核对 function（功能）、conditions（供电、范围、接口、负载与选配）、redesign（改型条件）。需求缺失时集中询问。用途不同或触发改型条件时重新查手册、设计和验收，保留原记录。例如 LM358DR2G 双路同相放大版不适用于有源滤波。只有场景和参数都匹配，才按归档型号、变体及版本提取。
- 查库后读取偏好，未命中也要读取。`lookup` 已返回 preferences，使用 `scenes` 或 `list` 时另运行 `preferences`。按[绘制前的功能选择](../jlc-image-schematic/SKILL.md#绘制前的功能选择)集中询问尚未明确的选项。只有用户要求保存偏好时才用 `preferences --set 名称 内容` 更新本机数据库。偏好独立于已验收模块。
- `pull` 仅从本地库读数据。输出目录必须未占用。先读取 plan.json 的 notes、drawingPreferences（如有）和 approved-preview.png，告知用户参数及已知警告。预览图对应原版，位号以本次计划为准。对照本次选择检查原版中已接或已禁用的功能引脚及外围，存在差异时派生候选并复核，不能直接照搬或改写已验收版本。
- 操作 EDA 前按 easyeda-cli 技能确认当前版本、工程和图页。在目标原理图全工程已占用位号基础上生成 `--used` 列表，`--at` 采用目标空白区域内的基准器件锚点。检查文字、导线、器件外框及重复网名，包括 5V、BAT+、GND。相同网名会跨模块连通。按用户意图匹配接口，不能默认共用电池。确认绘制范围后执行，不额外插入示例。
- 命中且参数一致时复用库中原有数据，免去重复读手册和选型。若参数变化，派生候选版本并重新校验。未命中或改型时按[参考电路核对方法](../jlc-image-schematic/references/design-evidence.md)查对应手册。缺少完整应用图时展示关键表格或分图和推导依据。给出位号和选料，阻容优先 0603，先满足额定余量，再兼顾价格、库存和尺寸。用户确认后才绘制。
- 用户提供参考图或手册有对应的应用图时，执行[参考图优先](../jlc-image-schematic/SKILL.md#参考图优先)。嘉立创 EDA 符号及引脚排列一致时，按参考图摆放、连线和标注。图片中的数值、连接和 NC/DNP 仍需与手册逐项核对，记录差异。未经核对不得把图片直接转成可复用模块。

## 独立参考库

正式版和拓印图均不适用、需要查手册或补充设计依据时，按[原厂参考图检索指南](../jlc-image-schematic/references/reference-search.md)使用 `references.py find 型号 --need-reference --out 新目录`。它只读正式库和拓印库，在 `local-library/references.sqlite3` 单独保存 PDF、候选图、定位依据和版本。先看本地结果，缺失时并行补查原厂资料。参考图仅供核对，不能直接用作已验收模块或可放置的拓印。不修改本人确认具体版本后方可入正式库的规则。

## 独立拓印库

本机 `local-library/traces.sqlite3` 存放用户指定的原图和画法。先按上文查询正式库。需要匹配画法或用户指定拓印时，再查拓印库。拓印记录仅作参考，不能当作已验收版本，也不能直接交给 `approve` 或批量重绘工具。优先按[跨模型拓印指南](../../TRACING.md)用 `traces.py capture` 按名称采集，免去手填 UUID。

```powershell
$traces = 'skills/jlc-module-library/scripts/traces.py'
python -X utf8 -B $traces list ESP32C3
python -X utf8 -B $traces export 1 tmp/trace-01
python -X utf8 -B $traces add tmp/capture.json tmp/reference.png --title '图中标题' --anchor U3 --notes '实测布局特点与特殊连接'
```

- 按标题、型号或立创编号检索。导出到新目录后，对照 `reference.png` 和 EDA 的 `preview.png`，读取 `layout.json` 的画法说明、相对坐标、网标及实际网络。原始坐标和器件绑定见 `snapshot.json`，`page-source.txt` 是图页源码，不能直接覆盖目标页。符号与引脚排列一致时沿用原布局，保留特殊标识和标注，按本次需求单独复核电气连接。
- 只在确认整页属于同一模块后用 `scripts/trace-page.js`。通过 `lceda-pro invoke --session <会话> --code-file <脚本> --args <JSON>` 传入工程 UUID `project`、图页 UUID `page`、完整位号数组 `refs` 和预览范围 `region`（minX、minY、maxX、maxY）。将包含 ok 和 value 的完整响应以 UTF-8 保存为 capture.json。预览范围仅控制渲染，源码包含整页。多模块页不得用该脚本归档局部。
- 先核对原图、器件、网络及图框再 add。同一内容重复导入不新增记录。用 list 和 export 回读核对。仅保存在本地，未经用户明确验收不得加入正式库。

## 从计划重绘

先把验收版预览与本次参考图对照。若电路一致但图面不同，提取原版的选料和逐脚连接，在本次工作目录按参考图另排布局，保留原库版本。仅当场景、参数、可选功能及布局均符合要求，且目标为空白独立图页时，优先使用[快速复用](../jlc-image-schematic/references/batch.md#快速复用)。按确认版本运行 `reuse.py check` 和 `draw`，脚本自动读取工程位号、重排、校验、绘制并导出。已有 `pull` 计划且布局符合要求时可直接交给 `batch.py`。保留图面、已选功能和跨页共用网络复核。中断后确认原调用结束，核对检查点再续画。已完成图页只读复核，禁止直接重跑放置。

1. 计划使用 EDA API 坐标，`--at` 已平移全部坐标。按 bom 的立创编号和型号核实库符号和封装，以 components 的 ref、name、x、y、rotation、mirror 创建新实例。不要重用旧工程 ID。在接线前比对实际引脚号、引脚坐标及极性，遇到不匹配就停下核对。
2. 用 Source 的 updateAttribute 按 attributes 恢复位号和型号显示。按 texts 放置说明，按 terminals 的 kind、type、net 放置网络端口和电源符号。源数据写入后等待落盘和画布一致。
3. 对 wires 每个外层数组调用一次 `eda.sch_PrimitiveWire.create(group, wireNets[i] || undefined)`，保留原图独立导线的网名。旧版计划没有 wireNets 时按空列表处理。若导线组只有一条零长度线段，表示器件引脚与网络符号直接重合，此组跳过 create，并核对两者坐标与网络。 同一 T 形接点的分支必须在同一导线组中。若中途失败，先回读状态避免重复放置。
4. 重新读取 JLCEDA 网表，逐一比对器件料号、封装、引脚分组和外部网名。$1N 等内部网名由编辑器分配，按引脚集合比较。检查严格 DRC 和高清预览，保证紧凑、无重叠。保存后报告差异和已知警告。不要把验收原理图当作实物验证。
5. 对图片中的 NC/DNP 器件，保留原理图及 PCB 占位，明确标注不装配；装配 BOM 不含该器件，复核网表仍保留其预定网络。用户明确要求删除占位时才删除。
6. Source 更新位置或属性后再次读取网表与严格 DRC；若出现 `MISSDEVICE`、`MISSFOOTPRINT`，用同一立创器件的 `replace` 恢复绑定并复查。不要仅凭画面上有符号就认为封装仍有效。

7. 复用绘制时按[本机 API 缓存、局部预览与用量统计](../jlc-image-schematic/SKILL.md#本机-api-缓存局部预览与用量统计)核对接口，按重排后的实际位号生成局部图并统计用量。按[离线复核](../jlc-image-schematic/references/design-evidence.md#离线复核)记录来源版本、位号映射和差异，保留整页导出及原有的验收流程。入库时将同版设计依据和核对计划随审核资料另存至对应型号目录，既有候选和数据库保持兼容。

## 验收和入库

- 本地库在 `local-library/modules.sqlite3`。只有用户本人对生成后的具体版本明确确认入库，才执行 approve。绘制前的确认、发起绘制请求、无回复、工具输出均不构成入库确认。未确认的文件永不参与检索。若内容有变化，再次展示并取得新确认。
- 新版本用功能及关键参数命名变体，给 stage 传入 `--scenario <文件.json>`，文件包含 function、conditions、redesign 三个非空字符串。按[场景索引](../../local-library/SCENARIOS.md)中的示例区分当前用途与改型条件。布局使用相对锚点坐标，包括 labelAt，明确悬空脚放入 noConnect，保留库名 name 与厂商型号 mpn。
- 每个芯片型号单独使用 `local-library/review/<型号>/`，目录名与模块库型号一致。同一型号各版本的候选、布局、物料表、预览、网表和 DRC 审核记录放在一起，用变体和版本区分文件名。保留历史记录，不在 review 根目录散放文件。
- `scripts/capture.js` 供 lceda-pro invoke --code-file 只读使用。只处理单模块独立图页、正交导线和普通器件。核对没有无关内容，使用 --args 传 JSON，包含 project、page 的实际 UUID、anchor 位号及 ports 字典，例如 {"5V":"IN","GND":"Ground","BAT+":"Power"}。保存成功返回的 value 为 UTF-8 JSON。对于多模块图纸只提取明确归属的元件、文本和完整内部网络，先核对边界，避免整页入库。
- BOM CSV 使用位号、立创编号、型号、厂商、封装、规格。选择 `output` 中同一图页最终版的 PNG 和 CSV，核对两者对应的版本。`stage` 的候选参数只传文件名，工具自动建立型号目录，并按候选文件名前缀保存 `.png` 和 `-BOM.csv`，保留原件。若同版还有整页图、局部图或单独的装配清单，也将它们复制到该型号目录。验收后用输出的完整路径执行 `approve`。
```powershell
python -X utf8 -B $tool stage <型号> <变体> <布局.json> <物料.csv> <预览.png> <候选.json> --notes <参数和警告>
python -X utf8 -B $tool approve 'local-library/review/<型号>/<候选.json>' --confirmed-sha256 <已验收候选的完整摘要>
```
- 由代理依据真实对话执行确认步骤，摘要绑定版本，不用于身份认证。重复批准同一内容不增加版本。入库后用 list、pull 复查。不得自动发布用户的数据库、候选或工程文件。
