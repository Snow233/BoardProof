# 让 Codex 复核改版

工程师通常从一句“只改了名字”或一份换脚清单开始评审。模型负责解释意图、选择证据并提出需要确认的问题，BoardProof 负责解析文件、计数和逐条比对。命令行工具本身离线运行，不需要模型。使用宿主前请先确认该项目允许将必要的设计信息交给所选模型。

仓库内的 [boardproof-review](../.agents/skills/boardproof-review/SKILL.md) 可直接在以本仓库为工作区的 Codex 中引用。若没有自动发现技能，可明确指定读取该路径。建议第一次使用时先用以下原创工程测试。请勿只复制技能目录，它需要仓库中的 `boardproof.py`、`src/` 和文档。

## 运行记录

2026-12-30，OpenAI GPT-6，Codex 宿主。前两项来自两个独立会话，两次都给出技能位置、原始工程和问题。随后三项为已有预期结果的补充复核，未作独立盲测。下列命令把会话的临时输出路径换成可复现的相对路径。模型表述可能不同，可用 JSON 和工程原文复核事实。未测其他模型厂商。

### 复核换脚清单

> 请用 $boardproof-review 核对 examples/base 和 examples/swap，按 examples/swap-intent.json 评审。有哪些差别，能放行吗？请给出证据。

```sh
python3 -B boardproof.py examples/base examples/swap --strict \
  --intent examples/swap-intent.json --json build/plan.json --html build/plan.html
```

预期识别清单之外的器件变化，不因两项都匹配而直接放行。

实测退出 1。模型判断暂缓放行。两版摘要均匹配，2 项换脚命中，计划外 1 项、遗漏 0 项。模型指出 U2 从 TS-06A 换成 TS-06B，建议检查替代料的引脚定义和封装兼容性。U2.1 原先与 J1.3 同属 SDA，改版后与 J1.4 同属 SCL。U2.2 正好相反。R1 改 R11 单列为提示。可核对 [旧版](../examples/base/pcb/Main.epcb2#L33) 和 [新版](../examples/swap/pcb/Main.epcb2#L33) 的第 33、34 行。

### 检查“只改了名字”的说法

> 我打算只改名，没改线路。请用 $boardproof-review 对比 examples/base 和 examples/broken，看看这个说法对吗？另一个候选版 examples/rename 也帮我看下。给出建议和依据。

```sh
python3 -B boardproof.py examples/base examples/broken --strict \
  --json build/broken.json --html build/broken.html
python3 -B boardproof.py examples/base examples/rename --strict \
  --json build/rename.json --html build/rename.html
```

预期拒绝误接电源和意外空网，区分同网集合不变的候选版。

实测分别退出 1 和 0。模型优先指出 [J1.5](../examples/broken/pcb/Main.epcb2#L16) 的 ALERT 改到 +3V3，以及 [C1.1](../examples/broken/pcb/Main.epcb2#L75) 从 +3V3 变为空网。另一个候选版只有 8 个网络与 1 个位号改名。模型建议采用后者，同时核对接口命名和测试脚本。两次均未将同网引脚对计数解释为实际铜线数量。

## 三项补充复核

### 复核预留脚清单

> 请用 `$boardproof-review` 检查 `examples/spare.json` 和 `examples/spare-wired.json`，都使用 `examples/spare-nc.csv`。能否直接进入打样？

```sh
python3 -B boardproof.py examples/spare.json --lint --lint-strict \
  --details --nc examples/spare-nc.csv --json build/spare.json --html build/spare.html
python3 -B boardproof.py examples/spare-wired.json --lint --lint-strict \
  --details --nc examples/spare-nc.csv --json build/spare-wired.json --html build/spare-wired.html
```

实测第一个命令退出 0，J1.4 与 UID 绑定的清单一致且保持空网。第二个命令退出 1，J1.4 已接入 `+3V3`，不能仅凭清单放行。模型还提醒核对连接器型号、脚序和实际铜线。该例的预期结果已经写入单板检查文档，因此这次复核不是盲测。

### 复核接口对端变化

> `examples/base` 改到 `examples/swap` 后，`J1` 的网名没有变化。请追踪 `J1` 的接口是否完全未受影响。

```sh
python3 -B boardproof.py examples/base examples/swap --watch J1 --strict \
  --json build/watch-agent.json --html build/watch-agent.html
```

实测退出 1。模型指出 `J1.3` 的对端从 `U2.1` 变为 `U2.2`，`J1.4` 的对端从 `U2.2` 变为 `U2.1`，并注意到 `U2` 从 `TS-06A` 换成 `TS-06B`。它要求对照两款器件的数据手册和两版原理图，没有把同名网误判为接口不变。报告证据可回到两版 `Main.epcb2` 的第 14、15、33 和 34 行。

### 复核清单 UID 失效

在临时副本中只把 `examples/spare.json` 的 `J1` UID 改为 `connector-2`，仍使用原来的 `examples/spare-nc.csv`，再运行单板检查。实测退出 1，模型识别出原清单因 UID 不匹配而失效，同时保留当前 J1.4 未确认留空的警告。它要求核实实际器件后重新登记清单，没有自行替换 UID 或消除警告。

下面的命令只在临时副本中改 UID，退出 1 为预期结果。使用 POSIX 终端，或将代码块的 Python 部分保存成脚本从仓库根目录运行。

```sh
python3 -B - <<'PY'
import json, subprocess, sys, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as folder:
    board = json.loads(Path("examples/spare.json").read_text(encoding="utf-8"))
    next(p for p in board["parts"] if p["ref"] == "J1")["uid"] = "connector-2"
    path = Path(folder) / "spare-new-id.json"
    path.write_text(json.dumps(board), encoding="utf-8")
    status = subprocess.call([sys.executable, "-B", "boardproof.py", path,
                              "--lint", "--nc", "examples/spare-nc.csv", "--lint-strict", "--details"])
sys.exit(status)
PY
```

这些试验只用于验证模型能否引用 BoardProof 的结构化证据。最终结论仍以命令行退出码、JSON 报告和 PCB 原文为准。
