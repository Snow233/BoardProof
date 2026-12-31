# 原理图与 PCB 引脚核对

原理图改完了，PCB 是否也更新了？用 `--sync` 核对位号、脚号和网名。此命令只读，不会替用户同步文件。

## 先看一处漏接和一处误接

在仓库根目录运行以下两条命令。左侧始终是原理图网表，右侧是 PCB。

```sh
python3 -B boardproof.py --sync examples/schematic.net examples/base --details
python3 -B boardproof.py --sync examples/schematic.net examples/broken \
  --watch J1 --details --html build/sync.html --json build/sync.json --markdown build/sync.md
```

第一条退出 0，11 个位号、37 脚一致。第二条退出 1，35 脚一致，2 脚网络不同。打开 `build/sync.html` 查看下列证据。

| 引脚 | 原理图网表 | PCB | 建议核对 |
| --- | --- | --- | --- |
| C1.1 | +3V3 | 空网 | [第 75 行](../examples/broken/pcb/Main.epcb2#L75)保留了引脚，网络为空。核实去耦电容的供电连接 |
| J1.5 | ALERT | +3V3 | [第 16 行](../examples/broken/pcb/Main.epcb2#L16)与接口定义不符。点击“原理图”查看原网表中的同网引脚，再切到“PCB”查看电源网络 |

接口追踪中 J1.1 的网名仍为 +3V3。同网端点少了 C1.1，多了 J1.5。这是上述两项差异对接口的影响，不能再算作两项接错。原理图网表没有位置坐标时只展示器件列表。

## 大批网名不一致时先查哪里

用同一张原理图核对批量改名后的 PCB。下例预期退出 1。

```sh
python3 -B boardproof.py --sync examples/schematic.net examples/rename \
  --details --html build/names.html --json build/names.json --markdown build/names.md
```

共 37 项差异。先看前 14 项，再按网络检查其余 23 脚。两边网名完全相同的脚仍按一致计数。要追踪这类引脚的对端变化，可加 [`--watch`](watch.md)。

打开[第十例交互报告](BoardProof.html#case-10)，或在解压目录打开 `build/names.html`。点「优先核对」，选 J1.3，再点减少的 R1.1 查看该脚的两侧记录。点「返回审查」后切到「端点相同」，选 `GND → GND_SYS`。列表应只剩 8 脚。可在组内搜索位号，点「全部」取消分组，搜索词需单独清空。

| 核对顺序 | 本例数量 | 如何确认 |
| --- | --- | --- |
| 只在一侧存在 | 2 件 | 原理图有 R1，PCB 有 R11。回查位号与转换设置。两个器件共涉及 4 个单侧引脚 |
| 同网端点有变 | 12 脚 | J1.3 的同网端点少了 R1.1，多了 R11.1。C1.1 的对应变化是 R1.2 和 R11.2。先核实这两个位号，再逐项核对关联端点 |
| 网名不同但端点相同 | 6 组，23 脚 | 例如 GND 与 GND_SYS 的 8 个端点逐一对应。仍需核实外部引用、规则和网络标签 |

最后一类要求两侧同网的**全部位号和脚号**相同，至少有两个端点，并且两侧网名都没有在对方继续使用。单端网、网名互换或复用、空网、缺件和缺脚均保留在优先核对范围。即使内部 ID 相同，也不会跨图纸推断 R1 和 R11 是同一件。分组只安排阅读顺序，所有差异都会保留并使命令退出 1。

JSON 的 `sync_review.priority` 按复核项计数，整件单侧存在算一项。`same_members` 统计其余脚数，`groups` 按原理图和 PCB 网名列出各组。每条 `issues[].sync_hint` 给出分组理由。引脚项还会给出该脚的同网端点减少和新增数，以及每侧最多 8 个端点示例。不同脚可能引用同一个端点，不要把这些数直接相加作为改接数。SARIF 在每条结果的 `properties.sync_hint` 中保留同样的证据，所有差异仍为错误级别。

## 用桌面版直接核对一个工程

适合已有嘉立创 EDA 专业版桌面客户端的工程师。请先保存所有图纸，在工具仓库根目录运行。`EDA` 指向自己安装的可信客户端可执行文件，`PROJECT` 指向受信任的文件夹工程或 `.eprj3` 索引。报告路径放在原工程目录之外。

```sh
EDA="/path/to/LCEDA-Pro"
PROJECT="/path/to/project"
python3 -B boardproof.py --sync "$PROJECT" --eda "$EDA" --details \
  --html build/live.html --json build/live.json
```

多板工程加 `--after-pcb PCB1`。同板组有多张原理图时，再加 `--schematic Schematic1`。两个参数均可用相应文档的 UUID。可同时加 `--watch R2 --impact`。此命令只读取磁盘中已保存的版本，未保存的编辑不会出现在报告中。

1. 读取工程索引，按 `profile.pcbs` 和 `profile.schematics` 中相同的 `board` 找到对应文档，并检查 `profile.sheets`。不跨板组选择图纸，跳过仿真文档。
2. 只复制所选索引、PCB、对应图页及存在的同名 `.ecfg` / `.evar`。在临时目录中解析原始 PCB，随后以离线无窗口模式打开这个副本。核对编辑器的文档 UUID 和图页列表，再分别导出 PCB 焊盘和原理图网表。
3. 编辑器读到的 PCB 名称、逻辑引脚和网络必须与文件一致。确认后才检查原理图与 PCB 是否相符。结束时关闭确认属于临时副本的会话，复查输入文件内容摘要，清理临时副本和导出。

退出 0 表示声明一致，1 表示发现差异，2 表示核对未完成。`sync.editor` 记录文档名、图页数、核验的 PCB 逻辑引脚数和输入文件数。发生超时、编辑器崩溃或未返回可确认的会话信息时，请检查客户端会话列表。工具不会尝试关闭来历不明的会话。

已在 macOS 客户端 4.1.148.7025a4ca 的官方样例验证，原理图 Schematic1 有 3 页，PCB1 的 24 个逻辑引脚与文件一致，7 个输入文件内容未变。故障副本检出 C1.1 第 358 行为空网、R2.2 第 399 行接入 GND。测试只覆盖这一版客户端与文件夹格式。需要外部库、特殊层级结构、非标准目录或没有板组信息的工程，请先在 EDA 自行导出网表，再用下面的双输入方法。不要将不可信工程交给桌面客户端，也不要对纯 PCB 示例 `examples/base` 使用 `--eda`。

## 已有原理图网表

从嘉立创 EDA 专业版导出 JLCEDA 格式的原理图 JSON 网表，保留 `components`、`props.Designator` 和 `pinInfoMap`，文件后缀为 `.net` 或 `.json`。右侧可用文件夹工程、`.eprj3` 索引、工程 ZIP 或单个 `.epcb2`。两侧也支持[规范化 JSON](formats.md)。多板工程用 `--after-pcb` 选择 PCB。先确认网表与所选板对应，工具不会猜测正确的图纸。

```sh
python3 -B boardproof.py --sync schematic.net board.zip --after-pcb Main \
  --details --html build/sync.html --sarif build/sync.sarif
```

若使用桌面版 CLI，可在**独立的受信任工程副本**上执行以下命令。把 `EDA` 设为客户端可执行文件路径，把 `SID` 换成本次 `open` 返回的会话 ID。多张原理图需要指定唯一的名称或 UUID。结束时只关闭自己新建的会话。

```sh
mkdir -p build
"$EDA" open --path "/path/to/copy/project.eprj3" --mode offline --headless
SID="replace-with-new-session-id"
"$EDA" invoke --session "$SID" --code-file tools/editor_schematic.js \
  --args '{"schematic":"Schematic1"}' > build/schematic.json
"$EDA" session close --session "$SID"
python3 -B boardproof.py --sync build/schematic.json "/path/to/original" --details
```

[导出脚本](../tools/editor_schematic.js)读取工程树，激活指定原理图的图页，等待文档就绪后调用 `sch_ManufactureData.getNetlistFile`。若客户端报错、原理图未就绪或无网表，请停止本次判断。导出文件含设计数据，不要上传到公开仓库。

## 如何判断

- 原理图和 PCB 的内部 ID 属于不同来源。即使两个 ID 恰好相等，核对也只按位号和脚号匹配。位号不同的器件分别列为单侧存在。请核查位号和“转换到 PCB”设置，不自动忽略缺件。
- 网名按加载后的值精确比较，区分大小写。即使整个网络只是改了名字，也会列出每个不同的引脚。空串表示存在但空网，缺脚单列。整件单侧存在时，报告中的 `unmatched_pins` 包含该件所有脚号和网络。
- `sync.same` 和 `sync.different` 统计两侧都有的引脚，`only_schematic` 和 `only_pcb` 统计单侧脚数，包含整件缺失。`issues` 按引脚或整件列出复核项。引脚数与复核项数可能不同。
- 退出 0 表示引脚声明一致，1 表示有差异，2 表示输入或输出失败。可同时使用 `--watch` 和 `--impact`。模式不核验物料和改版清单，核对两版 PCB 请用常规比较。实际铜线、设计规则及电气安全仍需独立核验。

## 桌面交叉验证

2026 年 12 月 30 日，在 macOS 上使用嘉立创 EDA 专业版 4.1.148.7025a4ca 和[指定版本官方样例](editor.md)实测。在两个临时副本上分别读取编辑器导出的原理图网表和 PCB 焊盘。原版 12 件、24 脚全部一致。另一份仅改变 PCB，准确检出 C1.1 从 GND 变为空网、R2.2 从 VCC 变成 GND。四组 PCB 对照结果依次为 0、2、2、0，原工程摘要未变。

```sh
python3 -B tools/verify_reference_editor.py "$SAMPLE" --eda "$EDA" --with-schematic
```

此例中原理图和 PCB 的 12 个器件 ID 均不同。若按两版 PCB 的逻辑比较，会多出 12 条身份待核。该实测只覆盖指定客户端、样例与导出方式，不能推断所有版本和多层级工程都适用。
