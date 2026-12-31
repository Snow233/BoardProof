# 用桌面编辑器独立复核

同一个焊盘，BoardProof 从 PCB 文件里读到的网名，和嘉立创 EDA 里显示的一样吗？用一份有 24 个逻辑引脚的官方样例分别读两次。

- BoardProof 从磁盘读取 `.eprj3` 索引、PCB 元件记录、属性和 `PAD_NET`。
- [编辑器脚本](../tools/editor_pins.js) 通过嘉立创 EDA 专业版 CLI，选择工程中的唯一 PCB，激活文档并等待就绪。读取 `pcb_PrimitiveComponent.getAll()`、各器件的 `getAllPins()` 及每个焊盘的编号、网络。

按板名、位号和脚号一一对照。哪边少了一个脚、哪个脚没有网名，都会记下来。同号焊盘要接在同一网络上才能合并。这里核对逻辑引脚的网络，物理焊盘数量和器件型号另查。

原版两边都读出 24 脚，全部一致。再故意改掉副本里的两条记录，把原版和副本交叉比较，应该恰好找出这两处。

## 一条命令复现

实测环境为 macOS arm64，嘉立创 EDA 专业版 4.1.148.7025a4ca。以 Python 3.10 或更新版本运行。桌面交叉验证单独需要支持 `open`、`invoke`、`session close` 的专业版客户端。核心命令行比较无需安装该客户端。

下载 [官方格式仓库的对应版本](https://github.com/easyeda/easyeda-eprj3-format/tree/211ebee8cb269a7c7b05950e4f9f1d443b293859/example/eprj3-example) 到本地，保留完整目录。进入 BoardProof 根目录，替换前两行路径。将 EDA 变量设为客户端可执行文件，不能只给 shell 别名。

```sh
SAMPLE="/path/to/easyeda-eprj3-format/example/eprj3-example"
EDA="/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro"
python3 -B tools/verify_reference_editor.py "$SAMPLE" --eda "$EDA"
```

加上 `--with-schematic` 可独立导出原理图网表，额外核对原版及改动版的逐脚声明。见[原理图与 PCB 核对](sync.md)。

此脚本仅用于上述可信官方示例。它拒绝带符号链接的工程，在临时目录建立两份副本及对照快照。第二份将 C1.1 从 GND 改为空网，将 R2.2 从 VCC 改接 GND。脚本仅用离线无窗口会话打开副本，避免客户端的双向文件同步影响原件。结束时关闭本次成功创建的会话，检查原工程文件清单和内容摘要未变。客户端自身可能保留后台服务。

| 磁盘工程 | 编辑器读数 | 实测引脚数 | 实测差异 |
| --- | --- | ---: | --- |
| 原版 | 原版 | 24 | 0 |
| 原版 | 改动版 | 24 | 2，C1.1 与 R2.2 |
| 改动版 | 原版 | 24 | 2，方向相反 |
| 改动版 | 改动版 | 24 | 0，保留一个空网 |

若遇到 `BRIDGE_NOT_READY`，说明编辑器在本次等待时间内未提供可调用的命令接口，无法给出比对结论。录制时曾在临时用户目录下遇到这一情况。恢复通常的桌面用户环境、使用同一版本客户端和新的工程副本后，四组对照全部通过。遇到相同提示可先确认客户端已就绪，再重跑验证命令。不要把客户端启动失败当作零差异。

另有不启动客户端的 [逐脚故障注入](../tools/check_reference.py)。它在临时副本上依次修改每个编号引脚，核对位号、引脚、类型和变化方向，不覆盖原件。

```sh
python3 -B tools/check_reference.py "$SAMPLE"
```

2026-12-30 实测 24 个单脚空网、24 个单脚反接、一次完整双网改名及一次原样对照，共 50 个案例全部通过。编辑器独立对照为上表的四组，50 个案例如前所述由文件读取器运行。

## 用器件库副本核对料号的影响范围

同一条器件库记录可能影响多个位号。用上文固定版本的官方样例执行下列命令。额外测试依赖这个样例的原始行号，不适用于自有工程。

```sh
python3 -B tools/check_reference.py "$SAMPLE" --with-materials
```

2026-12-31 在 50 个基础案例上增加 15 个用例，合计 65 个通过，原工程文件摘要没有变化。每次只在临时副本中修改一个库的一个字段。按原始 `Device` 引用独立确定预期位号，检查两侧值、库记录行、实例引用行和物料组增减数。全部 24 个引脚的网络应保持不变。

| 器件库记录行 | 预期影响位号 | 单次应有的变化 |
| --- | --- | --- |
| 197 | R1 至 R6 | 6 件 |
| 199 | L1 至 L3 | 3 件 |
| 201 | C1 至 C3 | 3 件 |

每组分别检查制造商、厂家料号、供应商、供应商料号和 BOM 收录标记。15 次共核对 60 条器件变化。例如 C1 继承库字段，证据为第 201 和 362 行。这是对磁盘解析器的验证。编辑器导出的采购数量、替代料兼容性仍需另核。

## 位置与方向的独立读数

使用同一份官方示例，选择额外核对[关键件位置](placement.md)。这条命令同时执行上方焊盘和图板检查，默认的焊盘导出结构保持不变。

```sh
python3 -B tools/verify_reference_editor.py "$SAMPLE" --eda "$EDA" --with-schematic --with-placement
```

2026-12-31 在上述版本上实测通过。脚本只在第二份临时副本中加入下列变化。每个版本分别读取桌面 API 的 `getState_Designator()`、`getState_X()`、`getState_Y()`、`getState_Layer()` 和 `getState_Rotation()`，与打开前存下的磁盘快照逐件比对。每版 12 件一致，图板核对分别检出 0 和 2 脚差异，原工程摘要未变。

| 位号 | 改动副本的设置 | 检查结果 |
| --- | --- | --- |
| C1 | X 增加 100 mil，角度从 90° 变成 −45°，翻到底面 | 位移 2.54 mm，角度变为 315°，翻面 |
| R1 | X 增加 60 mil，Y 减少 80 mil | 位移 2.54 mm |
| R2 | 只翻到底面 | 仅翻面 |
| R3 | 角度从 90° 变成 270° | 仅角度变化 |
| L1、R4 | 把 90° 分别写成 450° 和 −270° | 两件均未报位置变化 |

合计 4 件位置待核。该验证只覆盖此版本的 API 和文件字段，不检验实际封装几何或机械间隙。位置读数随临时目录清理。

## 验证自己的受信任工程

若已有测试工程的独立副本，可用下列命令单独导出 PCB 网络。记录 `open` 返回的 sessionId 后手动替换 SID。多板时选择同一板名或 UUID。只关闭自己新建的会话。命令示例适用于 POSIX shell。

```sh
mkdir -p build
"$EDA" open --path "/path/to/copy/project.eprj3" --mode offline --headless
SID="replace-with-new-session-id"
"$EDA" invoke --session "$SID" --code-file tools/editor_pins.js --args '{"pcb":"Main"}' > build/editor.json
"$EDA" session close --session "$SID"
python3 -B tools/check_editor.py "/path/to/original" build/editor.json --pcb Main
```

仅用这份专用导出做独立对照，不要当作原理图网表导入。返回码 0 表示一致，1 表示不同，2 表示输入错误。导出的文件含设计数据，请妥善保管。

## 文件格式与连接语义分别验收

```sh
for version in base swap broken rename shift
do
  "$EDA" format validate --file "examples/$version/pcb/Main.epcb2"
done
```

看返回体的 `value.ok` 与 `value.summary`，外层 `ok` 仅表明命令成功执行。五份自建示例在该版本默认严格校验下，各 92 条记录，0 错误、0 警告。每份均有 38 条 REF_UNVERIFIABLE 提示，涉及板索引和封装内焊盘引用。示例没有完整封装库，不用于生产或桌面画布验收。特意错接的版本同样通过格式校验，仍会被 BoardProof 标为待核。

官方旧示例原件在同一格式校验器下有 12 条模式错误。交叉对照保留了该版本原貌，编辑器实际可读出 24 个逻辑引脚。这个结果只覆盖已列出的输入、版本和 API。
