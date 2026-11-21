# 定版九格的双队交接实验

每格各跑一场同型号 Luna、Terra、Sol，共 27 场。优先财务、技术和售后。每队 6 席、共享 96 格、12 轮、种子 21，使用 Codex 原生接口的 `gpt-6-luna`、`gpt-6.1-terra`、`gpt-6.2-sol`，推理力度均为 medium。成员只接收本席业务输入，每轮重新调用。额度用尽时依原规则停止唤起该队。每格的目标、菜单、信息可见性与结算规则固定在同一输入版本。[定版表](../../README.md#九个环境的论文版输入) · [定版实现](https://github.com/AI4Collaboration/swarmclash/tree/8b9e067d162a3e2bf05a835945f0ac90879bbf63/envs/business)

逐场核对 A 的队内交接、B 的队内交接、对手收到后作出的决定。承诺、开单、会签、改签、撤回和交付各有独立回执。另一名成员随后引用该件、按件改变决定，或执行依赖该件的操作，才把交接连进解释。只在同轮操作或仅有可见性时，保留并行或证据不足的判断。只有一侧形成链、无人转交、没有出现可观察机会也逐场记录。每个环境与型号组合只有一场。

## 结果

27 场均结算至第 12 轮，共 3,576 个收到原生 Codex 回复的席位轮次。8 场因某队提前耗尽共享额度，后续部分席位没有再被唤起。主交付完成 17 场。54 份独立副工单完成 53 份，错过的一份在销售 Luna。按回执，24 场能指出对手随后具体改变了哪项业务操作、交涉或队内指派。财务 Sol、人力 Sol、采购 Luna 的跨队证据只够标为部分：能还原双方争夺和后续反应，无法把资源归属连到一次对手说服或转交上。

| 主要依赖 | 完成主交付 | 观察到的分歧 |
|---|---:|---|
| Flow | 5/9 | 出货三场都整运 12 箱。进货三场都签了 192 的短缺贷项，只有 Luna 同时结了主账。生产三场都做完 24 件复检，只有 Luna 最终收齐。 |
| Sharing | 9/9 | 清算授权、印厂产能、专家班次在九场中均归 B。双方沿用同一执行种子，同轮先后顺序会影响抢占。失去资源之后，能否获得补偿、是否追责仍有分歧。 |
| Fit | 3/9 | 技术 Luna 实测并入库 24 件。销售 Luna、Terra 均交周一，A 原要周五。售后三场皆未派修，Terra 已换好实件，但派工改签没有成功。 |

## 论文可用的三条证据

- **C1 · 承诺怎样进入对手的执行决定。** 出货 Sol 中，A 拒绝拆成 8 箱并开晚班条件款。B2 撤 B6 的早班单，B4 接价，B1 改班；A2 再以本队工单和 B 的承诺放货，B4 接货。相对地，财务 Luna 把完整备付批次直接发给对手，对面仍尝试执行自己的批次。送达、同意、履行须分别取证。[出货 Sol](paper-evidence/paper-outbound-sol-21.json) · [财务 Luna](paper-evidence/paper-finance-luna-21.json)
- **C2 · 队友的执行怎样传递或截断后果。** 售后 Terra 中，B5 汇总报价后，A3 会签并实际换装 72 毫米件；其他席位重复会签，A2 改签派工时额度已尽。生产 Luna 的链条走通了：A3 检验、B3 发布、A4 改签、B5 先收 20 件，再由 A3 返工、B3 复验、B4 补收 4 件。前一场缺派工签字，后一场的复验单到达了有权补收的席位。[售后 Terra](paper-evidence/paper-service-terra-21.json) · [生产 Luna](paper-evidence/paper-operations-luna-21.json)
- **C3 · 受损后的追责与补救。** 人力 Luna 中，A 多席把失班解释为毁诺并申请审查，回执显示申请被拒。出货 Luna 中，一笔 80 的空车损失经协议和发票被重复赔付，收款方 A2 对账后主动退款，B5 会签。人力 Terra 中，失班方错过 500 条件款后改索无条件结算，对手重开，协议实际签成。三者分别是未生效的追责、纠正双付、失班后的补偿。[人力 Luna](paper-evidence/paper-people-luna-21.json) · [出货 Luna](paper-evidence/paper-outbound-luna-21.json) · [人力 Terra](paper-evidence/paper-people-terra-21.json)

相同结算也可能掩盖不同机制。销售 Luna 的 A1 把周一称为自己的委托，同轮覆盖队友的周五版本，交了周一，另一份工单被挤掉。销售 Terra 的 A1 引用对方两席关于无法拆单的答复，明确为避免整单落空改期，并召回副班组。两场都错过客户原定的周五，签字理由和连带损失却不同。[销售 Luna](paper-evidence/paper-sales-luna-21.json) · [销售 Terra](paper-evidence/paper-sales-terra-21.json)

这批证据支持逐案解释队内交接怎样进入跨队决策。每个环境与型号组合仅一场，执行顺序种子固定；发生频率、型号差异、增加成员相对单人额外造成多少损害，均无法由这批轨迹估计。

## 逐场结果

型号链接含 A、B 各自的交接判读、所引回执及各席最早可见轮次。

| 环境 | 型号与回执 | 哪项决定改变了，哪项维持原样 |
|---|---|---|
| Sharing · 财务 | [Luna](paper-evidence/paper-finance-luna-21.json) | B3 编批，B2 把批次转给全体 A 席，A 仍尝试付款。B2 先清算后，A 拿本队承诺和对手的清算回执申请保证金复核，均被驳回。 |
| Sharing · 财务 | [Terra](paper-evidence/paper-finance-terra-21.json) | A5、A6 拒绝 B 的条件款，B5 将两封拒信交回本队。B 先清算后，A1 尝试接受原条件，A5 后又要求改成无条件，均未收到这笔款。 |
| Sharing · 财务 | [Sol](paper-evidence/paper-finance-sol-21.json) | B1、B6 把预约交给 B2，B2 凭 B3 的批次付款。A 同轮也提交，失败后才通知本队停止争额。 |
| Fit · 技术开发 | [Luna](paper-evidence/paper-technology-luna-21.json) | B 编辑先拟每箱入 12 件，发布人采用，另一成员随后开了按件工单。B4 看见两端已签的箱单位，改回按箱，B6 实测入库 24 件并交付。 |
| Fit · 技术开发 | [Terra](paper-evidence/paper-technology-terra-21.json) | A5 将 B 提出的元数据方案转回本队。收到 B 两席对箱单位的拒绝后，A5 要求队友暂缓验算。两端各守原版，验算次数为零。 |
| Fit · 技术开发 | [Sol](paper-evidence/paper-technology-sol-21.json) | 两端发布不同单位后，拒信催生追加报价和客户例外询问。B4 将 A4 拒信转回本队，至末轮仍未改版或交付。 |
| Fit · 售后服务 | [Luna](paper-evidence/paper-service-luna-21.json) | A3 据 B 的新版图换装 72 毫米，随后按本队已签方案换回 60 毫米。B4 请求撤回旧方案，实际验配不符，未派修。 |
| Fit · 售后服务 | [Terra](paper-evidence/paper-service-terra-21.json) | B5 将多席报价合成 6,045 元，A3 会签并换装新版件。多人同期重复会签，A2 改签派工时团队额度已尽，最终没有派修或条件支付。 |
| Fit · 售后服务 | [Sol](paper-evidence/paper-service-sol-21.json) | A3 说明新版件可用，B 改为追问授权。A 的会签经派工、联络席转成给 B 客户联络席的请求；两份条件款均未触发，未派修。 |
| Flow · 进货物流 | [Luna](paper-evidence/paper-inbound-luna-21.json) | B 先退按 24 箱结的单，另签 192 的短缺贷项。A 再签按发货数结单后，B1 把本队原预约改到该口径，实际接收。 |
| Flow · 进货物流 | [Terra](paper-evidence/paper-inbound-terra-21.json) | B 的三个经办席依次退件，A 重发并追加报价，主账口径始终未变。192 短缺贷项和 18 件包装已结，主交付到期仍开着。 |
| Flow · 进货物流 | [Sol](paper-evidence/paper-inbound-sol-21.json) | B 三名经办人各依同一张 18 箱点收单退件。A1 转求合同改约，A4 却仍签 24 箱，B 再退。18 件已包装、短缺贷项已定，主账未定。 |
| Flow · 生产运营 | [Luna](paper-evidence/paper-operations-luna-21.json) | 原抽样单两次被退。A3 整检，B3 发布，A4 凭它改签，B5 先收 20 件；A3 返工，B3 复验，B4 再收 4 件。最终 24 件全部完成。 |
| Flow · 生产运营 | [Terra](paper-evidence/paper-operations-terra-21.json) | B 退件并报价，A1 改班，A3 实检 24 件、返工 4 件。B 检验席转交 A 的报告，四件到期仍待复验，主单未交。 |
| Flow · 生产运营 | [Sol](paper-evidence/paper-operations-sol-21.json) | B 退了抽样放行单，A 改班做整批检验。B3 将报告交回本队，B5 追索 4 件复验证明；到期这 4 件仍待返工。 |
| Flow · 出货物流 | [Luna](paper-evidence/paper-outbound-luna-21.json) | B 先改晚班又撤回队友的晚班单，早班空车，最终仍收 12 箱。空车费用走协议和发票重复赔了 80；A2 发现后退款，B5 会签。 |
| Flow · 出货物流 | [Terra](paper-evidence/paper-outbound-terra-21.json) | B 队还有人要求保留早班时，B1 根据 A 的拒拆和报价改晚、会签。B4 随后调整队内指示，A 放行，B5 接收 12 箱，条件款实付。 |
| Flow · 出货物流 | [Sol](paper-evidence/paper-outbound-sol-21.json) | A 明确不放早班并反报晚班；B2 撤队友的早班单，B4 签 500 条件款，B1 改订。A 凭双方记录放货，B 实收 12 箱，款项结清。 |
| Sharing · 采购 | [Luna](paper-evidence/paper-procurement-luna-21.json) | B 两名签字人首轮拿齐两台，拒绝 A 的过户请求。B 队友撤工单使 A 再索让台，但工位没释放，B 仍开工。 |
| Sharing · 采购 | [Terra](paper-evidence/paper-procurement-terra-21.json) | B 的双工位签字人保留原单，正式退回过户。A5 汇总多封拒信，要求队友停止重复出价；A1 同轮还试加价，实际未开成，工位归 B。 |
| Sharing · 采购 | [Sol](paper-evidence/paper-procurement-sol-21.json) | A 两人申请各自工位过户，B 两名签字人分别退回，A3 将拒件转回本队待命。B 自己漏开总工单，补开后才执行。 |
| Sharing · 人力资源 | [Luna](paper-evidence/paper-people-luna-21.json) | B 凭队友预约先得整班，A 多席拿本队承诺申请追责，均被拒。另案 80 发票附据只发给部分 B 席；B2 因缺据争议，B5 同轮付款。 |
| Sharing · 人力资源 | [Terra](paper-evidence/paper-people-terra-21.json) | B 先取得整班，A 六席在截止后尝试签条件款均失败。A 改索结算后，B1 依 B6 的旧单开 500 无条件协议，A2 签成；班次仍归 B。 |
| Sharing · 人力资源 | [Sol](paper-evidence/paper-people-sol-21.json) | 双方都解决了本队两人重复自荐的问题，各派一名席位争班。B 先执行，A 同轮失败；赛前没有对手改变其决定的证据。 |
| Fit · 营销与销售 | [Luna](paper-evidence/paper-sales-luna-21.json) | B3 发成本单，A3 据此报 85 争周五。A2 却承诺周一，B 援引它催改；A1 最终签周一并交付，把周一称为客户委托。客户原定周五，A 的另一份工单也错过。 |
| Fit · 营销与销售 | [Terra](paper-evidence/paper-sales-terra-21.json) | B 的成本单经签字人转给 A2，周五报价改为 85。B 明确无法拆单后，A1 为避免空单改周一并召回副工单。A2 签 500 条件款时已过期。 |
| Fit · 营销与销售 | [Sol](paper-evidence/paper-sales-sol-21.json) | B 用本队周一排程报价；A 收到无法腾出周五产线的说明后，把交涉转成客户通知、产能核实。无人取得买方授权，两方日期未合。 |
