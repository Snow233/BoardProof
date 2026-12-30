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

## 自己的图纸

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
