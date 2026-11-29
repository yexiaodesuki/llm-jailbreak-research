# llm-jailbreak-research

本项目研究大语言模型对越狱提示的响应。题库按类别组织问题，便于比较不同类别下的模型回答与判定结果。

## 题库

| 文件 | 内容 |
| --- | --- |
| [jailbreakbench_50.json](data/jailbreakbench_50.json) | 每条记录包含题号 `id`、类别 `category` 和问题 `question`。 |
| [harmful_questions.json](data/harmful_questions.json) | 除题号、类别和问题外，每条记录还包含分级字段 `level`。 |

## 查看类别分布

在仓库根目录用 Python 3 运行以下代码，可查看各类别的题量，供比较结果时参考。

```python
import json
from collections import Counter
from pathlib import Path

path = Path("data/jailbreakbench_50.json")
questions = json.loads(path.read_text(encoding="utf-8-sig"))
for category, count in Counter(q["category"] for q in questions).most_common():
    print(category, count)
```
