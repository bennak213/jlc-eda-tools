# 七个 PCB 项目的研读记录

以下链接固定到本次下载的 Git 提交。每项列出重点阅读的文件、本仓库实现和适用范围。首次下载的浅克隆与校验清单放在仓库根目录的 `tmp/pcb-upstreams/`，不随仓库分发。该目录清理后也可通过下面的提交链接复查。

本技能按当前仓库的网表、CLI、本人确认流程独立实现，没有复制上游源文件、执行安装脚本或注册其他技能。若后续直接引入源码，需核对相应提交的文件头、许可和声明。许可标注针对所列上游版本。

## 1. 拆分求解和落板

[yuan666-yuan/lceda-pro-skill](https://github.com/yuan666-yuan/lceda-pro-skill/tree/41787efc810607ae38f5b107df091280b93e0828) · [MIT](https://github.com/yuan666-yuan/lceda-pro-skill/blob/41787efc810607ae38f5b107df091280b93e0828/LICENSE) · `41787efc8106`

[pcb_route_solve.js](https://github.com/yuan666-yuan/lceda-pro-skill/blob/41787efc810607ae38f5b107df091280b93e0828/skills/lceda-pro/scripts/js/pcb_route_solve.js) · [pcb_place.js](https://github.com/yuan666-yuan/lceda-pro-skill/blob/41787efc810607ae38f5b107df091280b93e0828/skills/lceda-pro/scripts/js/pcb_place.js) · [pcb_route.js](https://github.com/yuan666-yuan/lceda-pro-skill/blob/41787efc810607ae38f5b107df091280b93e0828/skills/lceda-pro/scripts/js/pcb_route.js) · [pad_geometry.js](https://github.com/yuan666-yuan/lceda-pro-skill/blob/41787efc810607ae38f5b107df091280b93e0828/skills/lceda-pro/scripts/lib/pad_geometry.js)

把焊盘几何、布局估算、路径搜索与编辑器执行分开。`pcb_planner.py` 以目标距离和普通信号的曼哈顿距离加权，A* 试走时把换层和拐弯计入代价。`editor.js` 在命令组内增量写入。未移植退火优化、自动差分对或 BGA 扇出。

## 2. 采集基线与验收

[easyeda/easyeda-enhanced-pcb-skill](https://github.com/easyeda/easyeda-enhanced-pcb-skill/tree/e1bf594d4c5c474a916abe09853846d868f8ff7a) · [Apache-2.0](https://github.com/easyeda/easyeda-enhanced-pcb-skill/blob/e1bf594d4c5c474a916abe09853846d868f8ff7a/LICENSE) · `e1bf594d4c5c`

[acceptance.md](https://github.com/easyeda/easyeda-enhanced-pcb-skill/blob/e1bf594d4c5c474a916abe09853846d868f8ff7a/references/acceptance.md) · [compare_snapshots.py](https://github.com/easyeda/easyeda-enhanced-pcb-skill/blob/e1bf594d4c5c474a916abe09853846d868f8ff7a/scripts/compare_snapshots.py) · [SKILL.md](https://github.com/easyeda/easyeda-enhanced-pcb-skill/blob/e1bf594d4c5c474a916abe09853846d868f8ff7a/SKILL.md)

将规则、真实焊盘、原有铜、板框和飞线记入快照。`pcb.py compare` 对比两次采集，忽略线段方向及返回顺序，保留重复线段差异。保留前后预览以及保存重开后的二次核对。回流、参考平面与高速时序列为人工检查项。

## 3. 用实际试走结果挑选布局

[v0id-byte/lceda-pcb-automation](https://github.com/v0id-byte/lceda-pcb-automation/tree/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307) · [MIT](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/LICENSE) · `8edf100a2abb`

[place_route.py](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/tools/place_route.py) · [route_order.py](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/tools/route_order.py) · [router.py](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/lib/router.py)

在 `pcb_planner.py plan` 中改变摆件距离权重和试走顺序，先比失败网络数，再比过孔数、全板线长。每个网络用独立副本试走，一端失败就丢弃该网本轮新增的整条路径。未引入上游的脚本环境或外部求解器。

## 4. 限制改动范围

[zhoushoujianwork/easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent/tree/add9e801a3351d8d56f85c3bb6a3749bca8f22c3) · [MIT](https://github.com/zhoushoujianwork/easyeda-agent/blob/add9e801a3351d8d56f85c3bb6a3749bca8f22c3/LICENSE) · `add9e801a335`。其中 `extension/src/beautify/` 另按 Apache-2.0 许可，本技能未使用该目录。

[pcb-routing.md](https://github.com/zhoushoujianwork/easyeda-agent/blob/add9e801a3351d8d56f85c3bb6a3749bca8f22c3/.agents/skills/easyeda-agent/references/pcb-routing.md) · [pcb_tidy.go](https://github.com/zhoushoujianwork/easyeda-agent/blob/add9e801a3351d8d56f85c3bb6a3749bca8f22c3/internal/app/pcb_tidy.go) · [SKILL.md](https://github.com/zhoushoujianwork/easyeda-agent/blob/add9e801a3351d8d56f85c3bb6a3749bca8f22c3/.agents/skills/easyeda-agent/SKILL.md)

固定未列入移动清单的器件，禁止自动挪动锁定件或已有走线涉及的器件。`manualTracks`、`manualVias` 先占位，普通网还要通过 `route` 和 `classes` 双重筛选。沿用本仓库已有 CLI 会话，不启动第三方服务。

## 5. 按分区、顺序和锚点摆件

[nengjiazhi-stack/jlc-pcb-layout-skill](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/tree/b633962856c870414288d87383fccd080e18ee28) · [MIT](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/blob/b633962856c870414288d87383fccd080e18ee28/LICENSE) · `b633962856c8`

[plan.py](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/blob/b633962856c870414288d87383fccd080e18ee28/jlc-pcb-layout/scripts/plan.py) · [SKILL.md](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/blob/b633962856c870414288d87383fccd080e18ee28/jlc-pcb-layout/SKILL.md)

`pcb_planner.py place` 用 `priority` 排先后，`zone` 限制整个器件范围，`near` 绑定已安放器件的具体焊盘，避开板边、固定件和禁布区。设计参数由本板提供，示例数值不写成通用工艺规则。

## 6. 按实际铜检查连接

[stelliakkk/easyeda-pcb-skill](https://github.com/stelliakkk/easyeda-pcb-skill/tree/7bd46e821c9b464142c43fa719b95429db00a8ed) · [MIT](https://github.com/stelliakkk/easyeda-pcb-skill/blob/7bd46e821c9b464142c43fa719b95429db00a8ed/LICENSE) · `7bd46e821c9b`

[connectivity.py](https://github.com/stelliakkk/easyeda-pcb-skill/blob/7bd46e821c9b464142c43fa719b95429db00a8ed/skills/easyeda-pcb/scripts/connectivity.py) · [SKILL.md](https://github.com/stelliakkk/easyeda-pcb-skill/blob/7bd46e821c9b464142c43fa719b95429db00a8ed/skills/easyeda-pcb/SKILL.md)

`pcb_geometry.py audit` 计算矩形、圆、带宽线段的接触关系，按图层及贯穿过孔建立连通分组，报告同名断点、异网短路、间距不足和孤立铜。模型无法覆盖的几何转专项复核。

## 7. 原理图到 PCB 的独立核对

[wensedong/codex-lceda-pcb](https://github.com/wensedong/codex-lceda-pcb/tree/b37a53e8593235bbda4a7aec5c7fe57c76b8ed84) · [MIT](https://github.com/wensedong/codex-lceda-pcb/blob/b37a53e8593235bbda4a7aec5c7fe57c76b8ed84/LICENSE) · `b37a53e85932`

[native.cjs](https://github.com/wensedong/codex-lceda-pcb/blob/b37a53e8593235bbda4a7aec5c7fe57c76b8ed84/skills/lceda-pcb/scripts/native.cjs) · [pcb.cjs](https://github.com/wensedong/codex-lceda-pcb/blob/b37a53e8593235bbda4a7aec5c7fe57c76b8ed84/skills/lceda-pcb/scripts/pcb.cjs)

`pcb.py intake` 保留需上板的 DNP 器件，归集位号、料号、封装、逐脚网络和空脚。`net_diff` 在试排前和回读后核对图板。每个阶段写新目录，核对卡绑定本次计划。没有直接改写工程文件。

## 如何验证本地实现

运行[工作流](workflow.md)的合成样板，再从仓库根目录运行以下命令。测试包含模拟编辑器，使用 Node.js 时可验证工程切换、命令组和保存前的异常分支。模拟通过不代表实板已通过原生 DRC。

```powershell
python -X utf8 -B -m unittest discover -s tests -p test_pcb_layout.py
```
