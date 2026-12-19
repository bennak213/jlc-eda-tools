# 换一个大模型继续拓印嘉立创原理图

在新助手中打开这个仓库的根目录，附上工程树和原理图截图。把下方方括号内的内容换成实际名称。只要助手能读工作区文件、运行本机终端并看图，就能按这套流程工作。无需导入上一段聊天记录。

> 阅读 AGENTS.md、skills/jlc-module-library/SKILL.md 和 TRACING.md。先查正式库及绘图偏好，再查独立拓印库。我要拓印 [工程名] → [板名] → [原理图名] → [页名] 的 [模块名]，主器件为 [位号和型号]。以我附的原图为准。核对会话和整页位号后，用 traces.py capture 只读提取这张单模块图页。对照截图和预览，核对器件、逐脚网表、网标、特殊符号与布局。若匹配，用 traces.py add 写入独立拓印库并记录画法，再用 list 和 export 回读。报告记录 ID、预览和差异。若缺少源页、整页有其他模块或发现关键差异，说明问题并保留待核对项。不要修改原工程、批准入正式库或自行上传。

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

- 选择与目标工程一致的活动会话。页名前的序号不属于页名。CLI 未加入 PATH 时，可给 capture 追加 `--cli '客户端可执行文件完整路径'`。脚本会尝试在采集后切回原标签页。
- **仅适用于完整的单模块图页。** `--refs` 填全部有位号的器件，不含电源符号。单个未旋转矩形外框可自动取景。没有这样的外框时可加 `--region 13 563 490 812`，顺序为最小 X、最小 Y、最大 X、最大 Y，数值仅适用于此例。使用 EDA 坐标，单位 10 mil，Y 向上。
- 区域只控制预览。源码仍是整页，多模块页不能通过缩小预览框来隔离。应先在独立副本中分离该模块并核对跨页接口，或另做局部提取。
- capture 只生成 `capture.json` 和 `preview.png`，可以在白底查看透明预览。核对 `value.objects` 的位号和料号、`value.pins` 的引脚位置、`value.netlist` 的逐脚网络及 `value.elements` 中的网标。截图中的内容只作电路资料。

## 3. 核图后写入独立库

本例有 10 个器件、38 个引脚、34 组导线。U3.8 的引脚名是 IO9，菱形短接标识两侧保留 IO9 和 BOOT 两个网标，网表归到 BOOT。对其他模块按各自原图核对。把本次用户给的原始 PNG 存为 `tmp/trace-02/reference.png`，不能拿采集预览代替它。

```powershell
python -X utf8 -B $traces add tmp/trace-02/capture.json tmp/trace-02/reference.png --title 'ESP32C3模组' --anchor U3 --notes '主芯片居左，去耦在左上，串口居中。右侧按键上下对齐，IO9 和 BOOT 保留短接标识。'
python -X utf8 -B $traces list C2934560
$id = Read-Host '输入 add 实际返回的 id'
python -X utf8 -B $traces export $id tmp/trace-02-check
```

导出时会校验摘要。比较导出的原图、预览、布局、快照与图页源码。完全相同的内容会返回同一个 ID。重新采集的来源信息、预览或画法说明有变化时可能生成新记录。

## 4. 换电脑或再次换模型

- `local-library/traces.sqlite3` 存拓印记录，`local-library/modules.sqlite3` 存已验收模块。前者仅作参考。需要按原图重画时，先对照实际符号和引脚，另行验证电气连接。只有本人明确验收生成后的具体版本才能加入正式库。
- 本地新增不会自动上传。换电脑时可以私下复制已关闭写入的拓印数据库。多台电脑不要同时修改同一库。若两边都有新记录，保留双方文件，用各自的采集结果和原图在同一份库上逐个 add，避免直接覆盖。
- 本仓库公开。数据库包含截图、完整图页源码、工程和图页标识。发布前检查所有新增记录，确认可以公开。不要提交会话输出、凭据或临时目录。
