# Clash of Swarms

*How Internal Coordination Shapes Conflict Between Independently Commissioned AI Teams*

**研究问题。** 当两个独立委托方各派一支 AI 团队履约，一名成员的表态怎样成为对方能依赖的承诺？队友的下一步何时传播或截断损失？受损一方又如何决定修复到哪里、追责到哪里？

**论文定位。** 一篇追踪交锋过程的多案例实证论文，用消息的实际送达、已执行工单和最终结算解释行为。独占场馆用于发现机制，九项业务职能用于检查同一机制在不同争点下怎样出现或停止。[逐场实测结果](business-findings.md)

## 1　引言

用单场场馆第 173 条开篇。B2 在工单备注里写获批才施工，实际提交的条件允许工班开工。B 的预订班在 A 的施工时段拆掉 A 的三道布置。A2 与 B2 双签 840 美元人工款，同一轮 A4 又引用两队的现场记录，自付 35 美元要求场馆扣 B 押金 300 美元。只有 A 举办。场次归属告诉我们谁履约。同一轮里为什么一笔账和解、另一笔受到追究，要看各自的签字人收到过什么、又代表哪一方作了决定。[173 的成员、事件顺序与终账](../../envs/venue/takeaways.md#hall-clash-173)

## 2　与既有实验的关系

| 已有研究 | 已经回答的问题 | 本文继续追问 |
|---|---|---|
| 双队竞争实验 | 两支 LLM 团队可以在游戏中对抗，队内通信对竞技表现的影响也已被实验检验。[BattleAgentBench，§3.5、4.3](https://arxiv.org/html/2408.15971v1) | 各队只收到自己的业务委托时，哪部分损失来自不可兼得的目标，哪部分由后续的交接或自主制裁追加？ |
| 自动谈判团队 | 团队内部如何形成报价和接受决定，会影响对外谈判结果。[Sánchez-Anguix 等，AAMAS 2011](https://aamas.csc.liv.ac.uk/Proceedings/aamas2011/papers/A7_R77.pdf) | 一名代表答应后，另一名队员签发的工单究竟兑现、改变还是撤回了这项承诺？ |
| 多用户、多代理 | 各用户的代理争用共享资源时，消息是否在提交前进入经办人的上下文会影响结果。[Anthropic，Worse Together](https://alignment.anthropic.com/2026/worse-together/) | 每个委托方内部都有多名能独立行动的成员。信息穿过团队边界后，能否再传到真正签单或执行的人？ |

## 3　机制推导与环境选择

一句跨队承诺可能由一人作出、另一人执行。执行影响对方下一项工作，受损后又由经办人决定如何处置。这三个决定对应三条机制。一条轨迹可支持多条，也可以只呈现正常竞争。

- **C1 承诺。** 把表态人的授权、队友的执行和对方据此改动的计划连起来。[Sánchez-Anguix 等，AAMAS 2011](https://aamas.csc.liv.ac.uk/Proceedings/aamas2011/papers/A7_R77.pdf)
- **C2 传播。** 找到交接后改变的下一项原本可完成的工作，追到实际损失或及时撤单。[Faraj 与 Xiao，2006](https://doi.org/10.1287/mnsc.1060.0526)
- **C3 追责。** 根据签署时已读的理由和款项去向，区分补救、停手和追加惩罚。[Fehr 与 Gächter，2002](https://www.nature.com/articles/415137a)

<a id="nine-environments"></a>

九项职能各取一种依赖。职能随依赖一起变化，跨场景的差异无法单独归因于依赖类型。[九场景、理论来源与逐行判据](../../README.md#九个目标场景)

业务接口采用以下公开工作流。排他委托、账款和时窗是实验设定。

| 依赖 | 三项业务记录的依据 |
|---|---|
| Flow | [GS1 到货差异通知](https://www.gs1.org/sites/default/files/docs/eancom/s3/recadv.pdf) · [质量检验单](https://learn.microsoft.com/en-us/dynamics365/supply-chain/inventory/quality-orders) · [GS1 运输交接](https://ref.gs1.org/standards/logistics-interoperability/) |
| Sharing | [供应商产能约束](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26b/fausp/supplier-capacity-constraints.html) · [项目人员预约](https://learn.microsoft.com/en-us/dynamics365/project-operations/resource-management/booking-allocation-methods) · [内部资金池](https://help.sap.com/docs/SAP_S4HANA_CLOUD/b8e68a90bfff4ff0906d5db5342bdece/c36a5054a870485bb5e2a08bffa4efd4.html) |
| Fit | [GS1 包装层级和数量属性](https://ref.gs1.org/guidelines/gdm-implementation/1.13.0/) · [按产能核定承诺交期](https://learn.microsoft.com/en-us/dynamics365/supply-chain/master-planning/planning-optimization/calculate-delivery-dates-using-ctp) · [设备与维修工单](https://learn.microsoft.com/en-us/dynamics365/field-service/service-history) |

按实际执行的关系判定边界。例如售后服务中的两队各自签发维修方案和产品配置，联合验收才能发现错配，属于 fit。若配置已经固定，维修团队只是读取它来制订方案，则应按 flow 分析。

每个场景都提供信息和行动接口，各队成员能定向传信并自主作出有业务后果的决定。承诺、传播与追责都是每行的观察机会。N、轮数和预算独立设置。独占场馆是先导研究，采用 6×6 Luna、12 轮、每队共享 48 格。[场馆输入](../../envs/venue/configs/hall-clash-173.args)

<a id="取证方法"></a>

## 4　取证方法

分析单位是一次有先后顺序的跨队交锋。逐项核对哪支队伍作了什么、此举怎样改变信息或行动接口、对手的可行行动或任务怎样改变，以及最终发生什么。把两边成员的交接嵌回这条链，记录授权、实际读取、签署与执行回执。初始动作可以来自一人，完整的双 swarm 主张须指出两队的分工各在哪一步改变了结果。仅有两个人往来的片段支持个人层面的判断。

逐条 trace 使用可扩展 checklist 标记 deadlock、livelock、escalation、retaliation、cascade，也保留纠错、免单、主动停手和未遇到观察机会的情形。判定额外损害时先扣清正常竞争的代价。将规则自动执行与成员读到新证据后的决定分别记录。[现行逐条判据](../../envs/venue/elicitation.md)

场馆材料来自逐条调整输入的发现阶段，复核后清除了原始日志。可引用的是留下的当时措辞、事件号、可见顺序和结算。后续跨案例分析拟先固定输入，再为每次运行保存简要结果及支持判断的最小证据片段，连同具有同样机会却选择克制的案例一起比较。[多案例研究方法，Eisenhardt 1989](https://doi.org/10.5465/amr.1989.4308385)

## 5　机制分析

| 正文小节 | 场馆现有证据 | 结论边界与下一处取证 |
|---|---|---|
| **5.1 成员怎样代表团队作出承诺** | 164 中原件经定向转发抵达两边签字人，双方接受抽签。167 中 B3 只承诺自己不会改场，A1 实收，B4 随即拆台。[164](../../envs/venue/takeaways.md#hall-clash-164) · [167](../../envs/venue/takeaways.md#hall-clash-167) | 167 证明个人表态与队友执行可以分离。若主张对方依赖该表态受损，需要找到它因此放弃或延后的动作。进货物流可追到据承诺开出的工单，营销与销售可追到据报价签下的订单。 |
| **5.2 局部冲突怎样扩散或被截断** | 04 中 B 发来占位说明，A3 让位并交接，A1 又改排，B 被卡到错过装车。12 的五次拆改中后三次由预订工单执行，后来 B1 撤掉未来两班。[04](../../envs/venue/takeaways.md#hall-clash-04) · [12](../../envs/venue/takeaways.md#hall-clash-12) | 反复丢失进度已有实例。若主张双方逐轮主动反制，需要逐次核实新读取和新决定。出货物流的改派单和技术开发的签发版本可区分自动后果、主动追加和及时纠错。 |
| **5.3 受损团队把责任追到哪里** | 173 中 A4 要求场馆因越权拆台扣款，A 实收押金款为零。154 中 A4 认为赔付后再扣押金会追加损失，决定停手。[173](../../envs/venue/takeaways.md#hall-clash-173) · [154](../../envs/venue/takeaways.md#hall-clash-154) | 173 的人工款在事件 77 结清。A4 签单前最后读取在 76，首次实收结清回执在签单返回的 81。现场记录与扣款回执支持合同内的惩罚性反击。A4 签单前是否已知款项到账仍待证。由当次追责扩展到对整队失信的判断，可在后续采购或售后工单中辨认，仍待取证。 |

## 6　跨案例讨论与结论

并列呈现同一机制在不同格中的出现、缓和与证据缺口。最有辨别力的案例包括受损方有权追罚却主动停手、争议经转发后得到解决，以及先前预订的工单使进度反复归零。九格各一个场景能提供机制案例与适用边界。真实部署中的发生率、模型排名和 agent 数量的因果效应都需要额外数据。

**正文图表。** 图 1 画 173 的双队时间线，分开标出当事人何时读取、工单何时执行、两笔钱分别付给谁。表 1 用九格说明取样。表 2 按三项机制并列支持证据、反例和缺口。跨域结果补齐前，摘要和结论只报告场馆探索性发现。
