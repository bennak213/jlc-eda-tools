# 绘图辅助工具

在仓库根目录运行。使用 Python 3.10 或更新版本。区域预览需要已启动的嘉立创 EDA 专业版及支持 `SCH_Document.renderRegion` 的 CLI。本机已在 4.1.128.eafc08c8 验证。所有预览操作只读，不切换工程或图页。

## 本机文档

```powershell
$tools = 'skills/jlc-image-schematic/scripts/eda_tools.py'
python -X utf8 -B $tools api
python -X utf8 -B $tools api SCH_SourcePrimitiveComponent.add ISCH_SourcePrimitiveComponentAddOptions
python -X utf8 -B $tools api SCH_PrimitiveWire.create --full
python -X utf8 -B $tools --refresh api SCH_Document.renderRegion
```

- 不传方法名时预热局部预览所用定义。指定方法时展示参数、返回值和是否有附加说明。`?` 表示可选参数。完整的参数约束、接口限制和示例见 `--full`。可按需查询关联的类型名。
- 每次运行读取本机 `--help`，按发行版及构建号选择 `tmp/eda-tools/api/` 下的目录。缺失、损坏或摘要不符时重新查询本机文档。升级后自动使用新目录。遇到行为变化可在子命令前加 `--refresh`。缓存只保存文档，不缓存工程或用户会话。
- 同时安装两个发行版或未配置 PATH 时，在子命令前加 `--cli` 和选定的可执行文件全路径。首次使用前按 easyeda-cli 技能核对当前环境和实际 API。

## 模块预览

先从 `lceda-pro session list` 选择目标会话，在编辑器中打开目标图页，核对工程和图页身份。以下示例用当前活动文档读取 ID。确认活动页确实为目标页后再执行预览部分。

```powershell
$session = Read-Host '目标 sessionId'
$doc = (lceda-pro invoke --session $session --code 'return await eda.dmt_SelectControl.getCurrentDocumentInfo()' | Out-String | ConvertFrom-Json).value
$project = $doc.parentProjectUuid
$page = $doc.uuid
$refs = @('U2','C19','C20')
$png = "tmp/eda-tools/preview-$(Get-Date -Format yyyyMMdd-HHmmss).png"
python -X utf8 -B $tools preview --session $session --project $project --page $page --refs @refs --out $png
```

脚本核对会话、客户端桥接版本、工程、图页和位号。等画布稳定后，按实际引脚及相连导线组取景。相同位号的多个子单元一起计算，远处同名但未直接接入的导线不会单凭网名扩展范围。长公共线、没有连接到引脚的图形、特殊字体和旋转文字可能需要手工调整。

- `--padding 22` 设置自动取景时的额外留白，单位为 10 mil。`--width 800` 指定像素宽度。放大前优先缩小选取范围。
- 手工分区可将 `--refs @refs` 替换为 `--region 425 335 795 540`，四个值依次为最小 X、最小 Y、最大 X、最大 Y。此示例只适用于原 ME6211 示例的布局。
- 有 Pillow 时在白底显示透明 PNG，无 Pillow 时保留原始透明图。黑色引脚文字在深色背景上可能不清楚。可选安装命令为 `python -m pip install Pillow`。
- 已有图片不会覆盖。局部图用于可视检查，完整导出、网表、DRC、BOM 和验收仍走原流程。

## 用量统计

```powershell
$usage = 'skills/jlc-image-schematic/scripts/usage.py'
python -X utf8 -B $usage
python -X utf8 -B $usage --list
python -X utf8 -B $usage --turn last-complete
```

自动定位 `CODEX_THREAD_ID` 对应的本机 JSONL。也可用 `--log` 指定日志路径，用 `--turn` 加完整任务 ID 复核历史任务。换机后只能统计本机可用的日志。只记录用量和时间，CSV 存在 `tmp/eda-tools/usage/`，不加入 Git。

统计范围为一次 Codex 任务，包含同一任务内的工具交互和其他处理。读取任务开始、结束和用量事件，优先取累计计数的增量，跳过重复计数。计数重置或差异会标记 `counterWarnings`，有警告时按估算看待。缺少数据不等于零。日志时间保留原始时区，时长包含等待时间。

预览后自动统计。当前任务显示 `running`，最终回复写入日志后，下一次运行会补齐同一会话之前生成的临时报告。无需后台常驻进程。若需立即核对刚完成的任务，可在下一轮用 `--turn last-complete`。非缓存输入加输出用于比较工作量，含缓存的累计总数另列，两者都不等同于实际扣费。

## 验证

运行 `python -X utf8 -B -m unittest discover -s tests -v`。测试使用临时目录和模拟会话。安装 Node.js 18 或更高版本可同时运行区域预览模拟测试。本机实际预览无需另装 Node.js。
