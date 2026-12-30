# PCB 工具使用

## 离线试排

在当前仓库根目录运行。每个 `--out` 使用未占用的新目录。只用标准库，所有坐标和尺寸均为 PCB 原生 mil，绝不能混入原理图的 10 mil 单位或毫米。

```powershell
$pcb = 'skills/jlc-pcb-layout/scripts/pcb.py'
python -X utf8 -B $pcb plan skills/jlc-pcb-layout/assets/demo.json --out tmp/pcb-demo
python -X utf8 -B $pcb intake 'output/组合图-P1/组合图-P1-netlist.json' --out tmp/pcb-input
```

第一条使用[独立合成样板](../assets/demo.json)。原图有器件重叠，检查 `before.svg`、`preview.svg`、`plan.json` 和 `方案核对.md`。示例数值不作为工艺推荐。第二条仅在有该网表时使用，其他项目换成本次导出的 `*-netlist.json`。输出 `inventory.json` 只作信息整理，不能代替 PCB 数据。

## 输入与输出

- `unit` 为 `mil`，`layers` 为 `[1,2]`，`box` 是板框，`keepouts` 列出两层都要避开的矩形。所有矩形均为绝对坐标 `[minX,minY,maxX,maxY]`。工具用线段外接框保守避开禁布区。孔、槽和其他形状不可省略。
- `parts` 由位号索引。需要 `footprint, code, locked, layer, x, y, body, pads`。外框 `body` 必须覆盖焊盘。焊盘格式为 `[脚号字符串,网名,层,x,y,宽,高,形状]`。无网络用空字符串，形状为 `rect` 或 `circle`。目前不支持重复脚号、长圆、异形、通孔、非直角旋转和自定义叠层。
- `tracks` 每段为 `[网名,层,线宽,x1,y1,x2,y2]`。顶层 1、底层 2。仅支持水平、垂直或 45 度直线。`vias` 每项为 `[网名,x,y,外径,孔径]`，普通双层贯穿过孔。铜连通按矩形、线段带宽、圆盘与贯穿层求交。钻孔、阻焊、热焊盘和真实铺铜要另外检查。
- `rules` 包含 `grid` 搜索步长、`width` 最小及自动线宽、`clearance` 异网铜间距、`gap` 同面器件间距、`edge` 板边退让。可选 `via: [外径,孔径]`，未给时不换层。显式规则应来自本板的原生规则、工艺和电气要求，工具不会从原生规则树自动推断合适的数值。
- `plan.move` 仅列允许平移的器件，保持面别和旋转不变。每项有 `zone`、`target: [x,y]`，可选 `step`、`priority`（小者先）、`near: "U1.3"`（按已定位焊盘中心替代目标点）。已有铜连接的网络不自动移动器件。脚位和初始目标必须来自 PCB 实物封装。器件外框与其他部分、板边和禁区同时检查。
- `plan.route` 是试走顺序。还需在 `plan.classes` 逐网声明 `signal`。已布、敏感、单焊盘和未分类网络保留给单独复核。关键网可用 `plan.manualTracks` 和 `plan.manualVias` 给出经审查的明确路径，格式同现有铜，在试走前加入障碍。所有路径通过审核再落板。
- 最多尝试三种布局权重和布线顺序组合。对可布网络按焊盘距离逐步连树，A* 搜索单次最多展开 25,000 个状态。失败原因可能是搜索预算、网格、摆放或约束，不能据此断定物理上无法布通。候选遇到失败不会写入。查看 `report.trials`、`report.manual`、`report.failed` 和 `report.opens`。
- `audit` 和 `verify` 返回 2 表示存在问题。未带原理图网表的 `audit` 中 `netDiff: null` 表示未核图板一致性。原生采集的飞线未清零、严格 DRC 未通过或缺少对应证据时，问题写入 `nativeIssues`。离线 `plan` 可返回未连完的预览，是否产生确认语以核对卡为准。

## 原生 CLI

使用当前版本的 `lceda-pro`。脚本复用仓库的客户端版本、连接状态和会话检查。先检查 `lceda-pro doctor`、`lceda-pro mode query` 与 `lceda-pro session list`，只读定位当前工程和 PCB UUID。使用仓库内的 API 缓存核对所装版本的命令组、几何、DRC 与飞线接口。

```powershell
python -X utf8 -B skills/jlc-image-schematic/scripts/eda_tools.py api --profile pcb
```

以本次核对的 `project` 与 `pcb`（均为 UUID）、`box`、`rules`、`keepouts`、`plan` 六项生成 `tmp/board-config.json`。不要复制样板尺寸。活动画布应已打开目标 PCB。`capture` 只读，不导入原理图、不清板。它在 `board.json` 中保存实际器件与焊盘、板框线、飞线数和原生规则。自动路径仅覆盖四条直线组成的矩形板框。无法确认的几何、图层、区域、铜皮或焊盘需走专项检查，不应删字段绕过。

```powershell
$session = '实际会话 ID'
$sch = '同版原理图导出的网表.json'
python -X utf8 -B $pcb capture tmp/board-config.json --session $session --out tmp/pcb-01-base
python -X utf8 -B $pcb audit tmp/pcb-01-base/board.json --netlist $sch --out tmp/pcb-01-audit
python -X utf8 -B $pcb plan tmp/pcb-01-base/board.json --netlist $sch --out tmp/pcb-01-plan
```

图板核对会比较器件、料号、BOM 装配状态、封装、逐脚网络和空脚。原生采集记录飞线数与严格 DRC 布尔结果，已知的初始错位或断线可在试排中修正。自动生成的内部网名如不一致，先人工核实并重新整理同版映射。仅原生采集、图板一致、所有多焊盘网络已连且有实际变更的候选会获得确认语。单焊盘接口仍要单独复核。完整预览、关键网、原生规则和版本交本人核对。数据摘要用于关联本次方案，不识别用户身份。

确认后才使用下列命令。`$reply` 取本人实际回复。执行前备份工程并确认原理图未变化。命令只平移已列入计划的未锁定器件、追加线段和过孔；不清空、不换层摆件、不改原有线、不改规则。命令组内重新比对器件、焊盘、实际铜、飞线和严格 DRC，结果异常尝试回滚。提交或保存阶段状态不明时不能假设已撤销。

```powershell
python -X utf8 -B $pcb apply tmp/pcb-01-plan/plan.json --session $session --reply $reply --out tmp/pcb-01-apply
```

完成后重新打开本次保存的工程再独立采集。若会话已变，先核对目标并更新会话。核实新鲜 DRC 与同版原理图，`verify` 比对的是原计划中保存的原理图网表。

```powershell
python -X utf8 -B $pcb capture tmp/board-config.json --session $session --out tmp/pcb-01-reread
python -X utf8 -B $pcb verify tmp/pcb-01-plan/plan.json --actual tmp/pcb-01-reread/board.json --out tmp/pcb-01-check
```

`before.json` 是布局核对数据，不能恢复整个工程。命令超时后先查客户端和原调用，保留工作目录。只读复核现状、差异及剩余操作，重新生成变更计划，避免重复写入。
