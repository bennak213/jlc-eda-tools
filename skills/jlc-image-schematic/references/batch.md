# 单图页批量绘制

适用嘉立创 EDA 专业版、普通器件、正交导线和独立图页。命令从仓库根目录运行，Python 3.10+，配套两个 Skill 目录保持相邻。检查本机客户端与接口版本，先确认本次功能、物料、跨页网络、工程及图页。切换图页、编辑图纸须等当前命令结束。脚本不会打开图页、切换工程或清空原图。

## 选用输入

**正式库复用**　用 `library.py pull` 生成的 `plan.json`。位号和坐标已重排，省去重新编写布局。指定 `--project-name` 和 `--page-name`。核实 notes、原版预览、子部件及装配状态；改变功能或参数时重新审核方案。

**新电路**　AI 从手册和用户决定生成独立的[设计计划](../assets/design-plan.json)，用[布局文件](../assets/batch-layout.json)表达摆放、线段和标签。示例是已核对过的 MAX3485ESA 末端方案，示例工程名要换成本次名称。命令可以直接覆盖名称，无需改动原文件。

```powershell
$skill = 'skills/jlc-image-schematic'
$batch = "$skill/scripts/batch.py"
$inputFiles = @("$skill/assets/design-plan.json", '--layout', "$skill/assets/batch-layout.json")
python -X utf8 -B $batch check @inputFiles
```

`check` 完全离线。预检计划、引脚集合、坐标、正交路径、导线组连通、标签与端口、NC 意外接线。预检无法判断功能选择是否正确。以手册和用户确认为准，尤其复查自动引出线的预期网名。

## 自动布局

新设计只需提供逐脚连接、经核实的料号和必要的选型偏好。已有明确布局要求时沿用手工布局。以下命令用 [MAX3485ESA 实例几何](../assets/auto-symbols.json) 在本地生成预览并复核，不连接 EDA。

```powershell
$skill = 'skills/jlc-image-schematic'
$batch = "$skill/scripts/batch.py"
$design = "$skill/assets/design-plan.json"
$prefs = "$skill/assets/auto-hints.json"
$folder = 'tmp/max-auto'
python -X utf8 -B $batch auto $design --layout $prefs --symbols "$skill/assets/auto-symbols.json" --out $folder
python -X utf8 -B $batch check $design --layout "$folder/layout.json"
```

实际新型号用自己的计划，改用已核实的 `--session $session` 代替 `--symbols 文件`。此时仅查询器件库，不操作图页。相同物料、封装、符号版本和位号可重用导出的 `symbols.json`，版本或引脚变化时重查。每次使用新目录。核对 `preview.svg` 后，将 `layout.json` 直接传给下文的 `--layout`。

可选的 [auto 偏好](../assets/auto-hints.json) 使用以下字段，无锚点坐标或手写线段。与 catalog 的布局草稿区分使用。

| 字段 | 用法 |
| --- | --- |
| models、footprints、specs | 按位号指定精确型号、封装和已核实规格。同编号多条记录时先消除歧义。 |
| anchor、rotations | 主器件位号和个别器件的固定角度。默认优先选 U 类多脚器件。 |
| rails | 按网名设 Power、Ground 或 Signal。常用电源与地名会自动识别，特殊电源要明确指定。 |
| area | 可用范围 [左,下,右,上]，默认 [50,100,1100,785]，单位为 10 mil。 |

脚本按连接关系选择主芯片周边位置，参考引脚出线方向旋转阻容，保留成对信号的支路关系。引脚、文字估计范围及其他导线作为障碍，正交搜索优先减少折弯。仅使用计划已有的网络标签，@ 内部网必须实体连通。供电和无源器件地采用电源符号，拥挤的芯片地可直接用标签。NC 不接线，DNP 留位。

适用于单符号、四向引脚、引脚坐标为 5 个 API 单位的整数倍。拆分多子部件、镜像、超出区域或走线无解时，调整偏好或切回有明确位置的布局文件。失败时不要通过修改原定接法来强行布通。SVG 用简化轮廓示意占用区域。文字宽度和真实符号图案须在 EDA 预览复核，仍需严格 DRC、逐脚网表检查和用户验收。

## 获取新器件引脚

若缺引脚几何，先在布局草稿的 `parts` 中按位号填 `[x,y,旋转角]`。用 `catalog` 读取库符号，自动旋转、平移引脚并保留草稿的其他字段。相同料号只查询一次。多条记录时按已选型号增加 `"models":{"H2":"PZ254V-11-03P"}`，必要时增加同结构的 `footprints`。检查所得型号、封装和脚号，再补齐布线。单符号可用此方式，已拆分的多子部件沿用模块库的 subParts 和绝对脚坐标。

```powershell
# 以下变量取自本次已核对的 EDA 会话和设计资料。
$target = @('--session',$session,'--project',$projectUUID,'--page',$pageUUID)
python -X utf8 -B $batch catalog $design --layout $draft @target --out $newLayout
```

- 坐标用 EDA API 单位，10 mil，Y 向上。完整 `parts` 每项为 `[型号,封装全名,x,y,逆时针旋转角,引脚坐标]`，引脚坐标可以是从 1 开始的顺序数组或按物理脚号的字典。可用 `specs` 按位号提供 BOM 规格，`attributes` 按位号提供属性位置数组。旋转角为 0、90、180、270，不支持镜像。
- `leads` 以 `位号.脚号` 为键，值为水平或竖直增量，自动从计划取网名。独立信号可用此功能，供电和无源器件地使用 terminals。可用 `routes` 的 `at` 手调标签位置。
- `routes` 每项生成一个导线组。每条 `paths` 路径按顺序填写脚号引用或坐标对。分支点必须显式拆段，在同一组中共用端点。需要可见标签才写 `label`。内部无名网络在计划中以 @ 分组，布局中省略标签。
- `terminals` 每项为 `[类型,网名,脚号引用或坐标,可选角度]`。支持 Power、Ground、AnalogGround、ProtectGround、IN、OUT、BI。符号直接落在引脚上时用脚号引用，执行时跳过零长度导线。独立说明放入 `texts`，每项含 x、y、text，可选 rotation。

## 执行与只读复核

```powershell
# 新设计用自己的设计计划和完整布局。复用时改用下一行的库计划。
$job = @($design,'--layout',$newLayout)
# $job = @($pulledPlan,'--project-name',$projectName,'--page-name',$pageName)
python -X utf8 -B $batch check @job
# 可选在线只读预检，示例只允许已确认的 3V3 和 GND 跨页共用。
python -X utf8 -B $batch probe @job @target --share 3V3 GND
# 确认方案且预检无误后，只运行一次写入命令。输出目录须全新。
python -X utf8 -B $batch draw @job @target --share 3V3 GND --out output/本次版本
# 对已经完成、位置和计划一致的独立图页可单独只读检查，无须重画。
python -X utf8 -B $batch export @job @target --out output/复核版本
```

- `draw` 内置 `probe` 检查，通常直接执行 draw 即可。先核实工程名、图页名及 UUID、空白页、位号、跨页网名、精确库器件与预计引脚。再批量放置、确认实际实例引脚、写入 NC/DNP、分组布线、放置标签和端口，显式保存前后检查网表、严格 DRC 和重叠。用户未指定共用网名时省略 `--share`。不要通过自动添加所有冲突网络来跳过确认。
- 只把命令摘要送入对话。导出目录以目录名为文件前缀，含设计计划和依据、完整与装配 BOM、网表、DRC、整页图和局部图。另存 `batch-input.json` 供排查。预览只需先看局部图和涉及的警告。保留原始计划及布局用于再次复核。检查前后端标签和 DNP 显示，确认无多余线头、文字重叠，并按 Skill 统计用量。
- 退出码非零时检查报错并停止后续命令。EDA 操作不是原子事务，Source 可能已落盘，CLI 超时后脚本还可能运行。确认调用结束后只读核实图页。完整图用 export，部分完成时只补缺失项。不要自动重试、清页、覆盖旧目录或自动入库。
