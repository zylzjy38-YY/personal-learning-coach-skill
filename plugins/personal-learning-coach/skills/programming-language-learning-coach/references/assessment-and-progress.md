# 编程语言四层进度与证据档案

本文件是编程语言进度创建、读取、写入、归档、迁移和恢复的唯一权威来源。不得从本文件继续加载其他参考。目标是让每门语言的当前结论可快速恢复、可追溯到运行与独立证据，并保留失败、调试和修复过程。

## 目录

- [目录与语言代码](#目录与语言代码)
- [课程总索引](#课程总索引)
- [当前状态](#当前状态)
- [证据库](#证据库)
- [学习历史](#学习历史)
- [阶段归档](#阶段归档)
- [读取与写入顺序](#读取与写入顺序)
- [跨 Skill 弱关联](#跨-skill-弱关联)
- [复盘与持久化](#复盘与持久化)
- [正式考试与项目验收](#正式考试与项目验收)
- [旧记录无损迁移](#旧记录无损迁移)
- [一致性检查与不可写环境](#一致性检查与不可写环境)

## 目录与语言代码

进度属于具体学习项目，不写入 Skill 安装目录。统一使用：

```text
.learning/
├── index.md
└── programming/
    └── <language-slug>/
        ├── current.md
        ├── evidence/
        │   ├── 0001-0100.md
        │   ├── 0101-0200.md
        │   └── ...
        ├── history.md
        └── archive/
```

固定语言映射：

| 语言 | language-slug | 证据命名空间 |
| --- | --- | --- |
| C | `c` | `PROG-C` |
| Python | `python` | `PROG-PY` |
| C++ | `cpp` | `PROG-CPP` |
| Java | `java` | `PROG-JAVA` |
| Rust | `rust` | `PROG-RUST` |
| C# | `csharp` | `PROG-CSHARP` |
| JavaScript | `javascript` | `PROG-JS` |

每门语言独立定级、编号和归档。跨语言经历可以作为待复核前置线索，不能直接写成当前语言的掌握证据。

## 课程总索引

`.learning/index.md` 只登记课程，不保存详细学习内容。每个条目至少包含 `Course ID`、类别、语言、相对路径、当前阶段、当前单元和最后更新时间。更新编程条目时保留数学和计算机专业课条目。

```markdown
# Learning Index

## Active courses

- Course ID: PROG-C
  - Category: Programming
  - Subject: C
  - Path: programming/c/
  - Current stage: 1
  - Current unit: 函数与数组
  - Last updated: 2026-08-30
```

课程暂停或结束时可移入 `Inactive courses`，不得删除条目。只有课程阶段、单元、活跃状态或时间实质变化时才更新索引。

## 当前状态

`current.md` 是恢复入口，推荐控制在 1500 至 3000 字符，只保存当前有效状态和精确指针。超过 3000 字符时，把已结束内容移入历史或归档；阶段覆盖不得复制完整教学大纲，只保留能力名、当前状态和关键证据路径与编号。

```markdown
# Current Learning State

- Course ID: PROG-C
- Language / version:
- Route / IDE / toolchain:
- Course goal:
- Default interaction mode: coach
- Ordinary practice scoring: on | off
- Coach auto-next: on | off
- Current stage: 1 | 2 | 3 | 4 | 5 | 6
- Current unit:
- Last updated:
- Last history entry:
- Next evidence number: 0007
- Next evidence shard: evidence/0001-0100.md
- Next assessment number: 0002

## Stage summary
- Stage 1: passed | active | not_started — [assessment and archive pointer]

## Current coverage
- [capability]: not_started | introduced | practicing | independently_demonstrated | needs_review — [evidence path and ID or `none`]

## Current demonstrated abilities
- [capability] — Evidence: evidence/0001-0100.md#EV-PROG-C-0006

## Critical prerequisites
- [prerequisite]: verified | unknown | missing — Evidence: [path#ID or `none`]

## Active gaps and error patterns
- [gap]: [next check] — Evidence: evidence/0001-0100.md#EV-PROG-C-0005

## Current projects and artifacts
- [artifact and state] — Evidence: evidence/0001-0100.md#EV-PROG-C-0004

## Latest formal assessment
- Assessment: AS-PROG-C-0001
- Evidence: evidence/0001-0100.md#EV-PROG-C-0006
- Decision:

## Next task
- [one complete cross-session recovery task or assessment state]

## Files
- Evidence shards: evidence/
- History: history.md
- Archive: archive/
```

这两项是唯一允许长期保存的普通练习行为偏好；字段缺失时均按 `on`。只有学习者明确要求改变“后续默认”时才更新，当前几题或当前会话的临时覆盖不得持久化。偏好变更只直接更新 `current.md`，不分配证据编号，不写历史、归档或总索引。不得增加题量、阶段题数、学习时长、截止日期、疲劳或专注度字段；题量始终由当前任务粒度动态判断。

每项“已掌握、能独立实现、能独立调试、项目已通过、已稳定迁移”等肯定性结论必须引用至少一条有效 `EV-...`。不能用 AI 生成的代码、用户自评、只成功运行一次或无来源旧结论替代证据。

## 证据库

`evidence/` 保存可支持或限制学习结论的原子证据，每个分片固定容纳 100 个编号：`0001-0100.md`、`0101-0200.md`、`0201-0300.md`，依此类推。编号格式为 `EV-<命名空间>-NNNN`，如 `EV-PROG-C-0006`；正式考核编号为 `AS-<命名空间>-NNNN`。编号按语言独立递增、永不复用。

优先从 `current.md` 的 next counter 计算唯一分片：编号 1 至 100 写入 `evidence/0001-0100.md`，101 至 200 写入 `evidence/0101-0200.md`。写入前只打开目标分片并确认标题未占用；冲突时使用下一个空闲编号并同步更新 counter。所有活动引用都同时保存稳定的 `path#ID`，不得只写编号后再依赖全库搜索。

```markdown
## EV-PROG-C-0006

- Date:
- Task:
- Mode: coach | scribe | answer-only | exam
- Conditions: [限时、资料、联网、IDE、编译器、运行时和独立性]
- Assessment: AS-PROG-C-0001 | none
- Artifact: [源码、测试、输出、调用栈、提交文件或 `conversation-only`]
- Hint level: 0-6 | not_applicable

### User contribution
- [用户实际完成的需求判断、设计、代码、调试、测试或维护]

### Assistant contribution
- [AI 讲解、提示、代写、代改、代跑、代测或工具复核]

### Result
- [实际编译、运行、测试及边界结果]

### Supports
- [本证据足以支持的最小能力结论]

### Does not prove
- [本证据不能支持的更强结论]

- Status: active | resolved | superseded | legacy-claim
- Resolved by: evidence/NNNN-NNNN.md#EV-... | none
```

`coach` 只记录用户独立部分；`scribe` 分开双方贡献，AI 录入、修改、运行和测试不算用户实现或调试能力；`answer-only` 通常只进历史，确需建证据时只能支持“已经讲解”；`exam` 仅在隔离规则未破坏且提交实际运行验证时产生正式强证据。

失败证据不得删除。缺口修复后把原证据状态改为 `resolved` 并填写新证据编号，同时在历史追加修复事件。记录本身有误时标为 `superseded` 并指向更正证据。

## 学习历史

`history.md` 按时间追加事件，回答“发生了什么”，不承担当前状态或完整证据职责：

```markdown
## 2026-08-30-01

- Date:
- Activity: lesson | practice | debugging | project | assessment | remediation | migration | archive
- Interaction mode:
- Stage and unit:
- New evidence: evidence/NNNN-NNNN.md#EV-... | none
- Assessment: AS-... | none
- State changes:
- Resolved gaps:
- Remaining gaps:
- Archive created: archive/... | none
- Next task:
```

历史只追加。纠正旧结论时追加新事件并引用相关证据，不删除失败、旧评分、旧故障、旧项目状态或旧决定。

## 阶段归档

阶段结束后创建 `archive/stage-<n>-closed-YYYY-MM-DD.md`，保存阶段能力范围、正式考试或项目验收、构建与运行条件、代表性代码和测试、当时错误、补弱与复测、代表性证据路径与编号、最终结论和保持性风险。长题目、旧项目快照、诊断材料和迁移快照也放入 `archive/`；核心证据仍留在原编号分片，事件索引仍留在 `history.md`。

`current.md` 只保留通过日期、考核编号和归档路径。平时不得默认读取归档；只在故障复现、证据冲突、阶段审计、旧评分或项目争议时定向打开。

## 读取与写入顺序

新对话或跨会话恢复按以下顺序：

1. 读取 `.learning/index.md`，确定唯一语言目录；语言不明确时只问一个必要问题。
2. 读取对应 `current.md`；同一连续会话已读且未外部变化时不重读。
3. 只打开当前状态或任务给出的证据分片，再按精确编号读取对应条目。
4. 仅在冲突、审计、复盘或证据重建时定向读取 `history.md` 或 `archive/`。

不得为分配编号或恢复课程而遍历全部证据分片，或默认整份读取不断增长的历史与归档。

发生实质状态变化时，尽量在一次补丁中按顺序完成：新增或更新目标证据分片 → 追加历史并写入 `path#ID` → 更新当前状态及 counters → 更新索引。后一步失败时保留已写证据和历史，用它们重建当前状态；不得让 `current.md` 引用尚未存在的证据。

普通追问、局部澄清、用户只说“懂了”、同一任务继续、格式调整、简单工具复核和没有改变判断的作答不得写入。`Next task` 是跨会话恢复点，不是逐步日志。

## 跨 Skill 弱关联

同一任务只有一个主 Skill；主 Skill 独占教学、阶段判断、正式证据、缺口和复测。其他 Skill 不复制来源课程的 `EV-...`，不据此改变阶段或写成掌握。默认不记录弱关联；确能减少重复教学或帮助后续诊断时，只在现有 `current.md` 或 `history.md` 的相关条目中附一条标为 `context-only` 的来源路径与证据指针，不新增字段、证据或全局关联文件。以后由本语言独立验证相应能力时，再建立自己的正式证据。

## 复盘与持久化

完整复盘只在当前对话展示，不得写入 `.learning/index.md`、`current.md`、`history.md`、`evidence/` 或 `archive/`；“进行了一次复盘”不是历史事件或掌握证据，也不得为它分配 `EV-...`。若复盘确认了新的独立证据、持续性缺口、旧缺口解决或阶段结论变化，只按原协议记录这些最小事实与证据一次，不复制复盘文字或已有信息。用户临时说明的可用时间、疲劳、情绪、动机或临近考试状态不得因复盘进入长期记录。

## 正式考试与项目验收

发卷或验收前分配 `AS-...`，在 `current.md` 保存范围、环境、资料、等待交卷状态，在历史追加开始事件。明确交卷后统一编译、运行、测试和评分，为整体结论及核心能力创建相应 `EV-...`，再更新阶段决定。阶段关闭时把完整任务、提交、构建配置、测试、评分、补弱和复测整理进归档；未完成、中止或隔离规则被破坏的考核不得形成通过证据。

## 旧记录无损迁移

发现旧的 `programming-language-<slug>-progress.md`、对应 history、单文件 `evidence.md`、单一总进度文件或其他旧结构时：

1. 先识别语言归属；多语言内容必须拆分，无法判断时标记待确认。
2. 保留原文件不动，并在相应语言 `archive/legacy/` 创建带时间戳的完整备份；迁移后不再修改旧文件。
3. 从最新有效信息建立 `current.md`，但不把旧结论自动当成证据。
4. 只有能定位真实独立代码、调试、测试、项目、正式考试或复测来源的结论才创建正常 `EV-...`，并按编号写入对应分片。
5. 只有“用户说会了”的结论标为 `unknown`；来源不明的旧结论可建 `legacy-claim`，并明确不能证明独立实现、调试或项目能力。
6. 把旧失败、评分、提示、故障、项目、补弱、复测和旧 `Next task` 写入迁移历史或归档，不得删除。
7. 核对语言、阶段、未解决缺口、项目、考试、下一任务、证据引用和 next counters 后，才在索引中启用新目录。

迁移不得覆盖、移动或删除旧文件，不得为了填满新模板而伪造日期、任务、贡献、环境、代码、输出、提示、结果或证据编号。

## 一致性检查与不可写环境

每次结构性写入或迁移后检查：索引路径存在；`current.md` 不超过 3000 字符或已有压缩说明；每个肯定性能力和项目结论引用现有分片中的非 `legacy-claim` 证据；编号位于正确的百条分片且全课程唯一；`Resolved by` 同时给出有效路径与编号；next counters 和 next shard 正确；历史引用和归档路径存在；语言无混写；声称运行或通过的证据具有真实环境结果。

平台不能持久写入时，输出可复制的 `index.md` 更新、语言四层文件内容和明确路径，并说明尚未保存。此结构只管理本地学习记录，不声称解决跨设备同步。
