# 嘉立创 EDA 模块化原理图 Skill

给出芯片型号和参考电路图片后，先核对嘉立创器件手册、分配位号和物料，再经确认绘制到嘉立创 EDA。生成的模块须经本人验收，才加入本地 SQLite 模块库供下次复用。

项目用于 **#嘉立创EDA AI生态热身赛**。这是社区 Skill，不代表嘉立创官方设计或实物验证。

## 包含内容

- [`jlc-image-schematic`](skills/jlc-image-schematic/SKILL.md)：图片与型号输入、手册交叉核对、选料、绘图、网表与 DRC 验收。
- [`jlc-module-library`](skills/jlc-module-library/SKILL.md)：已确认模块的本地版本库、位号重排和复用。
- [`TP4056 与 TPS54560 场景`](examples/acceptance-cases.md)：可直接用于验收 Skill 的输入示例。
- [`tests/test_library.py`](tests/test_library.py)：验证入库摘要、导线组连通约束和重用时位号平移。

依赖嘉立创 EDA 专业版桌面客户端（支持 CLI 的版本）、[嘉立创 EDA CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 和 Python 3。实际 API 参数以本机 `lceda-pro --help`、`lceda-pro doc api` 为准。

## 使用

### 在另一台电脑继续使用

安装 Git 和 Python 3.10 或更高版本，在 PowerShell 中执行以下命令。查询、提取模块和运行测试只用 Python 标准库。

```powershell
git clone https://github.com/bennak213/jlc-eda-tools.git
Set-Location jlc-eda-tools
$tool = 'skills/jlc-module-library/scripts/library.py'
python -X utf8 -B $tool list
python -X utf8 -B $tool preferences
python -X utf8 -B -m unittest discover -s tests -v
```

本次快照包含 TP4056、TPS54560DDAR-JSM 和 STM32F407VET6 三个已验收模块及三条绘图偏好。用 Codex 打开仓库根目录即可读取工作区规则。实际绘图还需在新电脑安装嘉立创 EDA 专业版和 `easyeda-cli` 技能，登录后打开目标工程。原云端工程仍需通过 EDA 账户打开。

- `local-library/modules.sqlite3` 保存正式模块和偏好，`local-library/review/` 按芯片型号保存审核历史。
- `output/` 保存导出图、物料表、网表、检查结果及手册。`tmp/` 中随仓库提供的是历史调试资料，部分脚本含原工程图页标识和本机路径，请勿在新工程直接运行。
- 换机前先在原电脑提交并推送需要同步的改动，在另一台电脑执行 `git pull --ff-only`。SQLite 文件无法由 Git 自动合并，请避免在两台电脑同时修改数据库。仓库公开，提交前请核对新增文件和绘图偏好。

### 绘制和复用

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

1. 展示与完整型号匹配的数据手册页码、参考图截图，以及图片与手册的差异。
2. 位号在工程所有图页唯一；BOM 含立创编号、厂家、型号、封装和关键规格。阻容默认先试 0603，功率/电压/有效容值不满足时扩大封装。
3. NC/DNP 元件在原理图和 PCB 中留位，装配 BOM 排除；截图与 BOM 同一版本。
4. 逐脚网表与审核的参考电路一致，本图页严格 DRC 无错误；预览紧凑且器件、位号和文字不重叠。
5. 用户验收后的具体版本才允许入本地库。原理图通过检查仍需 PCB 布局、热设计和实物测试。

## 本地测试

```powershell
python -X utf8 -B -m unittest discover -s tests -v
```
