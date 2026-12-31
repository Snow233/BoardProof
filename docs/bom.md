# BOM 影响摘要

同一型号可能有不同的订货后缀。两版比较会逐项检查型号、参数、封装和下列选料字段。即使 PCB 上的显示名称完全一样，单独改动厂家料号也会标成待核。开启 `--strict` 时返回 1。只看引脚的 `--sync` 不核对物料。

| 工程属性 | 规范化 JSON、审批表和变更类型 | 含义 |
| --- | --- | --- |
| `Manufacturer` | `manufacturer` | 制造商 |
| `Manufacturer Part` | `manufacturer_part` | 厂家料号 |
| `Supplier` | `supplier` | 供应商 |
| `Supplier Part` | `supplier_part` | 供应商料号 |
| `Add into BOM` | `add_into_bom` | 是否收入 BOM 的原始标记 |

在 PCB 中优先读取器件实例的属性。若实例没有该字段，才取引用器件库的 `DEVICE` 文档里 `META.attributes` 的值。继承默认值时，证据会指向引用和库记录。手动清空会覆盖库默认值。未读到值或字段为空都显示「未填写」。原理图网表读取 `props` 中提供的值。请尽量比较同一导出流程的版本，重新导出时也可能丢失属性。

值按去掉首尾空白后的文本比较，保留大小写和字符串中的前导零。BOM 标记如为布尔值，转成 `true` 或 `false`，不把 `yes`、`1` 和 `true` 自动视为相同。料号请使用字符串。没有独立显示名称时，型号也可能来自厂家料号，这两个字段可同时列为待核，物料汇总只计一件。

## 显示型号相同也能发现选料变化

双击根目录 `index.html`，选[第 11 例](BoardProof.html#case-11)。也可在工作台的「两版比较」里点「试用料号示例」再生成报告。命令行复现如下。

```sh
python3 -B boardproof.py examples/order-a.epcb2 examples/order-b.epcb2 \
  --intent examples/order-plan.csv --bom --details --html build/order.html
```

预期退出 1，显示「清单不符」。显示型号均为 TS-06A，封装、参数和 37 个引脚声明未变。这张[审批表](../examples/order-plan.csv#L2)只允许修改供应商料号。

| 核对项 | [旧版 PCB](../examples/order-a.epcb2#L39) | [新版 PCB](../examples/order-b.epcb2#L39) | 结论 |
| --- | --- | --- | --- |
| 厂家料号，第 43 行 | TS-06A-R1 | TS-06A-R2 | 计划外，需要核实实际订货后缀和替代料审批 |
| 供应商料号，第 44 行 | ORD-001 | ORD-002 | 符合清单第 2 行 |

点「BOM 影响」，两项变化都属于 U2，汇总仅计一件。选改版后，在「全板查找」中搜 `ORD-002`，可以定位 U2。示例厂商和料号均为虚构。

## 阅读汇总

加上 `--bom` 后，JSON 报告中的 `bom` 包含以下记录。

- `before_groups` 和 `after_groups` 是两版的物料组。组键由 `device`、`value`、`footprint` 及非空的选料字段组成，每组带有数量和位号。
- `changes` 逐件列出已匹配器件的属性变化。每行包含变更字段和前后完整组键。即使两件互换料号后各组总数没变，仍会保留两行。
- `added`、`removed` 是没有匹配实体的整件增删。`group_deltas` 汇总每个物料组的数量变化，方便核对采购和装配清单。

数量指设计中出现的器件数，包含标记为不加入 BOM 的实例。这里只检查标记有没有变化。贴装数量、实际订货清单请在 EDA 导出后另行核对。兼容性仍需查阅手册及封装图。

一个器件只改位号时，`changes`、`added`、`removed` 和 `group_deltas` 都为空。把 `TS-06A` 换成 `TS-06B` 时，会同时看到一行 `changes`，以及旧物料组数量减一、新物料组数量加一的两行 `group_deltas`。
