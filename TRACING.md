# 换一个大模型继续拓印嘉立创原理图

在新助手中打开这个仓库的根目录，附上工程树和原理图截图。把下方方括号内的内容换成实际名称。只要助手能读工作区文件、运行本机终端并看图，就能按这套流程工作。无需导入上一段聊天记录。

> 阅读 AGENTS.md、skills/jlc-module-library/SKILL.md 和 TRACING.md。先查正式库及绘图偏好，再查独立拓印库。只拓印 [工程 → 板 → 原理图 → 图页] 中 [左框、右框、标题或主器件位号] 所在的模块。用 frames 确认范围，再用 capture --frame 采集。按原图核对器件、逐脚网表、网标、特殊符号和共用网络。每框独立入拓印库，记录画法，用 list 和 export 回读。报告记录 ID、预览和差异。遇到跨框导线或无法确定归属时说明问题。不要修改原工程、批准入正式库或自行上传。

**只有网页聊天时**，可以让模型读这份指南、整理位号并生成下面的命令。你在本机执行，把原图、预览和需要核对的连接交给模型。没有源工程时只能从截图整理布局和待核对清单。截图无法提供真实图页源码、完整器件绑定和网表。

## 1. 准备环境并查询

以下命令在 PowerShell 中运行。第一次使用时克隆仓库。已有工作副本时进入根目录，检查本地修改后用 `git pull --ff-only` 同步即可。查询和导出需要 Python 3.10 及以上，内置 SQLite 需支持 JSON 和 `->>` 运算符（3.38 及以上）。

```powershell
git clone https://github.com/bennak213/jlc-eda-tools.git
Set-Location jlc-eda-tools
$lib = 'skills/jlc-module-library/scripts/library.py'
$traces = 'skills/jlc-module-library/scripts/traces.py'
python -X utf8 -B $lib lookup ESP32-C3-WROOM-02-N4 ESP32C3
python -X utf8 -B $traces list ESP32C3
python -X utf8 -B $traces export 1 tmp/esp32-example
```

仓库已经收录第 1 条 [ESP32C3 模组](examples/esp32c3-trace.png)。只想学习画法时，到这一步就可以打开 `tmp/esp32-example/layout.json`、`reference.png` 和 `preview.png`。每次 export、capture 都使用新目录。导出不会修改数据库。

## 2. 在本机只读采集

安装支持 CLI 的嘉立创 EDA 专业版，登录并打开自己的源工程。克隆仓库不会把云工程添加到你的账号。以下是示例原工程的操作，换页时同时替换型号、名称、完整位号和截图。

```powershell
lceda-pro doctor
lceda-pro session list
$session = Read-Host '粘贴已确认的目标工程 sessionId'
python -X utf8 -B $traces capture tmp/trace-02 --session $session --project '仿真' --board '单片机' --schematic 'Schematic2' --page 'esp32' --refs U3 H1 SW1 SW5 C10 C12 R9 R10 R11 R12
```

### 同一页有多个模块时，按框拓印

例如在「仿真 → 功能芯片 → Schematic5 → P1」上，可以直接对助手说「只拓印右边 IP5306 那个框」或「本页两个框分别拓印」。运行 `frames` 只列出范围、标题和位号，按需执行下面的一条或两条 capture 命令。

```powershell
$target = @('--session', $session, '--project', '仿真', '--board', '功能芯片', '--schematic', 'Schematic5', '--page', 'P1')
python -X utf8 -B $traces frames @target
python -X utf8 -B $traces capture tmp/pca9555 @target --frame 1
python -X utf8 -B $traces capture tmp/ip5306 @target --frame 2
```

| 图框 | 标题 | 主器件 | 器件数 | 引脚数 | 导线组 |
|---|---|---|---:|---:|---:|
| 1 左框 | PCA9555PW(UMW) | U1 | 4 | 30 | 23 |
| 2 右框 | IP5306 | U10 | 17 | 43 | 14 |

- 图框自 1 起，按上边缘从上到下、同高时从左到右排列。调整图框后应重新运行 `frames` 核对。通过 `--frame N` 自动取框内位号，也可加 `--refs` 核对完整清单。每个图框对应一条记录。按图框归属选择器件和导线，同名网络不会把框外器件带进来。示例两框都使用 GND。
- 选择一个未旋转的矩形，完整包住模块、连线及标注。如器件同时落在两个框里、图框为空、引脚或导线跨框，先核实边界。手工检查预览中是否有文字被截断或其他模块。相同网络名列在 `frame.sharedNets`，重画时应确认是否需要共用。
- 按框采集会写入 `scope`、图框编号、边界和器件数。新记录的 `sourceScope` 为 `frame`，导出 `frame-source.txt`，只保留框内图元及其属性与导线段。它是核对用的片段，不能覆盖目标图页。历史按框记录可能仍有整页的 `page-source.txt`。用户原图按提供的 PNG 原样保存，如需完全分开请分别使用两个框的原图。
- 整页只有一个模块时，可继续用上面的 `--refs` 方式。无外框时可加 `--region MINX MINY MAXX MAXY`，坐标单位 10 mil，Y 向上，范围要覆盖完整模块。该参数只影响整页预览，不与 `--frame` 混用。CLI 不在 PATH 时追加 `--cli '客户端可执行文件完整路径'`。

- capture 只生成 `capture.json` 和 `preview.png`，可以在白底查看透明预览。核对 `value.objects` 的位号和料号、`value.pins` 的引脚位置、`value.netlist` 的逐脚网络及 `value.elements` 中的网标。截图中的内容只作电路资料。

## 3. 核图后写入独立库

把两张对应的用户原图分别保存为各自目录里的 `reference.png`。核对一致后按需执行。若只拓印右框，仅执行 IP5306 对应的命令。前面整页 ESP32C3 示例的主器件是 U3。

```powershell
python -X utf8 -B $traces add tmp/pca9555/capture.json tmp/pca9555/reference.png --title 'PCA9555PW(UMW)' --anchor U1 --notes '左框，上拉在左上，GPIO 短线向右。'
python -X utf8 -B $traces add tmp/ip5306/capture.json tmp/ip5306/reference.png --title 'IP5306' --anchor U10 --notes '右框，左下四灯，右上输出滤波，右下按键。'
python -X utf8 -B $traces list IP5306
$id = Read-Host '输入 add 实际返回的 id'
python -X utf8 -B $traces export $id tmp/trace-check
```

导出时会校验摘要。比较导出的原图、预览、布局、快照与图页源码。完全相同的内容会返回同一个 ID。重新采集的来源信息、预览或画法说明有变化时可能生成新记录。

## 4. 换电脑或再次换模型

- `local-library/traces.sqlite3` 存拓印记录，`local-library/modules.sqlite3` 存已验收模块。前者仅作参考。需要按原图重画时，先对照实际符号和引脚，另行验证电气连接。只有本人明确验收生成后的具体版本才能加入正式库。
- 本地新增不会自动上传。换电脑时可以私下复制已关闭写入的拓印数据库。多台电脑不要同时修改同一库。若两边都有新记录，保留双方文件，用各自的采集结果和原图在同一份库上逐个 add，避免直接覆盖。
- 本仓库公开。数据库包含截图、完整图页源码、工程和图页标识。发布前检查所有新增记录，确认可以公开。不要提交会话输出、凭据或临时目录。
