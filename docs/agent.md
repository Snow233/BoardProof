# 让 Codex 复核改版

工程师通常从一句“只改了名字”或一份换脚清单开始评审。模型负责解释意图、选择证据并提出需要确认的问题，BoardProof 负责解析文件、计数和逐条比对。命令行工具本身离线运行，不需要模型。使用宿主前请先确认该项目允许将必要的设计信息交给所选模型。

仓库内的 [boardproof-review](../.agents/skills/boardproof-review/SKILL.md) 可直接在以本仓库为工作区的 Codex 中引用。若没有自动发现技能，可明确指定读取该路径。建议第一次使用时先用以下原创工程测试。请勿只复制技能目录，它需要仓库中的 `boardproof.py`、`src/` 和文档。

## 运行记录

2026-12-30，OpenAI GPT-6，Codex 宿主，两个独立会话。两次都给出技能位置、原始工程和问题。下列命令把会话的临时输出路径换成可复现的相对路径。模型表述可能不同，可用 JSON 和工程原文复核事实。未测其他模型厂商。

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
