# CSV 审批表

独立审批人可以只写一张 UTF-8 CSV 小表，批准明确的换脚、改接、清空网络和器件属性变化。工具只根据改版前的板生成清单，不读取改版后的工程。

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

`device`、`value` 和 `footprint` 表示器件属性变化。这三类的 `pin` 必须留空。

```csv
device,U2,,TS-06A,TS-06B
value,R1,,4.7k,10k
footprint,C1,,C0603,C0805
```

命令行接入后可用下面的命令生成未绑定清单。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --intent examples/swap-plan.csv --json build/csv-intent.json
```

CSV 只适合逐项写清楚的变化。整网改名、无法逐脚确认的多数重叠网络和涉及新增或删除引脚的变化会被拒绝，需改用 JSON 清单。`before` 必须与旧板实际值完全一致，不能使用通配符或首尾空白。文件支持 UTF-8 BOM。
