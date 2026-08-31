# 计算机专业课四层进度与证据档案

本文件是计算机课程进度创建、读取、写入、归档、迁移和恢复的唯一权威来源。不得从本文件继续加载其他参考。目标是让各科当前结论可快速恢复、可追溯到独立证据，并保留失败、实践和修复过程。

## 目录

- [目录与课程代码](#目录与课程代码)
- [课程总索引](#课程总索引)
- [当前状态](#当前状态)
- [证据库](#证据库)
- [学习历史](#学习历史)
- [阶段归档](#阶段归档)
- [读取与写入顺序](#读取与写入顺序)
- [跨 Skill 弱关联](#跨-skill-弱关联)
- [复盘与持久化](#复盘与持久化)
- [正式考试与 408](#正式考试与-408)
- [旧记录无损迁移](#旧记录无损迁移)
- [一致性检查与不可写环境](#一致性检查与不可写环境)

## 目录与课程代码

进度属于具体学习项目，不写入 Skill 安装目录。统一使用：

```text
.learning/
├── index.md
└── computer-science/
    └── <subject-slug>/
        ├── current.md
        ├── evidence/
        │   ├── 0001-0100.md
        │   ├── 0101-0200.md
        │   └── ...
        ├── history.md
        └── archive/
```

固定课程映射：

| 课程 | subject-slug | 证据命名空间 |
| --- | --- | --- |
| 计算机实用基础 | `computer-basics` | `CS-BASICS` |
| 数据结构与算法 | `data-structures` | `CS-DS` |
| 计算机组成原理 | `computer-organization` | `CS-CO` |
| 操作系统 | `operating-systems` | `CS-OS` |
| 计算机网络 | `computer-networks` | `CS-CN` |
| 数据库 | `databases` | `CS-DB` |
| 408 综合 | `408-integrated` | `CS-408` |

每科独立定级、编号和归档。数据库、实用基础与 408 不得混写；408 只引用四门组成科目的当前证据胶囊，不复制其历史。

## 课程总索引

`.learning/index.md` 只登记课程，不保存详细学习内容。每个条目至少包含 `Course ID`、类别、课程名、相对路径、当前阶段、当前单元和最后更新时间。更新专业课条目时保留数学和编程语言条目。

```markdown
# Learning Index

## Active courses

- Course ID: CS-DS
  - Category: Computer Science
  - Subject: 数据结构与算法
  - Path: computer-science/data-structures/
  - Current stage: 2
  - Current unit: 栈与队列
  - Last updated: 2026-08-30
```

课程暂停或结束时可移入 `Inactive courses`，不得删除条目。只有课程阶段、单元、活跃状态或时间实质变化时才更新索引。

## 当前状态

`current.md` 是恢复入口，推荐控制在 1500 至 3000 字符，只保存当前有效状态和精确指针。超过 3000 字符时，把已结束内容移入历史或归档；阶段覆盖不得复制完整教学大纲，只保留模块名、当前状态和关键证据路径与编号。

```markdown
# Current Learning State

- Course ID: CS-DS
- Subject: 数据结构与算法
- Goal / materials / target / environment:
- Default interaction mode: coach
- Ordinary practice scoring: on | off
- Coach auto-next: on | off
- Current primary stage: 1 | 2 | 3 | 4 | 5
- Current unit:
- Last updated:
- Last history entry:
- Next evidence number: 0019
- Next evidence shard: evidence/0001-0100.md
- Next assessment number: 0003

## Stage summary
- Stage 1: passed | active | not_started — [assessment and archive pointer]

## Current coverage
- [module]: not_started | learning | independently_demonstrated | needs_review | retention_gap — [evidence path and ID or `none`]

## Current demonstrated abilities
- [capability] — Evidence: evidence/0001-0100.md#EV-CS-DS-0018

## Critical prerequisites
- [prerequisite]: verified | unknown | missing — Evidence: [path#ID or `none`]

## Active gaps and error patterns
- [gap]: [next check] — Evidence: evidence/0001-0100.md#EV-CS-DS-0017

## Current practice evidence
- [code, experiment, packet capture, simulation or system observation] — Evidence: evidence/0001-0100.md#EV-CS-DS-0016

## Latest formal assessment
- Assessment: AS-CS-DS-0002
- Evidence: evidence/0001-0100.md#EV-CS-DS-0018
- Decision:

## Next task
- [one complete cross-session recovery task or assessment state]

## Files
- Evidence shards: evidence/
- History: history.md
- Archive: archive/
```

这两项是唯一允许长期保存的普通练习行为偏好；字段缺失时均按 `on`。只有学习者明确要求改变“后续默认”时才更新，当前几题或当前会话的临时覆盖不得持久化。偏好变更只直接更新 `current.md`，不分配证据编号，不写历史、归档或总索引。不得增加题量、阶段题数、学习时长、截止日期、疲劳或专注度字段；题量始终由当前任务粒度动态判断。

每项“已掌握、能独立完成、实践已验证、已稳定迁移”等肯定性结论必须引用至少一条有效 `EV-...`。不能用 AI 演示、用户自评、环境未执行的推测或无来源旧结论替代证据。

## 证据库

`evidence/` 保存可支持或限制学习结论的原子证据，每个分片固定容纳 100 个编号：`0001-0100.md`、`0101-0200.md`、`0201-0300.md`，依此类推。编号格式为 `EV-<命名空间>-NNNN`，如 `EV-CS-DS-0018`；正式考核编号为 `AS-<命名空间>-NNNN`。编号按课程独立递增、永不复用。

优先从 `current.md` 的 next counter 计算唯一分片：编号 1 至 100 写入 `evidence/0001-0100.md`，101 至 200 写入 `evidence/0101-0200.md`。写入前只打开目标分片并确认标题未占用；冲突时使用下一个空闲编号并同步更新 counter。所有活动引用都同时保存稳定的 `path#ID`，不得只写编号后再依赖全库搜索。

```markdown
## EV-CS-DS-0018

- Date:
- Task:
- Mode: coach | scribe | answer-only | exam
- Conditions: [限时、资料、环境、工具、独立性等]
- Assessment: AS-CS-DS-0002 | none
- Artifact: [代码、输出、抓包、截图、答卷或 `conversation-only`]
- Hint level: 0-6 | not_applicable

### User contribution
- [用户实际解释、推演、实现、预测、实验、诊断或验证的部分]

### Assistant contribution
- [AI 讲解、提示、代算、代跑、代记或工具复核的部分]

### Result
- [可观察结果与环境]

### Supports
- [本证据足以支持的最小能力或实践结论]

### Does not prove
- [本证据不能支持的更强结论]

- Status: active | resolved | superseded | legacy-claim
- Resolved by: evidence/NNNN-NNNN.md#EV-... | none
```

`coach` 只记录用户独立部分；`scribe` 分开双方贡献，AI 代算、代跑和代记不算用户实践能力；`answer-only` 通常只进历史，确需建证据时只能支持“已经讲解”；`exam` 仅在隔离规则未破坏且实践真实执行时产生正式强证据。

失败证据不得删除。缺口修复后把原证据状态改为 `resolved` 并填写新证据编号，同时在历史追加修复事件。记录本身有误时标为 `superseded` 并指向更正证据。

## 学习历史

`history.md` 按时间追加事件，回答“发生了什么”，不承担当前状态或完整证据职责：

```markdown
## 2026-08-30-01

- Date:
- Activity: lesson | practice | lab | assessment | remediation | migration | archive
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

历史只追加。纠正旧结论时追加新事件并引用相关证据，不删除失败、旧评分、旧实验或旧决定。

## 阶段归档

阶段结束后创建 `archive/stage-<n>-closed-YYYY-MM-DD.md`，保存阶段范围、正式考试与答卷位置、代表性代码或实验、当时错误、补弱与复测、代表性证据路径与编号、最终结论和保持性风险。长题目、旧试卷、抓包、实验材料和迁移快照也放入 `archive/`；核心证据仍留在原编号分片，事件索引仍留在 `history.md`。

`current.md` 只保留通过日期、考核编号和归档路径。平时不得默认读取归档；只在遗忘复现、证据冲突、阶段审计、旧评分或实践争议时定向打开。

## 读取与写入顺序

新对话或跨会话恢复按以下顺序：

1. 读取 `.learning/index.md`，确定唯一课程目录；课程不明确时只问一个必要问题。
2. 读取对应 `current.md`；同一连续会话已读且未外部变化时不重读。
3. 只打开当前状态或任务给出的证据分片，再按精确编号读取对应条目。
4. 仅在冲突、审计、复盘或证据重建时定向读取 `history.md` 或 `archive/`。

不得为分配编号或恢复课程而遍历全部证据分片，或默认整份读取不断增长的历史与归档。

发生实质状态变化时，尽量在一次补丁中按顺序完成：新增或更新目标证据分片 → 追加历史并写入 `path#ID` → 更新当前状态及 counters → 更新索引。后一步失败时保留已写证据和历史，用它们重建当前状态；不得让 `current.md` 引用尚未存在的证据。

普通追问、局部澄清、用户只说“懂了”、同一任务继续、格式调整、简单工具复核和没有改变判断的作答不得写入。`Next task` 是跨会话恢复点，不是逐步日志。

## 跨 Skill 弱关联

同一任务只有一个主 Skill；主 Skill 独占教学、阶段判断、正式证据、缺口和复测。其他 Skill 不复制来源课程的 `EV-...`，不据此改变阶段或写成掌握。默认不记录弱关联；确能减少重复教学或帮助后续诊断时，只在现有 `current.md` 或 `history.md` 的相关条目中附一条标为 `context-only` 的来源路径与证据指针，不新增字段、证据或全局关联文件。以后由本专业课程独立验证相应能力时，再建立自己的正式证据。

## 复盘与持久化

完整复盘只在当前对话展示，不得写入 `.learning/index.md`、`current.md`、`history.md`、`evidence/` 或 `archive/`；“进行了一次复盘”不是历史事件或掌握证据，也不得为它分配 `EV-...`。若复盘确认了新的独立证据、持续性缺口、旧缺口解决或阶段结论变化，只按原协议记录这些最小事实与证据一次，不复制复盘文字或已有信息。用户临时说明的可用时间、疲劳、情绪、动机或临近考试状态不得因复盘进入长期记录。

## 正式考试与 408

发卷前分配 `AS-...`，在 `current.md` 保存范围、规则和等待交卷状态，在历史追加发卷事件。明确交卷后统一评分，为整体结论、关键模块和必需实践创建相应 `EV-...`，再更新阶段决定。阶段关闭时把完整试卷、答卷、评分、实验、补弱和复测整理进归档；中止考试不得形成通过证据。

四门 408 单科的 `current.md` 应保留可供 408 综合读取的证据胶囊：当前阶段、覆盖范围、最近验证日期、正式成绩、稳定模块、未解决缺口、保持状态、限时与实践证据编号。408 综合只读取四科 current 与被引用证据，不默认读取四科历史或归档。数据库与实用基础不得计入 408 总分。

## 旧记录无损迁移

发现旧的 `<subject-slug>-progress.md`、`<subject-slug>-history.md`、单文件 `evidence.md`、单一总进度文件或其他旧结构时：

1. 先识别学科归属；多学科内容必须拆分，无法判断时标记待确认。
2. 保留原文件不动，并在相应课程 `archive/legacy/` 创建带时间戳的完整备份；迁移后不再修改旧文件。
3. 从最新有效信息建立 `current.md`，但不把旧结论自动当成证据。
4. 只有能定位真实独立作答、代码、实验、正式考试或复测来源的结论才创建正常 `EV-...`，并按编号写入对应分片。
5. 只有“用户说会了”的结论标为 `unknown`；来源不明的旧结论可建 `legacy-claim`，并明确不能证明独立掌握或有效实践。
6. 把旧失败、评分、提示、实验、补弱、复测和旧 `Next task` 写入迁移历史或归档，不得删除。
7. 核对课程、阶段、未解决缺口、实践、考试、下一任务、证据引用和 next counters 后，才在索引中启用新目录。

迁移不得覆盖、移动或删除旧文件，不得为了填满新模板而伪造日期、任务、贡献、环境、输出、提示、结果或证据编号。

## 一致性检查与不可写环境

每次结构性写入或迁移后检查：索引路径存在；`current.md` 不超过 3000 字符或已有压缩说明；每个肯定性能力和实践结论引用现有分片中的非 `legacy-claim` 证据；编号位于正确的百条分片且全课程唯一；`Resolved by` 同时给出有效路径与编号；next counters 和 next shard 正确；历史引用和归档路径存在；课程无混写；408 没有纳入数据库或实用基础。

平台不能持久写入时，输出可复制的 `index.md` 更新、课程四层文件内容和明确路径，并说明尚未保存。此结构只管理本地学习记录，不声称解决跨设备同步。
