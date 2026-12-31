# CSV 审批表

独立审批人可以只写一张 UTF-8 CSV 小表，批准明确的换脚、改接、清空网络和器件属性变化。审批人按旧板位号填表。工具只用旧板和表格编译预期值、换脚配对及同网引脚对增减数。

表头必须严格写成下面五列。

```csv
kind,ref,pin,before,after
```

`net` 表示引脚网络变化。每个引脚一行，`pin` 写引脚编号。`after` 留空表示清空网络。互换两根引脚时写两行。

```csv
kind,ref,pin,before,after
net,U2,1,SDA,SCL
net,U2,2,SCL,SDA
```

`device`、`value` 和 `footprint` 表示器件型号、参数和封装变化。[选料字段](bom.md)另用 `manufacturer`、`manufacturer_part`、`supplier`、`supplier_part`、`add_into_bom`。器件属性的 `pin` 必须留空。一个属性一行，批准供应商料号变更不会同时批准厂家料号变更。

```csv
device,U2,,TS-06A,TS-06B
value,R1,,4.7k,10k
footprint,C1,,C0603,C0805
```

在仓库根目录运行以下命令。示例返回 1，两个换脚均符合，另有一处未批准的 U2 换型。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --intent examples/swap-plan.csv --details --json build/csv-intent.json
```

## 同时重编号怎么办

例如已批准 `value,R1,,4.7k,10k`，新版将 R1 重编号为 R11。核对时，若 R11 保留原器件的唯一 ID，工具会在 R11 上寻找这项变更。新版只参与定位与实测，不会改变批准的 10k。若实际改成 15k，会同时列出计划外的 15k 与未执行的 10k。

两侧都没有 ID 时仅同位号可匹配。若 ID 变化或仅一侧有 ID，同位号的新值也不能继承审批。删除器件后让另一器件使用原位号，也不会转移审批。CSV 的物理行号保存在已匹配的 `issues[].plan_source` 和未执行的 `intent.missing[].plan_source` 中。用 `--details` 可直接看表格位置。

CSV 只适合逐项写清楚的变化。整网改名、无法逐脚确认的多数重叠网络和涉及新增或删除引脚的变化会被拒绝，需改用 [JSON 清单](intent.md)。`before` 必须与旧板实际值完全一致，不能使用通配符或首尾空白。文件支持 UTF-8 BOM。CSV 不绑定工程摘要，JSON 清单仍逐字核对两侧位号并可绑定版本。
