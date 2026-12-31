# BoardProof 输入与验证边界

在项目根目录执行以下命令，使用 Python 3.10 或更高版本。加载器只读本地文件，不启动 EDA、发送项目数据或写回工程。

```sh
python3 -B - <<'PY'
from src.loader import load
board = load("examples/base", pcb="Main")
print(board["name"], board["format"])
print(len(board["parts"]), sum(len(part["pins"]) for part in board["parts"]))
print(next(part for part in board["parts"] if part["ref"] == "U2"))
PY
```

这份示例应输出 Main、eprj3、11 个器件和 37 个编号引脚。U2 的 1 脚为 SDA，2 脚为 SCL。可用 `load("examples/base/pcb/Main.epcb2")` 直接读取同一板。

## 如何选择输入

| 输入 | 选择方式 | 返回的 format |
| --- | --- | --- |
| 文件夹或 `.eprj3` 索引 | 文件夹根部只能有一个索引。多块 PCB 时指定 `pcb="板名"` 或 `pcb="UUID"` | `eprj3` |
| [文件夹工程 ZIP](zip.md) | 一份索引与对应的 `pcb` 子目录，选板方式同文件夹。可用 `--list-pcbs` 读取候选板 | `eprj3` |
| 单个 `.epcb2` | 只接受一个 PCB 文档，直接用文件名识别 | `epcb2` |
| 嘉立创原理图原生 JSON 网表 | 将带 `components` 字段的 JLCEDA 网表保存为 `.json` 或 `.net` | `jlceda` |
| 规范化 JSON | 顶层包含 `parts` 数组，可用 `.json` 或 `.net` | `json` |

文件编码为 UTF-8，可带 BOM。直接读取独立文件时无需指定 `pcb`。输入缺失、名字冲突、选板不唯一、网表结构不明确时，`load` 抛出 `ValueError`。请先修正源文件或重新导出。

## 工程与焊盘

保持工程目录结构，索引和同级 `pcb` 文件夹缺一不可。加载器按 `profile.pcbs` 的键和条目中的 `title` 找到 `pcb/<title>.epcb2`，并核对文档头中存在的 UUID。文件名必须与板名一致。旧版数据库工程、其他归档格式和仅有原理图的工程不在此路径的支持范围内。

在 PCB 文档中按实体 ID 关联元件、属性和引脚，允许焊盘记录排在元件前面。

| 输出字段 | 数据来源 |
| --- | --- |
| `uid` | `COMPONENT` 头部的 `id`。适合比较同一工程的修订版，重新导入后应复查标识是否保持 |
| `ref` | 位号来自 `Designator`，按 `ATTR.parentId` 回查元件 |
| `device`、`footprint`、`value` | 读取实例属性，解析嵌套的 `DeviceName` 和 `FootprintName`。可从同文件设备库和封装库的 `META` 补足名称及默认值。未解析的引用可能显示为库 ID |
| `x`、`y` | 元件锚点坐标，沿用 PCB 文件的 mil 单位 |
| [选料字段](bom.md) | 制造商、厂家料号、供应商、供应商料号、BOM 收录标记。实例优先，可从器件库继承。非空值进入器件记录及解析摘要 |
| `orientation[位号]` | 从 `COMPONENT.angle`（度）和 `layerId`（1 顶面、2 底面）读取有效朝向，供[关键件检查](placement.md)使用 |
| `pins` | 解析 `PAD_NET` 头部编码的数组，用元件 ID 和引脚编号关联 `padNet`。同号焊盘网络相同则合并，不同则报错 |

**比较的对象是元件引脚的网络指派。** 空字符串表示显式空网。缺少一条引脚记录不能推定为悬空。独立焊盘、铜皮、过孔、导线和无编号机械特征均不参与网络计算。不能据此证明物理连通、实际断线或电气安全，交付前仍需在 EDA 中检查设计规则和布线。当前要求每个实体元件至少有一条显式的编号引脚记录，不支持零引脚或未分配位号的元件。

## 原理图与规范化 JSON

支持以下最小原理图网表示例。桌面 CLI 若返回 `{"ok":true,"value":...}`，其中 `value` 可为网表对象或该对象的 JSON 文本。

```json
{
  "components": {
    "id17": {
      "props": {"Designator": "R1", "DeviceName": "Resistor", "FootprintName": "R0603", "Value": "10k"},
      "pinInfoMap": {"1": {"net": "VCC"}, "2": {"net": ""}}
    }
  }
}
```

同一位号的多子件按编号合并。共用引脚必须指向相同网络，非空型号、封装和值也须一致。多子件合并后清空 `uid`，避免把某一个子件标识误作整个封装的标识。PCB 实体 ID 与原理图元件 ID 的含义不同，建议比较来自相同导出流程的版本。

对应的规范化 JSON 如下。

```json
{
  "name": "Example",
  "parts": [
    {"ref":"R1","uid":"id17","device":"Resistor","footprint":"R0603","value":"10k",
     "x":null,"y":null,"pins":{"1":"VCC","2":""}}
  ]
}
```

`ref` 和非空对象 `pins` 为必填项。网络值不能是 `null`。引脚编号保留前导零。文本去掉首尾空白，保留大小写。可选文本缺省为空字符串，缺失坐标为 `None`。仅从 `parts[*].pins` 读取连接，额外的倒排网表 `nets` 和统计字段不作为输入。重复 JSON 键、重复位号、重复非空元件 ID、非有限坐标和冲突的引脚指派都会拒绝加载。

## 从差异回到原文

对于 PCB 输入，板级 `trace` 记录文件名和每个逻辑引脚的 `PAD_NET` 物理行号，从 1 起计，包含空行。一个逻辑引脚可能对应多个同网焊盘。报告里可在引脚变化的 `before_source` 与 `after_source` 中核查所有对应行号，页面至多显示前六个。未声明的引脚或 JSON 网表没有相应的行号字段。行号和文件名不影响工程摘要。

器件属性的来源单列在 `trace.fields[位号]` 中。型号、封装、参数、位号和器件 ID 变化会引用实际采用的 `COMPONENT`、`ATTR` 或库 `META` 行。继承库默认值时同时给出实例的引用行和库记录行，实例覆盖默认值时只引用生效的记录。整件增删只引用存在一侧的器件、位号和型号记录。例如 `examples/base` 和 `examples/swap` 的 U2 换型可查两版第 39 行，换脚可查第 33、34 行。JSON 网表不提供 PCB 行号。

## 核验

```sh
python3 -B -m unittest discover -s tests -p test_loader.py -v
```

必测样例由测试代码在临时目录独立生成。可选测试在本机的 `.private/easyeda-eprj3-format-main/example/eprj3-example` 下查找官方示例，核对 12 个元件和 24 个引脚。未放置该样例时只跳过此项。仓库不附带官方工程。

格式依据见 [EasyEDA Pro 文件夹化工程示例](https://github.com/easyeda/easyeda-eprj3-format)、[官方结构说明](https://github.com/easyeda/easyeda-eprj3-skill/blob/main/docs/format-reference.md) 和[官方原理图网表导出脚本](https://github.com/easyeda/easyeda-eprj3-skill/blob/main/scripts/eda.js)。
