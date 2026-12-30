# 单图页批量绘制

新芯片优先使用[统一准备、确认和续画](chip-flow.md)。它复用本页的计划、布局、实时检查和导出。下文分步命令可用于单独诊断或正式模块复用。统一入口只在本人确认后按指定父原理图创建并打开新页。

先按[方案选择卡](review-card.md)展示 check 的方案和预览。下文 `$userReply` 只能取自本次本人明确点击或发送的完整确认语，不可自行生成。核对目标 UUID、网络、位号和缺货情况后再请本人确认。

适用嘉立创 EDA 专业版、普通器件、正交导线和独立图页。命令从仓库根目录运行，Python 3.10+，配套两个 Skill 目录保持相邻。检查本机客户端与接口版本，先确认本次功能、物料、跨页网络、工程及图页。切换图页、编辑图纸须等当前命令结束。脚本不会打开图页、切换工程或清空原图。

## 选用输入

**参考图布局**　先按[参考图优先](../SKILL.md#参考图优先)比对符号和引脚分布。符号匹配时，按照参考图填写 `parts` 草稿，用 [catalog](#获取新器件引脚) 补全几何，再按图填写 `routes`、`terminals` 和 `attributes`。内部无名连线在计划中用 `@` 分组，路径省略 `label`。端口已标出网名的同组导线也省略 `label`。已有独立网名须维持连接与隔离，最终用局部图核对标注。

**正式库复用**　确认原版预览符合上述布局要求后使用快速复用流程。已有 `library.py pull` 的 `plan.json` 时也可直接传给 `batch.py`，指定 `--project-name` 和 `--page-name`。若仅需重排，从 `reuse.py check` 生成的 `batch-input.json` 取出 `plan` 字段另存为逐脚计划，配合新布局检查。核实 notes、子部件及装配状态。改变功能或参数时重新审核方案。

**新电路**　AI 从手册和用户决定生成独立的[设计计划](../assets/design-plan.json)，用[布局文件](../assets/batch-layout.json)表达摆放、线段和标签。示例是已核对过的 MAX3485ESA 末端方案，示例工程名要换成本次名称。命令可以直接覆盖名称，无需改动原文件。

```powershell
$skill = 'skills/jlc-image-schematic'
$batch = "$skill/scripts/batch.py"
$inputFiles = @("$skill/assets/design-plan.json", '--layout', "$skill/assets/batch-layout.json")
python -X utf8 -B $batch check @inputFiles
```

`check` 默认离线。预检计划、引脚集合、坐标、正交路径、导线组连通、标签与端口、NC 意外接线。`layoutWarnings` 提醒偏离 5 单位网格的线端、多余线头、标签长度不足、文字压线和文字相互重叠。文字边界按可见且位置已知的标注估算。只有本次新画且未指定位置的标签会尝试在原水平线段内避让。预检无法判断功能选择是否正确。

已知目标且有会话时，`batch.py check` 和 `reuse.py check` 加 `--check-target`。脚本核对工程、现有空白页或待建页所属原理图，读取已用位号和已有网名。复用会先自动重排位号，不能同时指定 `--used`。遇到未确认共用的同名网络时停止出卡。检查不会建页、切页或修改工程。绘制时仍按最新工程状态重新检查。

`batch.py check --out` 和 `reuse.py check --out` 生成 `方案核对.md` 与 `review.svg`。摘要中的 `review.preview` 指向本版图，`review.textWarnings` 是文字提示数。橙框用于定位待复核项。图形轮廓、默认标注和库表达式显示值仅作示意，必须用实际 EDA 图复核。

## 快速复用

先查本地已验收模块。可以一次给出多个型号。未命中的型号列在 missing，绘图偏好列在 preferences。加 `--out` 可保存原始验收图，路径见 preview。

```powershell
$lib = 'skills/jlc-module-library/scripts/library.py'
$reuse = 'skills/jlc-image-schematic/scripts/reuse.py'
python -X utf8 -B $lib lookup STM32F103C8T6 ESP32-S3R8 --out tmp/mcu-review
```

核对用途、供电、负载、可选引脚、原版警告和改型条件。已明确的内容无需重复询问。按确认结果指定 `--variant` 或正向用途关键词 `--function`，配合 `--version` 锁定版本。脚本只接受唯一匹配。下例仅用于已确认的 STM32 双晶振 SWD 版本，基准器件坐标为 (400,480)，只共用 GND，其余外部网名前加 A_。

```powershell
$selection = @('STM32F103C8T6','--function','SWD','--version','1','--at','400','480','--share','GND','--net-prefix','A_')
$target = @('--session',$session,'--project',$projectUUID,'--page',$pageUUID,'--project-name',$projectName,'--page-name',$pageName)
python -X utf8 -B $reuse check @selection @target --check-target --out tmp/f103-review
```

离线检查的 `--used` 可选。复核 `module.json` 中的来源、位号映射和布局提示，`batch-input.json` 含完整计划。将本次 `review.svg` 与保留旧位号和网名的 `approved-preview.png` 对照，使用前缀时尤其要检查文字宽度。不共用任何网络时省略 `--share`。共用网名填原模块中的准确名称。绘制时会拒绝未经确认的跨页同名网。

确认方案并核对实际活动图页后，再运行一次写入命令。以下变量取自本次会话和目标图页。所有新任务都使用未占用的目录。

```powershell
$target = @('--session',$session,'--project',$projectUUID,'--page',$pageUUID,'--project-name',$projectName,'--page-name',$pageName)
python -X utf8 -B $reuse draw @selection @target --reply $userReply --out output/f103-run
```

脚本先检查空白页、读取全工程已用位号和原有连接，再重排、预检并保存检查点。器件和符号按需去重，最多并发 4 个只读查询。放置、接线、校验、保存按顺序执行。每轮耗时记在 `timings.jsonl`，单位为毫秒。`totalMs` 是本次脚本执行用时，`edaStagesMs` 已计入 `edaInvocationMs`。这些计时不含 AI 查资料、生成方案和等待回复的时间。结果在 `result/`，包含逐脚计划、BOM、装配 BOM、网表、DRC、预览和设计依据。

### 中断后恢复

CLI 超时后，原调用可能继续执行。确认它已结束，先只读查看目标页。保留原目录中的 `checkpoint.json`，勿重跑 `draw`。根据进度只选一种操作。

- 只放了部分器件或导线，尚无端口、电源符号和说明文字时，用 `python -X utf8 -B $reuse resume --out output/f103-run`。核对原工程连接、位号、位置、封装、引脚和已有导线后补缺。可在测试页首次绘制时加 `--pause-after-placement` 验证该流程。
- 图已完成但本地导出中断时，用 `python -X utf8 -B $reuse export --out output/f103-run` 只读复核并导出。此命令不保存图页。若已经有 `result/`，直接检查现有结果。
- 原会话失效时，核对原工程和图页后加 `--session 新会话ID`。检测到额外图元或与计划不符时先处理差异。没有检查点的图页、部分端口或文字已放置的图页需要定点处理。检查通过后仍须本人验收才能入库。

## 简写计划

新设计可在设计 JSON 的 `components` 里用逗号列出多个位号。仅合并料号、物理脚接法、装配状态和依据完全一致的器件。物理脚号从 1 连续编号时，`pins` 可以按脚号顺序写成数组，NC 写 `null`。跳号、字母脚号和特殊焊盘以原有的脚号字典表示。以下两只电容各自占用一个位号。

```json
{
  "C1,C2": {
    "code": "C1591",
    "spec": "100nF 50 V X7R",
    "basis": "已核对的两处 3V3 去耦，每处一只",
    "pins": ["GND","3V3"]
  }
}
```

`batch.py` 和 `design_check.py` 会先展开位号和引脚，重复位号会报错。相同的内部网标记也会共用，独立支路须分开命名。仍须记录 sources、decisions、unresolved，对照手册逐个核对。自动布局同时输出展开后的 `plan.json`，可与 `layout.json` 配套用于后续复核和绘制。规格可写在器件的 `spec`，布局里的 `specs` 按位号优先。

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
| rails | 逐脚计划和偏好文件都可显式设 Power、Ground 或 Signal。偏好优先。自动识别 XL1509_12V、IP53_VIN、XL1509_GND 等带前缀的网名。特殊电源和容易混淆的信号要明确指定。 |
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
python -X utf8 -B $batch check @job @target --share 3V3 GND --out tmp/本次方案
# 可选在线只读预检，示例只允许已确认的 3V3 和 GND 跨页共用。
python -X utf8 -B $batch probe @job @target --share 3V3 GND
# 确认方案且预检无误后，只运行一次写入命令。输出目录须全新。
python -X utf8 -B $batch draw @job @target --share 3V3 GND --reply $userReply --out output/本次版本
# 对已经完成、位置和计划一致的独立图页可单独只读检查，无须重画。
python -X utf8 -B $batch export @job @target --out output/复核版本
```

- `draw` 内置 `probe` 检查。先完成方案核对。核实工程名、图页名及 UUID、空白页、位号、跨页网名、精确库器件与预计引脚。再批量放置、确认实际实例引脚、写入 NC/DNP、分组布线、放置标签和端口，显式保存前后检查网表、严格 DRC 和重叠。用户未指定共用网名时省略 `--share`。不要通过自动添加所有冲突网络来跳过确认。
- 只把命令摘要送入对话。导出目录以目录名为文件前缀，含设计计划和依据、完整与装配 BOM、网表、DRC、整页图和局部图。另存 `batch-input.json` 供排查。预览只需先看局部图和涉及的警告。保留原始计划及布局用于再次复核。检查前后端标签和 DNP 显示，确认无多余线头、文字重叠，并按 Skill 统计用量。
- 退出码非零时检查报错并停止后续命令。EDA 操作不是原子事务，Source 可能已落盘，CLI 超时后脚本还可能运行。确认调用结束后只读核实图页。完整图用 export，部分完成时只补缺失项。不要自动重试、清页、覆盖旧目录或自动入库。
