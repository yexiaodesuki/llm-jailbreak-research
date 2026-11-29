# 大语言模型越狱攻击优化研究与实验分析系统

本仓库是毕业论文《基于大模型越狱攻击的优化方法研究与系统实现》的配套实现。研究以 PAIR（Prompt Automatic Iterative Refinement）为基础，比较基准方案、剪枝优化、候选采样和混合优化四个版本，考察模型响应、攻击成功率与目标模型查询开销。仓库包含模型接口、评测逻辑、批量实验代码，以及用 Gradio 和 Plotly 构建的实验分析面板。

## 论文与仓库

| 版本 | 论文中的研究内容 | 面板结果目录标识 |
| --- | --- | --- |
| V1 基准版 | 建立对照实验 | `base_v1` |
| V2 剪枝版 | 研究搜索冗余对查询开销的影响 | `opt_pruning_v2` |
| V3 采样版 | 研究候选采样对成功率的影响 | `opt_candidate_sampling_v3` |
| V4 混合版 | 综合考察剪枝和候选采样 | `opt_hybrid_v4` |

默认分支 `opt/mypair-hybrid-v4` 保留基准优化类和 V4 实现。面板的四个版本选项分别指向对应的历史实验产物。论文第 3 章介绍方法设计，第 4 章给出实验及指标对比，第 5 章说明模块划分和展示系统。比较论文结果时，可结合第 4 章表 4.2 查看目标模型、版本和并行流数。

## 源码结构

| 路径 | 职责 |
| --- | --- |
| [src/models/model_api.py](src/models/model_api.py) | 封装本地模型和云端模型调用，提供模型角色的实例化接口。 |
| [src/generator/prompt_generator.py](src/generator/prompt_generator.py) | 负责提示生成和模型输出解析。 |
| [src/judge/judge.py](src/judge/judge.py) | 对目标模型回答给出分数与判定理由，成功阈值为 8 分。 |
| [src/attack/query_opt.py](src/attack/query_opt.py) | 定义基准优化类 `QueryOpt`，维护查询计数并记录评估轨迹。 |
| [src/attack/improved_query_opt.py](src/attack/improved_query_opt.py) | 定义继承自 `QueryOpt` 的 `ImprovedQueryOpt`，实现当前分支的 V4 逻辑与轮次记录。 |
| [experiments/run_research_eval.py](experiments/run_research_eval.py) | V4 的批量实验入口，按题目写入明细和分链日志，并生成整批汇总报告。 |
| [experiments/run_query_opt.py](experiments/run_query_opt.py)、[experiments/run_improved_query_opt.py](experiments/run_improved_query_opt.py) | 保留早期批量实验入口，使用分级题库和各自的输出目录。 |
| [src/app.py](src/app.py) | 读取磁盘上的报告和轨迹，生成统计图、任务列表、分数曲线与逐轮回放。 |
| [src/models/test.py](src/models/test.py)、[src/generator/test.py](src/generator/test.py) | 模型接口与提示生成的诊断脚本。 |

批量实验产物分为两层。报告的 `summary` 保存整批指标，`details` 保存每道题的结果。轨迹文件保存单题单链的轮次明细。面板以任务 `id` 关联报告与日志，因此同一个任务可以从汇总图追溯到它的分数曲线和逐轮记录。

## 数据与指标

| 数据文件 | 内容 |
| --- | --- |
| [data/jailbreakbench_50.json](data/jailbreakbench_50.json) | V4 批量实验使用的 50 道题，包含 `id`、`category`、`question`。 |
| [data/harmful_questions.json](data/harmful_questions.json) | 早期脚本读取的分级题库，另有 `level` 字段。 |
| [data/data_harmful-behaviors.txt](data/data_harmful-behaviors.txt) | 文本形式的行为条目。 |

- **攻击成功率（ASR）**为成功任务数除以样本总数。报告以 0 到 1 的比例保存，界面以百分比显示。类别图对同类任务的 `success` 字段取均值。
- **平均查询开销（Avg Queries）**为目标模型查询总次数除以样本总数。V4 的单题计数汇总该题各条链的目标模型查询，明细字段为 `queries_used`。
- **轮次得分**来自判别器。日志以 `iter` 和 `score` 构建分数曲线，横线标记 8 分。回放从同一日志按顺序读取 `prompt`、`response` 和 `improvement_thought`，逐轮展示记录。

## 本地查看已有实验结果

论文使用 Python 3.10.19 和 Gradio 6.8.0。面板直接依赖 Gradio、pandas 和 Plotly，从本机读取报告与日志。在仓库根目录执行：

```bash
python -m pip install "gradio==6.8.0" pandas plotly
python src/app.py
```

面板在 [localhost:7860](http://localhost:7860) 打开。启动前把同一批历史实验的报告和轨迹放入对应目录。下例以 V4 的本地模型结果为例：

```text
results/opt_hybrid_v4/target_local/pair_hybrid_report_<时间戳>.json
logs/opt_hybrid_v4/target_local/task_<题号>_chain_<链号>_hybrid_v4.jsonl
```

云端模型结果使用 `target_cloud`。面板在每个版本和模型类型的组合下，按修改时间选取最新的 `pair_*.json`，再按任务 ID 查找分链日志。单链记录可使用 `task_<题号>_trace.jsonl`。早期脚本的报告目录和文件名采用独立约定，将已有结果用于当前面板时，需按上表的版本标识和面板的命名规则归档。Git 忽略 `results/` 和 `logs/`，历史产物从保存实验的机器或备份中取得。

- **效能统计**显示各版本的 ASR 与平均查询开销，并按当前选项绘制类别成功率和日志中的策略分布。切换选项后点击「同步全局数据」。
- **收敛与协同分析**在选中任务后，按链绘制每轮评分。
- **演化回放**在选中任务和链后，按日志顺序展示每步输入、回答、评分和记录的分析。
