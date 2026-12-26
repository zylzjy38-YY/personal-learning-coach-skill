# Personal Learning Coach

一个 Skills-only Codex 插件，内含三个面向长期系统学习的中文 Agent Skills，分别覆盖数学、编程语言和计算机专业课。它们强调严格判断、循序推进、真实验证和可续接的学习记录，不以学习时长或主观自评代替掌握证据，并支持 `coach`、`scribe`、`answer-only`、`exam` 四种交互模式。

## 包含的 Skills

| Skill | 适用范围 | 显式调用 |
| --- | --- | --- |
| 数学学习教练 | 高等数学、线性代数、概率统计、离散数学 | `$personal-learning-coach:mathematics-learning-coach` |
| 编程语言学习教练 | C、Python、C++、Java、Rust、C#、JavaScript | `$personal-learning-coach:programming-language-learning-coach` |
| 计算机专业课学习教练 | 数据结构、计算机组成原理、操作系统、计算机网络、数据库、408 综合复习 | `$personal-learning-coach:computer-science-learning-coach` |

三个 Skill 各自维护课程阶段、练习协议、阶段测试和证据化进度记录，边界清晰：

- 数学 Skill 处理定义、推导、证明、计算和数学考试复习。
- 编程语言 Skill 处理语法、运行机制、代码批改、调试和工程实践。
- 计算机专业课 Skill 处理数据结构与计算机系统课程，并提供自然的网络安全迁移路线。

## 仓库结构

```text
.agents/plugins/marketplace.json
plugins/personal-learning-coach/
|-- .codex-plugin/plugin.json
`-- skills/
    |-- mathematics-learning-coach/
    |-- programming-language-learning-coach/
    `-- computer-science-learning-coach/
skills/
|-- mathematics-learning-coach/
|-- programming-language-learning-coach/
`-- computer-science-learning-coach/
```

`plugins/personal-learning-coach/` 是 Codex marketplace 实际安装的插件根目录。仓库根目录的 `skills/` 保留原有公开路径兼容性；两处 Skill 必须逐文件一致，不能分别维护或削弱教学规则。`SKILL.md` 包含名称、触发范围和核心指令，`references/` 保存按需读取的详细教学协议，`agents/openai.yaml` 提供界面元数据。

## 安装到 Codex

需要已支持 `codex plugin` 的 Codex CLI。先添加本仓库的 Git marketplace，再安装插件：

```shell
codex plugin marketplace add zylzjy38-YY/personal-learning-coach-skill --ref main
codex plugin add personal-learning-coach@personal-learning-coach
```

安装或重装后请新建对话，使 Codex 重新发现插件中的 Skills。不要同时保留这些 Skill 的旧独立安装副本，否则隐式触发时可能出现重复候选。

### 更新

刷新 Git marketplace 快照，然后重装插件：

```shell
codex plugin marketplace upgrade personal-learning-coach
codex plugin add personal-learning-coach@personal-learning-coach
```

更新后请在新对话中使用。插件升级不会迁移、覆盖或删除学习项目中的 `.learning` 数据。

### 卸载

先卸载插件：

```shell
codex plugin remove personal-learning-coach@personal-learning-coach
```

如以后不再使用这个仓库提供的 marketplace，可继续移除 marketplace：

```shell
codex plugin marketplace remove personal-learning-coach
```

卸载插件或 marketplace 都不会删除项目中的 `.learning` 目录、Junction 或进度文件。

## 使用示例

```text
使用 $personal-learning-coach:mathematics-learning-coach，先恢复我的高等数学进度，再继续当前课程。
```

```text
使用 $personal-learning-coach:programming-language-learning-coach，带我从零系统学习 C 语言。
```

```text
使用 $personal-learning-coach:computer-science-learning-coach，为我建立数据结构与 408 的学习路线。
```

Skill 也可以在请求与其 `description` 匹配时被隐式调用。显式调用更适合第一次使用或需要明确指定教学教练的场景。

## 触发评测

[`evals/trigger-cases.jsonl`](evals/trigger-cases.jsonl) 保存数学、编程语言、计算机专业课和不应触发四类期望结果，并使用成对案例检查 C 指针与链表、语言机制与算法主体、学习型批改与生产修复等边界。

### 用 Python 快速验证和评分

使用 Python 3.9 及以上版本的标准库即可。先检查数据，再用真实采集的预测文件评分。评分命令本身也会验证数据，无需在每次评分前再跑一次验证。

```powershell
python evals/score_triggers.py --validate-only
python evals/score_triggers.py --predictions-path predictions.jsonl --minimum-accuracy 0.95
```

输入为 UTF-8 JSONL，可带 BOM。用例需要 `case_id`、`prompt`、`category`、`expected_skill`，预测需要 `case_id` 和 `predicted_skill`。编号使用非空可打印 ASCII 字符串，匹配时忽略大小写。类别按原文计数。空白、`null`、`none` 和 `<none>` 都表示不触发。每个编号必须恰好有一条预测。

默认准确率门槛为 100%。退出码 0 表示当前模式通过，1 表示未达到门槛，2 表示参数或数据错误。`--validate-only` 只检查用例。可用 `python evals/test_score_triggers.py` 运行离线测试，安装了 PowerShell 7 时还会对照两个入口的结果。

### 可选的分批预测采集

如果已有可信的目标模型适配器，可以把同一组用例分批交给它。下面的 `my_adapter.py` 是占位文件名，需要换成你自己的适配器。先用默认的单进程核对模型和配额，再按需提高并发。

```powershell
python evals/collect_predictions.py --output predictions.jsonl --jobs 6 --timeout 300 -- python my_adapter.py
python evals/score_triggers.py --predictions-path predictions.jsonl --minimum-accuracy 0.95
```

- 每个进程接收一批 UTF-8 JSONL。从标准输入逐行读取 `{"case_id":"随机编号","prompt":"用例内容"}`，每条用例用独立的模型上下文。将对应的 `{"case_id":"同一随机编号","predicted_skill":null}` 写到标准输出，用实际选择的技能名或 `null` 填写。诊断只写标准错误。
- 采集器只发送随机编号和提示词，按原顺序还原用例编号。适配器在本机以当前用户权限运行，必须可信，不应读取期望答案。不要把凭据写进命令行或输出文件。
- `--jobs` 范围 1 到 8，默认 1。每批启动一个进程。并发可能增加峰值内存、限流和重复请求费用。默认每批超时 300 秒，只终止直接启动的进程。适配器需自行处理下游请求超时、子进程和配额。
- 输出必须是已有目录中的新文件，所在文件系统要支持硬链接。所有批次均通过完整性检查后才发布结果，已有文件不会被覆盖。任一批次失败时其他批次仍可能运行到结束。
- 两个本机任务可能同时写同一文件时，在两边都加 `--claim-output`。先取得占用的任务执行采集并发布，另一方在调用适配器前报错退出。默认仍只在发布时原子防覆盖。保持父目录稳定。进程退出即释放占用，失败后可以重试。
- Windows 使用同目录的 `.collect-<输出名>.lock`，保留这种锁名并拒绝设备名、尾点、尾空格和文件名中的冒号。锁名会多 14 个字符，文件名过长会在采集前报错。已有锁文件不会被清理。Linux 以父目录的设备号、inode 和文件名字节在同一网络命名空间绑定抽象套接字，不监听网络。大小写不敏感挂载也要使用相同拼写。其他平台不支持此选项。
- 该选项不协调 Windows 与 WSL、不同主机或未使用该选项的任务。停止采集器不能保证停止适配器后代或撤回已发出的请求。

用 `python -B -m unittest discover -s evals` 运行全部离线回归。

### 用 PowerShell 验证和评分

原入口继续支持 PowerShell 用户和需要读取带 BOM 的 UTF-16 数据的场景。先检查数据集结构。

```powershell
pwsh ./evals/run-trigger-evals.ps1 -ValidateOnly
```

真实触发评测需要由目标 Codex 或模型对每个 prompt 产生 predictions JSONL：

```json
{"case_id":"prog-01","predicted_skill":"programming-language-learning-coach"}
{"case_id":"prog-09","predicted_skill":null}
```

然后评分：

```powershell
pwsh ./evals/run-trigger-evals.ps1 -PredictionsPath ./predictions.jsonl -MinimumAccuracy 0.95
```

`-ValidateOnly` 只能证明数据集格式正确，不能证明模型路由正确。OpenAI 提供通用 [Evals API](https://developers.openai.com/api/reference/java/resources/evals/methods/create) 来运行模型评测，但当前官方 Skills API 文档没有给出直接返回 Codex 本地 Skill 触发选择的专用评测端点；因此必须从实际目标环境采集选择结果，不能用期望标签替代预测。

## 进度与数据

插件只包含教学与进度协议，不包含个人学习记录，也不包含任何私有进度仓库。实际进度由使用者在自己的学习项目中保存，不应提交到本仓库。

长期记录统一放在学习项目的 `.learning/` 中：

```text
.learning/
|-- index.md
|-- mathematics/<course>/
|-- programming/<language>/
`-- computer-science/<subject>/
```

每门课程目录使用 `current.md`、分片式 `evidence/`、`history.md` 和 `archive/` 四层结构。`current.md` 推荐保持在 1500～3000 字符；证据按每 100 条一个文件分片，并用稳定的 `path#ID` 精确引用。肯定性掌握结论必须引用证据，证据需区分学习者与 AI 的贡献；已解决的失败保留原记录并由后续证据关闭。该结构减少长期恢复时的上下文占用，但不提供跨设备同步。

学习项目可以把自身 `.learning` 建成普通目录，也可以用 Junction 或符号链接连接到用户自行管理的进度位置。Skill 始终从当前项目规则和当前项目的 `.learning` 入口恢复；插件不会创建、修改或迁移这些链接。

## 兼容性说明

本仓库是可通过 Codex Git marketplace 安装的 Skills-only 插件，不包含 MCP server、App 或 Hook。它不等于已发布到 OpenAI 官方插件目录；安装来源仍是本 GitHub 仓库。

## 许可证

[MIT License](LICENSE)
