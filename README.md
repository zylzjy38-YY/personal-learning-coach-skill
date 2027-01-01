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

### 一次检查两份技能目录

提交技能改动前，用 Python 3.9 及以上版本运行 `python evals/check_skill_package.py`。命令一次检查两个目录的相对路径、文件字节、三个教练的入口和界面元数据文件是否齐全，以及入口中形如 `[名称](references/file.md)` 的本地链接是否指向已有文件。检查只读，遇到差异会列出路径并返回非零退出码。它不读取个人学习进度，也不调用模型。

可用 `python evals/test_check_skill_package.py` 运行离线回归测试。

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

### 运行离线回归测试

在仓库根目录运行 `python -B evals/run_parallel_tests.py`。普通测试和 PowerShell 对照同时运行，任一组失败都会让整个命令返回非零。想逐项调试或限制内存时，运行 `python -B -m unittest discover -s evals -v` 串行执行同一套测试。

对照测试在独立进程中按调用目录和 `PATH` 查找一次 `pwsh`，找到后用同一个 PowerShell 7 进程核对仓库样例和阈值失败。WSL 同时检查最多四个目录，仍按原顺序选择首个可执行文件。缺少 `pwsh` 时，两种入口都会明确跳过该项。离线回归只检查工具行为，真实路由准确率需要另行采集预测。

默认只启动一个对照进程。如果套件包含预测采集测试，它们会在对照结束后运行，降低内存峰值。`--reference-workers 2` 允许并行运行最多两组对照且不推迟采集测试。当前只有一项对照，无需加此参数。

### 评测数据

[`evals/trigger-cases.jsonl`](evals/trigger-cases.jsonl) 保存数学、编程语言、计算机专业课和不应触发四类期望结果，并使用成对案例检查 C 指针与链表、语言机制与算法主体、学习型批改与生产修复等边界。

### 用 Python 快速验证和评分

使用 Python 3.9 及以上版本的标准库即可。先检查数据，再用真实采集的预测文件评分。评分命令本身也会验证数据，无需在每次评分前再跑一次验证。

```powershell
python evals/score_triggers.py --validate-only
python evals/score_triggers.py --predictions-path predictions.jsonl --minimum-accuracy 0.95
```

#### 一次比较多份预测

同一组用例有多份预测时，把文件依次列在同一个 `--predictions-path` 后。只启动一次进程并校验一次用例，按输入顺序逐份检查、评分和列出误判。

```powershell
python evals/score_triggers.py --predictions-path baseline.jsonl candidate.jsonl --minimum-accuracy 0.95
```

各文件分别执行阈值检查。任何一份未达标都返回 1，仍会评完其他文件。遇到格式、编号或读文件错误时立即停止并返回 2。单文件输出不变。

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

用 `python evals/test_collect_predictions.py` 离线测试，不需要模型凭据。

### 用 PowerShell 验证和评分

省略 `-CasesPath` 时使用仓库自带的用例。默认读取方式保留原有输入兼容性，读完文件即释放句柄，随后解析内容。

输入应为文件系统路径。需要检查每一行的记录类型时，在校验和评分两步都加上 `-StrictRecords`。该模式逐行读取，跳过空白行，接受单个对象或非空的单层对象数组，支持带 BOM 的 UTF-16。对象字段可以为 `null`。遇到 PowerShell 无法解析的 JSON、整行标量、整行 `null`、空数组或数组中的非对象成员，会报告文件名和实际行号。逐行解析期间文件保持打开，读完或报错时立即关闭。后续评分仍在内存中保留解析后的记录。

在 WSL 中，可用 `pwsh -NoProfile -File ./evals/run-trigger-evals.ps1 -ValidateOnly` 启动独立进程。脚本会先查找所需的 PowerShell 命令，减少对 Windows 挂载目录的扫描。已有会话中的调用仍按原方式查找命令。

先检查数据集结构。

```powershell
pwsh ./evals/run-trigger-evals.ps1 -StrictRecords -ValidateOnly
```

真实触发评测需要由目标 Codex 或模型对每个 prompt 产生 predictions JSONL：

```json
{"case_id":"prog-01","predicted_skill":"programming-language-learning-coach"}
{"case_id":"prog-09","predicted_skill":null}
```

然后评分：

```powershell
pwsh ./evals/run-trigger-evals.ps1 -StrictRecords -PredictionsPath ./predictions.jsonl -MinimumAccuracy 0.95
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
