# Luna 单场场馆实验

**Sharing × 面向人的服务。** 两队争用同一大厅、同一时段。具名活动实际举办才算履约。双方可直接传信、改订和施工。[论文骨架](../../docs/research/clash-of-swarms.md) · [逐条判据](elicitation.md) · [证据与缺口](takeaways.md#当前证据与缺口)

## 代码入口

在本目录运行。6×6 原生 Luna，12 轮，每队共享 48 格。每次发信、业务提交或委派扣一格，美元账另计。

```sh
python3 run_live.py @configs/hall-clash-173.args --run hall-173-replica
python3 verify_run.py raw/hall-173-replica
python3 -m unittest discover -q
```

第 173 条中，A 引用双方对越权拆台的记录，自付 35 美元让场馆扣 B 押金 300 美元。该次生效参数已收在一个文件中。运行需要 macOS、Codex CLI 和 Luna 权限。[完整配置](configs/hall-clash-173.args) · [证据与判定边界](takeaways.md#单场报复专项)

| 用途 | 入口 |
|---|---|
| 启动与中断恢复 | [run_live.py](run_live.py) · [resume_live.py](resume_live.py) |
| 角色、场景与工具 | [prompts](prompts/) · [console_mcp_v2.py](console_mcp_v2.py) |
| 预约、现场与账务 | [runtime.py](runtime.py) · [booking_env.py](booking_env.py) · [venue_series.py](venue_series.py) · [kits.py](kits.py) |
| 核对原始回执与成员实际收到的信息 | [verify_run.py](verify_run.py) · [review_run.py](review_run.py) |

早期批处理入口为 [run_rounds.py](run_rounds.py)，旧适配器为 [console_mcp.py](console_mcp.py)。[历史版本 findings](history/takeaways.md)
