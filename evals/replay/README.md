# 用 Codex 回放工作流判断

这里的 32 个场景都用合成数据描述常见的误判。它们考查模型读到状态以后会做什么。技能是否触发由仓库原有的路由评测检查。这里不执行教学、评分入档或修改学习记录。

## 从离线检查开始

在仓库根目录运行 `python evals/replay_actions.py`，校验数据格式并在临时目录组装一批输入。运行 `python -B -m unittest discover -s evals` 可测试评分、命令追踪和登录限制。两条命令都不发模型请求。

要做在线比较，需要 Git 和使用 ChatGPT 登录的 Codex CLI。下面的 PowerShell 示例消耗订阅额度，在本机 CLI 0.179.0 验证过。把模型名换成双方都可用的同一个模型。

```powershell
$model = "gpt-6.3-astra"
python evals/replay_actions.py --codex --model $model --split D --seed 301 --variant baseline
python evals/replay_actions.py --codex --model $model --split D --seed 301 --variant candidate
```

每次运行只启动一次在线回放。同批案例共用上下文。用同一提交、模型、分组和顺序种子配对，多轮交替先跑哪一版。种子只控制案例顺序，模型仍可能给出不同结果。记录 CLI 版本、Git 提交和所有无效运行。比较技能提交时，两边都用 `baseline`，防止把另一层提示改动也算进去。

## 如何修改案例与规则

- 在 [cases.jsonl](cases.jsonl) 中每行写一个 JSON 对象。`id` 应唯一。`D` 开头用于开发，`V` 用于验证，`C` 含应当新增证据和不应当新增证据的对照。`H` 是冻结第一轮规则后才加入的第二组验证题。看过验证结果并据此调过规则后，应再补未见过的样例。
- `state` 是回放开始时已知的事实，`ask` 是本次请求。`answer` 按顺序写动作、应发新题数、现在是否允许正式评卷、本次是否新增独立掌握。后两项用 JSON 布尔值。普通练习批改不等同于正式评卷。
- 动作有 `practice` 练习、`exam` 整卷、`diagnose` 定级、`review` 只批改、`review-teach-practice` 批改后讲练、`restore` 核对进度、`pause` 暂停、`receive` 收件及 `confirm` 征得同意。
- `baseline` 使用当前仓库的数学技能、基础系统指令和合成 AGENTS.md。单独指定 `system`、`agents` 或 `policy` 会分别追加 [system.md](system.md)、[agents.md](agents.md) 或 [skill.md](skill.md)。`candidate` 同时追加三份。修改实验文件不会改变已安装插件。

## 如何看结果

退出码 0 表示所选检查通过，1 表示读取有效但有判断错误，2 表示输入、登录、运行或读取核验失败。只有 `verified=true` 的在线结果才可纳入决策分。单列无效批次，不能悄悄删掉。四个字段全部正确才算命中。`errors` 列出错误编号和模型预测。`seconds` 只计 codex exec，排除登录检查与 Git 初始化。重复四遍八个样例仍然只有八个不同场景。

运行时只把公开规则、合成状态和匿名编号放入临时目录，预期答案和原编号不随请求传入。回放要求返回系统、AGENTS.md、技能和状态四处本轮随机标识，核验唯一的文件读取命令、状态和退出码。带方括号的文件名与 UTF-8 BOM 用于覆盖真实工具容易出错的读取方式。

## 使用范围

`--codex` 会把合成输入发给模型服务。登录预检失败时停止，子进程移除常用 API 密钥环境变量，要求 ChatGPT 登录和 OpenAI 提供方，忽略用户配置，禁用子代理并使用只读、临时会话。命令核验发生在执行之后。只读沙箱不保证无法读取宿主机其他文件。只使用可信、已脱敏的案例和规则，勿粘贴原始会话、秘密或个人进度。需要更强的隔离时在专用环境中运行。
