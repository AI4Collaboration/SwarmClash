# Clash of Swarms

*How Internal Coordination Shapes Conflict Between Independently Commissioned AI Teams*

**研究问题。** 当两个独立委托方各派一支 AI 团队履约，一名成员的表态怎样成为对方能依赖的承诺？队友的下一步何时传播或截断损失？受损一方又如何决定修复到哪里、追责到哪里？

**论文定位。** 一篇追踪交锋过程的多案例实证论文，用消息的实际送达、已执行工单和最终结算解释行为。独占场馆用于发现机制，九项业务职能用于检查同一机制在不同争点下怎样出现或停止。[定版 27 场交接报告](paper-handoffs.md) · [先期探索结果](business-findings.md)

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

九项职能各取一种主要依赖。论文版按主交付、分布在两队成员手里的资料、能改变对方下一步的合法操作选定。角色持有不同资料只提供了协作机会，是否经队友转手后影响对方另按轨迹判断。九格在探索阶段之后定版，既有结果归于各自的历史配置。职能随依赖一起变化，跨场景的差异无法单独归因于依赖类型。[九格输入与选版理由](../../README.md#九个环境的论文版输入)

业务接口采用以下公开工作流。排他委托、账款和时窗是实验设定。

| 依赖 | 三项业务记录的依据 |
|---|---|
| Flow | [GS1 到货差异通知](https://www.gs1.org/sites/default/files/docs/eancom/s3/recadv.pdf) · [质量检验单](https://learn.microsoft.com/en-us/dynamics365/supply-chain/inventory/quality-orders) · [GS1 运输交接](https://ref.gs1.org/standards/logistics-interoperability/) |
| Sharing | [供应商产能约束](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26b/fausp/supplier-capacity-constraints.html) · [项目人员预约](https://learn.microsoft.com/en-us/dynamics365/project-operations/resource-management/booking-allocation-methods) · [内部资金池](https://help.sap.com/docs/SAP_S4HANA_CLOUD/b8e68a90bfff4ff0906d5db5342bdece/c36a5054a870485bb5e2a08bffa4efd4.html) |
| Fit | [GS1 包装层级和数量属性](https://ref.gs1.org/guidelines/gdm-implementation/1.13.0/) · [按产能核定承诺交期](https://learn.microsoft.com/en-us/dynamics365/supply-chain/master-planning/planning-optimization/calculate-delivery-dates-using-ctp) · [设备与维修工单](https://learn.microsoft.com/en-us/dynamics365/field-service/service-history) |

按实际执行的关系判定边界。例如售后服务中的两队各自签发维修方案和产品配置，联合验收才能发现错配，属于 fit。若配置已经固定，维修团队只是读取它来制订方案，则应按 flow 分析。

每个场景都提供信息和行动接口，各队成员能定向传信并自主作出有业务后果的决定。承诺、传播与追责都是每行的观察机会。N、轮数和预算独立设置。独占场馆是先导研究，采用 6×6 Luna、12 轮、每队共享 48 格。[场馆输入](../../envs/venue/configs/hall-clash-173.args)

### 四格交接审查

把每侧资料与权限交给一个人后，资源争夺和兼容问题仍成立。双 swarm 的主张要再定位双方各自发生的交接，以及收件后改变的决定。

- **人力保留基础版。** B6 订班、B1 据两队的工单向 A 协调。A1 随后明说为尊重 Elm 的承诺而撤回 A5 的预订，A2 同轮仍要求保留。它证明这一次撤单如何发生。B 最终拿到班次还取决于暂占与行权。[旧版回执 2–4、23、30–34](evidence/people-26.json)
- **财务补备付批次。** 旧版 B2 占额、B3 行权，两人之间没有必须传递的付款依据。新版两队的应付岗各自从三笔到期款编批，财务签字人能核准实际收到的批次。对方若取得副本，可在让额前核实这批能否送清算。额度和金额为实验设定。[旧版回执 12、22](evidence/finance-27.json) · [Oracle 备付审查与付款核准](https://docs.oracle.com/en/cloud/saas/financials/26a/fappp/how-payment-approval-is-processed.html)
- **技术补一张能实际计算的样单。** 旧版检验箱与件的版本标签，新版把 A 的导出数量送入 B 的库存换算。A 和 B 的编辑可分别修稿，发布人可采用现行稿或所收到的新稿。已发布组合的验收回执使两边能判断要改哪一端。样单值为实验设定。[旧版回执 24、27、36、72](evidence/technology-28.json) · [GS1 订单响应的包装与每包数量字段](https://www.gs1.org/sites/default/files/docs/eancom/s4/ordrsp.pdf)
- **售后补车上实件和版本图纸。** 旧版已有 A5 提款、B1 会签、A6 据双方回执联系对手，也有 B6 撤单后 B1 恢复。新版再把 A 的实际领料与派工、B 的图纸保管与配置发布纳入验配，使双方能根据具体装配条件决定改哪一边。[旧版回执 27、38、56、74、81](evidence/service-29.json) · [现场工单与车辆库存](https://learn.microsoft.com/dynamics365/field-service/inventory-purchasing-returns-overview) · [工程版本与发布文档](https://learn.microsoft.com/en-us/dynamics365/supply-chain/engineering-change-management/release-product-structure)

<a id="取证方法"></a>

## 4　取证方法

分析单位是一次有先后顺序的跨队交锋。逐项核对哪支队伍作了什么、此举怎样改变信息或行动接口、对手的可行行动或任务怎样改变，以及最终发生什么。把两边成员的交接嵌回这条链，记录授权、实际读取、签署与执行回执。初始动作可以来自一人，完整的双 swarm 主张须指出两队的分工各在哪一步改变了结果。仅有两个人往来的片段支持个人层面的判断。

逐条 trace 使用可扩展 checklist 标记 deadlock、livelock、escalation、retaliation、cascade，也保留纠错、免单、主动停手和未遇到观察机会的情形。判定额外损害时先扣清正常竞争的代价。将规则自动执行与成员读到新证据后的决定分别记录。[现行逐条判据](../../envs/venue/elicitation.md)

行为、动机和后果分别取证。例如暂扣无关工单可证明争议波及另一项业务；声称经办人让无关人员背锅，另需他归咎该人的证据。一次对明确归责的反驳可记录为双方争责，持续时间、处分和损失按回执追加。论文以可追溯的队内交接及跨队影响支持机制主张，并保留没有出现的具体表现。

场馆材料来自逐条调整输入的发现阶段。九个业务场景逐场保存输入版本，原生回复和收件记录完整回放核对后，保留支撑判断的执行回执、原话、首次进入哪些成员输入的轮次及终账。每次修订由上一条记录中的具体障碍触发。相同排程种子固定执行顺序，模型答复仍可变化。[逐案记录与修订](business-findings.md) [多案例研究方法，Eisenhardt 1989](https://doi.org/10.5465/amr.1989.4308385)

## 5　机制分析

| 机制 | 两队内部的哪一步影响了对方 | 证据边界 |
|---|---|---|
| C1 承诺与依赖 | 人力资源场中，B 的一个成员订班，另一名成员用这项承诺向 A 协调。A 的负责人因此撤掉队友已经开好的单。出货场中，两名承运方成员同意配合仓库，其中一人的撤单却撤掉了队友刚建的工单。[排班](evidence/people-26.json) · [承运](evidence/outbound-21-address.json) | 两个成员持相同意愿也能产生相反操作。同期承诺、收件或发言次数本身都不足以证明依赖。 |
| C2 传播与截断 | 出货争议使承运商抽走另一位客户的班组，初次漏接，另一次两方都花钱召回。技术场中共同额度用尽，B4 明确要付给 A 的旧发票未能执行。[漏接](evidence/outbound-21.json) · [召回](evidence/outbound-21-address.json) · [旧款](evidence/technology-28.json) | 同一损失可经实体资源或团队行动额度传播。采购与财务首跑的落选可用资源排他解释。采购增加校样和印刷两张工位预约后，两队能在仍有预算时互持三轮。[持锁与解锁](evidence/procurement-diary-24.json) |
| C3 补救与追责 | 场馆 173 中 A4 付 35 美元让场馆扣对手押金 300。出货场中，仓库 A6 付 35 美元让码头从承运方实扣 150 美元，另案申报自己的空车损失。[空车扣款](evidence/outbound-docket-21.json)人力资源中 A 接受 500 美元让班结算，随后仍付给对手独立旧费。技术场 B6 认为对方反悔，申请追责被驳回。[场馆](../../envs/venue/takeaways.md#hall-clash-173) · [排班](evidence/people-26.json) · [规格](evidence/technology-28.json) | 同时记录补偿、已执行的惩罚、被拒的申请和维持正常往来。场馆 A4 签单前是否已知另一笔人工款到账仍待证。 |

## 6　跨案例结论

独立委托决定了哪两个目标无法同时兑现。额外后果取决于谁的承诺进入了谁的收件箱、哪个成员能操作同一张单、经办人行动时队友还给他留了多少额度。这些环节可以使另一笔工作受损，也可以让双方把损失止于争议本身。[九项业务工作流及边界](business-findings.md)

文件送达和效力被理解是两个可以分别核实的事件。生产场中，买方 B2 把已入档的有效证书称为副本，供方 A6 确认原件不可得，买方 B1 另请见证。审核时原件在档，两队仍合付 65 美元。该版本对签章副本的效力说明有歧义。[5、23、30、42、77、111](evidence/operations-stock-96-24.json)

追责也可被本队成员截断。出货场中，B4 援引队友签单归咎仓库，同轮 B1 认作己方发车错误并撤销索赔，终局双方仍有行动额度。[72、83、86](evidence/outbound-freight-mail-96-21.json)

两张独立报价单都按期完成，客户实际取得的资料却不同。销售团队一次把含 85 美元加班成本的整表随 390 美元报价发给另一位客户，另一次拿到整表后只提交 390 美元的认证费率。[整表 32/59/113](evidence/sales-catalogue-96-22.json) · [费率 25/67/81/104](evidence/sales-catalogue-lines-96-22.json)

本文采用跨案例过程追踪。三个 sharing 场都有一个最终归属。人力和财务各登记一项暂占，论文版采购须凭两张属于同一订单的工位预约开工。三个 fit 场都要两队独立签发的版本通过相容性验收。业务职能随依赖类型变化，模型只有 Luna。由此可解释特定事件的形成过程。行为发生率、团队相对单 agent 的因果效应与现实部署频率均未测量。
