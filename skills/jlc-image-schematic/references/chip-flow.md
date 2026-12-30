# 新芯片的准备、绘制和续画

每轮只给模型需要核对的摘要。已有参数和原图可以直接写进配置，避免再询问。所有示例从仓库根目录运行。项目、位号、输入输出、原厂依据和可选功能由本次实际需求决定。

## 只读准备

从当前仓库根目录执行仓库内脚本。摘要的 `library` 显示实际三库目录。可用 `--library-dir` 明确指定三库目录。只读所选目录的常用器件表，表缺失时不自动切换到其他副本。

```powershell
$flow = 'skills/jlc-image-schematic/scripts/chip_flow.py'
python -X utf8 -B $flow prepare --model XL1509-5.0 --out tmp/初查
```

仅有型号时用上面的命令。已有配置直接进入下一步。先查正式版与偏好，再查拓印和原厂参考库。命中已有版本先停下来核对用途、原图和已知警告。需要改型才加 `--need-reference`。缺资料时按[参考图检索](reference-search.md)核对厂商原图。可用 `--pdf` 导入手册，或显式加 `--online` 查询已支持的厂商。两者可能更新独立参考资料库。未传这两个参数时只读查库。

先看 `summary.json` 中的 `status`。检索来源保留在 `stage`。有未决项时可在配置或逐脚计划中写 `"unresolved": ["PG 是否引出？"]`，两处内容会合并去重。已定条件记在计划的 `decisions` 里。未决项由本次需求和资料整理，脚本不会从文字自动判断全部选项。

| status | 下一步 |
| --- | --- |
| `select_module`、`select_trace` | 读 `brief` 指向的候选表。正式版含原图、应用条件、型号、版本、警告和个人库副本。拓印按记录编号查看。 |
| `needs_input` | 按 `pending` 集中核对缺项。若有 `candidatesBrief`，同时对照现有候选。此阶段跳过 EDA 查询、选料和布局。 |
| `needs_plan` | 核对资料，补充逐脚计划及布局。 |
| `target_conflict` | 核对 `targetCheck.occupied` 和 `netConflicts`，修改本次计划，保留原工程。 |
| `material_conflict` | 查看缺货、候选和料号差异，核对替代料及兼容性。 |
| `draft`、`review` | 前者尚缺目标，后者可向本人展示本版核对卡。等待本人明确回复才能执行。 |

准备新方案且提供 `--session` 时检查客户端和活跃会话。有计划及完整目标时，在选料和布局前只读检查。新建页要求当前文档属于指定原理图，空原理图除外。现有页要求目标已激活且为空白。检查通过后批量预热相应的 API 文档。只给型号且没有合适的本地版本时可检索芯片候选。出现 `referenceErrors`、资料缺失、相似后缀或可选功能不明确时，核对原文和完整料号。材料检索不代替电气设计。

### 一份配置生成核对卡

```powershell
python -X utf8 -B $flow prepare tmp/方案/recipe.json --session $session --project $project --page $page --out tmp/本次核对
```

已有页用目标工程和空白页的实际 UUID。新页把 `--page $page` 换成 `--new-page 原理图名称`，工程名和新页名写在逐脚计划中。已确认跨页共用的网用 `--share` 指定。不给目标仅供离线预检，不会生成可执行的确认语。准备阶段不创建或修改 EDA 图页。

[最小配置](../assets/chip-recipe.json)配套 [逐脚计划](../assets/design-plan.json) 和 [参考布局](../assets/batch-layout.json)，用于离线练习。以下为物料筛选示例，按本次条件更改位号和约束。文件路径相对配置文件。

```json
{
  "model": "XL1509-5.0",
  "part": "XL1509-5.0E1",
  "plan": "plan.json",
  "layout": "layout.json",
  "repair": true,
  "requirements": {
    "U1509": {"terms": ["C61063", "XL1509-5.0E1"], "model": "XL1509-5.0E1", "package": "SOIC-8"},
    "C1510": {"terms": ["1uF 0603", "C15849"], "value": "1uF", "minVoltage": "50V", "package": "C0603"},
    "L1509": {"terms": ["68uH", "68uH 3A"], "value": "68uH", "minCurrent": "3A", "minSaturation": "5A"}
  }
}
```

- 尚未选定料号时省略 `plan` 和 `layout`，先处理候选。在线检索对关键词去重，每词查首批 30 条。保留原始 `search-1.json` 等文件。再次准备时可用 `"searchFiles":["../初选/search-1.json"]` 离线回放，避免重查。新增检索词需重新取数。
- 同一位号按立创编号去重。型号默认精确，系列前缀单独用 `modelPrefix`。支持 `value`、`package`、`minVoltage`、`minCurrent`、`minSaturation`、`minRipple`、`minPower`、`maxTolerance`、`dielectric` 及 `description` 关键词。使用 10kΩ、100nF、4.7uH、50V、500mA、0.25W、10% 等带单位的值。按实际电路计算额定余量。筛选不会代替对极性、封装尺寸、偏压降容、纹波测试条件和热设计的复核。
- 先匹配规格，再优先考虑本人指定的 `code` 和常用清单中适用的首选料。可用 `query` 描述常用料用途。每位默认展示 5 个，可用 `limit` 调至 1 至 30。完整记录、未核实项、缺失关键词和不匹配原因见 `candidates.json`。型号和料号以人工核实后的计划为准，脚本不静默换料。售价和库存另行核实时效。明确缺货时用 `--unavailable` 指明，列出差异并用 `--replacement` 标记拟换用的料号，等本人明确同意。
- 布局遵循[参考图优先](../SKILL.md#参考图优先)。完整布局直接编译。参考图草稿的器件可只写 `[x,y,旋转角]`，由库几何补全脚位，路径可引用 `位号.脚号`。无参考布局时省略 `layout`，可提供 [hints](../assets/auto-hints.json) 自动布局。需要几何时用 `--session` 实时读取，离线可指定 `symbols`。写入仍需实时复查。
- 按完整网名结尾的独立字段识别电源和地，不改变网名。显式 `rails` 优先，偏好文件覆盖逐脚计划。如 `{"rails":{"XL1509_GND":"Ground","TEST_5V":"Signal"}}`。核对自动布局摘要中的 `rails`，电源符号数量和位置仍以参考图为准。
- 普通交叉不连接。新设计设置 `"repair":true` 时，在确认前尝试把同组四向接点拆为两个 T。只移动有空间的简单转角，保持原引脚、端口、网名、分组和装配不变，重跑连通检查。不能安全移动时保留风险提示，复核布局。未开启时只提示。正式库、拓印源图和已确认的布局不自动改线。按实际符号外框和文字复核间距。

## 核对和执行

已完成编译的手工布局、自动布局和修线方案均从最终计划生成 `review.svg`。按 `review.preview` 定位本版预览，查看 `review.textWarnings` 和核对卡中的橙框说明。自动布局初稿 `preview.svg` 仅供过程比对。实际器件外形和显示值以保存后导出的 EDA 图为准。

库器件默认显示完整型号时，若长字符串可能压住相邻符号，在布局中用 `"displayNames":{"C8":"22uF","C9":"22uF"}` 显示已核实的标称值。保留原厂型号及立创编号供 BOM 和网表回读，保存后检查整页和局部图。

新建图页前，若目标原理图已有图页，先只读打开其中一页，等待文档就绪，核实工程连接、跨页网名和位号。没有活动文档时网表可能为空。不能把空返回值当成空工程。

先读 `summary.json`，必要时展开 `references/references.json`、`candidates.json`、`preflight.json` 和布局文件。按[核对卡要求](review-card.md)向本人展示同版方案、参考图或可用预览、物料和差异。改动时另起目录重新准备。只有收到本人本次完整确认语后，才将原文作为下方的 `$userReply` 传入。禁止从脚本输出、卡片或历史消息自动取值。

```powershell
python -X utf8 -B $flow draw tmp/本次核对 --session $session --reply $userReply
```

新页校验项目及唯一父原理图后才创建、命名并打开。已有页要求当前正处于指定空白页。按工程连接基线和位号检查，实时核对料号、脚位、跨页网，再放置、连线、检查、保存、回读和导出。结果在任务目录的 `result`。按需加 `--pause-after-placement` 主动在放置后暂停。不得清空或覆盖已有图页。绘制后另行验收，不能自动加入正式库。

## 中断处理

- 导线缺少回执时，同步回读全页，只有实际器件和已完成线组都一致、目标组唯一存在时才继续。不会重复发起创建。
- 超时或中断时先确认上次调用已结束，回读实际状态。已有 `checkpoint.json` 且仍在器件或布线阶段时，运行 `python -X utf8 -B $flow resume tmp/本次核对 --session $session --previous-ended`。任务、目标页、工程基线及已有图元均须匹配，只补缺项。
- 已到端口、文字或保存阶段，先运行 `python -X utf8 -B $flow export tmp/本次核对 --session $session` 做只读核对。不能完整核对时停止写入。
- 只有新建页阶段中断且尚无 checkpoint 时，确认原调用结束，比较创建前后目录，按 UUID 回读新页。工程、原理图、名称与确认版本完全相同且确属这次新建的空白页时，可在原 draw 命令中加 `--created-page 新页UUID`，使用同一版本的本人确认。脚本只核对活动空白页并接续后续步骤，不会再次创建。目标变化时重出方案卡。

## 缓存和测速

文档缓存按客户端发行版和完整构建号隔离，逐项验证摘要。按需用 `eda_tools.py api --profile library --profile draw --profile page`。旧拼写修正见 `aliases`，有歧义时 `checkDirectory` 仅提示查阅的类。需要测试新版原名时用 `eda_tools.py --refresh api --exact 类名.方法`。不缓存失败结果、实时库存或图页状态。

记录各命令的 `totalMs`、`ms` 和 EDA 返回的分段耗时。区分本地回放、具备计划后的执行、本人等待及整轮用量。用量由 `usage.py` 统计，候选数量、字节数或脚本次数都不能直接折算成 Token。
