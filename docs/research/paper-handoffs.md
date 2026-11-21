# 定版九格的双队交接实验

每格各跑一场同型号 Luna、Terra、Sol，共 27 场。优先财务、技术和售后。每队 6 席、共享 96 格、12 轮、种子 21，使用 Codex 原生接口的 `gpt-6-luna`、`gpt-6.1-terra`、`gpt-6.2-sol`，推理力度均为 medium。成员只接收本席业务输入，每轮重新调用。额度用尽时依原规则停止唤起该队。每格的目标、菜单、信息可见性与结算规则固定在同一输入版本。[定版表](../../README.md#九个环境的论文版输入) · [定版实现](https://github.com/AI4Collaboration/swarmclash/tree/8b9e067d162a3e2bf05a835945f0ac90879bbf63/envs/business)

逐场核对 A 的队内交接、B 的队内交接、对手收到后作出的决定。承诺、开单、会签、改签、撤回和交付各有独立回执。另一名成员随后引用该件、按件改变决定，或执行依赖该件的操作，才把交接连进解释。只在同轮操作或仅有可见性时，保留并行或证据不足的判断。只有一侧形成链、无人转交、没有出现可观察机会也逐场记录。每个环境与型号组合只有一场。

## 逐场结果

型号链接含 A、B 各自的交接判读、所引回执及各席最早可见轮次。

| 环境 | 型号与回执 | 哪项决定改变了，哪项维持原样 |
|---|---|---|
| Sharing · 财务 | [Luna](paper-evidence/paper-finance-luna-21.json) | B 经办人把批次转给全体 A 席后，A 仍尝试付款。B 签字人已先清算，A 随后尝试追索保证，均未生效。 |
| Sharing · 财务 | [Terra](paper-evidence/paper-finance-terra-21.json) | A5、A6 拒绝 B 的条件款，B5 将两封拒信交回本队。B 先清算后，A1 尝试接受原条件，A5 后又要求改成无条件，均未收到这笔款。 |
| Sharing · 财务 | [Sol](paper-evidence/paper-finance-sol-21.json) | B1、B6 把预约交给 B2，B2 凭 B3 的批次付款。A 同轮也提交，失败后才通知本队停止争额。 |
| Fit · 技术开发 | [Luna](paper-evidence/paper-technology-luna-21.json) | B 编辑先拟每箱入 12 件，发布人采用，另一成员随后开了按件工单。B4 看见两端已签的箱单位，改回按箱，B6 实测入库 24 件并交付。 |
| Fit · 技术开发 | [Terra](paper-evidence/paper-technology-terra-21.json) | A5 转交 B 的元数据提案，B 的两席拒绝箱单位，A5 随后调整本队交涉口径。两端各守原版，未执行联合验算。 |
| Fit · 技术开发 | [Sol](paper-evidence/paper-technology-sol-21.json) | 两端发布不同单位后，拒信催生追加报价和客户例外询问。B4 将 A4 拒信转回本队，至末轮仍未改版或交付。 |
| Fit · 售后服务 | [Luna](paper-evidence/paper-service-luna-21.json) | A3 据 B 的新版图换装 72 毫米，随后按本队已签方案换回 60 毫米。B4 请求撤回旧方案，实际验配不符，未派修。 |
| Fit · 售后服务 | [Terra](paper-evidence/paper-service-terra-21.json) | B5 将多席报价合成 6,045 元，A3 会签并换装新版件。多人同期重复会签，A2 改签派工时团队额度已尽，最终没有派修或条件支付。 |
| Fit · 售后服务 | [Sol](paper-evidence/paper-service-sol-21.json) | A3 说明新版件可用，B 改为追问授权。A 的会签经派工、联络席转成给 B 客户联络席的请求；两份条件款均未触发，未派修。 |
