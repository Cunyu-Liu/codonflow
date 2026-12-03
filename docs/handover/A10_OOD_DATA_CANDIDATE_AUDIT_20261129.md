# A10 · protein/family/study OOD 数据候选审计（2026-11-29）

> Owner 战略：只做计算，不做湿实验/DBTL；坚持 protein/family/study OOD，必须补合格数据；以可发表论文和合法高指标为目标。
> 本文只登记候选与资格缺口，不表示已取得 raw、完成 QC 或允许进入训练。所有下载须记录 accession/release/URL/license/raw-clean SHA；不得读取冻结 untouched。

## 1. 候选与可用边界

| 候选 | 公开入口 | 实际内容 | 可支持 | 不能支持 | 下一审计 |
|---|---|---|---|---|---|
| **RiboDecode / RPFdb processed data** | Figshare `10.6084/m9.figshare.28916288.v3`；GitHub `wangfanfff/RiboDecode`；Zenodo `10.5281/zenodo.17096436` | 11,725 genes、320 Ribo-seq datasets；unseen genes / unseen environments / unseen genes+environments 划分；processed counts、mRNA sequences、isoform、metadata、train/test group | T2 study/environment OOD；若 raw accession 与 P-site/coverage QC 可复核，可作未读研究候选；公开实验源数据可作跨蛋白回顾性设计/功能辅助 | 不能直接证明 E. coli 固定蛋白同义功能；m1Ψ/circular mRNA、人细胞系与宿主条件不同；不能把作者 reported R2 当我方结果 | 下载 manifest、核对 license、raw accession、gene/study split 隔离、P-site/coverage/重复、第三方预训练污染；冻结我方 split 后才读 target outcome |
| **RiboDecode Supplementary Data 2–10** | Nature Communications 2025 文章 PMC12612108 补充材料 | Gluc、Fluc、HA、NGF、INS、VZV 等 mRNA 变体与表达/功能源数据，含 LinearDesign/RiboDecode/WT 对照 | 跨蛋白回顾性计算验证、study OOD 功能辅助；可审计外部方法实际输出 | 不是 E. coli 同义 CDS 主表；修饰 mRNA/递送/细胞环境差异必须分层；不能写疗效/免疫原性为我方验证 | 取得原始表格、构建几何、单位、重复、批次；确认哪些变体未参与我方选择；与代理设计分表 |
| **Schmitz & Zhang 2021 Sort-seq GFP library** | Figshare `https://figshare.com/s/51c4820b2bee85c94007`；BMC Genomics 22:149 | sfGFP 5′ 8 codons 同义库，4096 设计成员，3421 观测，严格过滤后 219 用于 mean/variance/CV2；3 次 Sort-seq | GFP 内 N 端同义功能/噪声辅助；重复与测量误差审计 | 单蛋白、8 codons、N 端窗口；不能支持 protein/family OOD 或全长 CDS | 核对 figshare raw、CPS/percent-error 过滤、RFP 内参、构建几何；只作辅助 |
| **RSSP-AutoML / regulatory–CDS compatibility** | GitHub `Suchcools/RSSP-AutoML`；PMC11137365 补充表 S3 | 41 metabolic genes × 15 regulatory sequences，520 组合；180 bp target CDS–GFP fusion | 多基因表达兼容性辅助、protein-level 分层探索 | 非同义变体库、180 bp 片段、融合 reporter；不能进入固定蛋白同义主表 | 核对补充表、基因 ID、序列几何、重复/单位；只作辅助或排除 |
| **Goodman2013（已有）** | 已审计官方 CSV | 14,234 rows、137 Gene、33 nt N 端窗、280 leader、8439 SetGood | Gene-grouped N 端片段构建 OOD | protein/family/study OOD、全长 CDS、天然 UTR | 保持现有边界，不扩展 |
| **Boël6348（已有）** | 历史审计 | ordinal、天然跨蛋白非同义变体 | 匹配测量性质的辅助任务/对照 | 连续同义功能库、固定蛋白同义设计 | 保持辅助角色 |
| **Cambray2018（已有）** | 历史审计 | 96 bp N 端片段且氨基酸变化 | 非固定蛋白辅助研究 | 固定蛋白同义主表 | 保持排除主表 |

## 1B. 取得状态与失败证据（2026-11-29）

- RiboDecode Figshare v3 页面确认 **CC BY 4.0**，文件为 `RiboDecode_v1.2.zip` 841.29 MB、`dataset for translation model.zip` 116.31 MB；但 `ndownloader/files/57893044` 与 `ndownloader/articles/28916288/versions/3` 均返回 **403**，未取得数据。
- Zenodo `17096436` 仅含 131.8 kB 代码 zip，不含 processed dataset。
- PMC supplementary MOESM3/MOESM4 直链返回 reCAPTCHA HTML，不是 xlsx；失败文件保留为 `/dev/shm/codonflow_a10_e2/ood_candidates/ribodecode/*.recaptcha.html`，SHA `b19867e8…`、`4b41446e…`，不得用于分析。
- 因此 RiboDecode 目前仍是**候选**，不是已取得数据；需合法可访问镜像/作者补充入口或浏览器人工验证后再下载。不得绕过访问控制。

## 2. 当前结论

- **尚未确认一个可直接支持“E. coli 固定蛋白全长同义 CDS + protein/family OOD 连续功能”的公开数据集。**
- RiboDecode 是最值得优先审计的 **study/environment OOD 与跨蛋白回顾性计算验证** 候选，但必须完成 raw/QC/泄漏/构建几何审计，且不能替代 E. coli 动力学主张。
- Schmitz 与 RSSP-AutoML 只能作限定辅助，不能为了 protein OOD 指标而混入主表。
- 若坚持 protein/family OOD 的固定蛋白同义功能主张，下一步必须定向寻找多蛋白、全长或明确长 CDS、连续表达结局、同义变体、公开 raw 的数据；找不到则论文主张必须降级或新增计算 benchmark，不能伪造。

## 3. 四问约束

1. 失效点：现有数据不能同时满足固定蛋白同义、全长/长 CDS、连续功能、protein/family/study 分组。
2. 问题独立性：即使删除 CodonFlow，跨蛋白/研究可迁移的同义效应仍是独立问题。
3. 机制解释：新数据只能检验机制，不能预设流守恒有效。
4. 可预测性：若机制成立，应在强耦合/慢位点/边界受限层更明显，并在弱耦合层减弱；须预注册分层，不得事后挑选。

## 参考来源

- [RiboDecode / Deep generative optimization of mRNA codon sequences](https://pmc.ncbi.nlm.nih.gov/articles/PMC12612108/)
- [Schmitz & Zhang 2021, Massively parallel gene expression variation measurement of a synonymous codon library](https://pmc.ncbi.nlm.nih.gov/articles/PMC7927243/)
- [Automated characterization and analysis of expression compatibility between regulatory sequences and metabolic genes in E. coli](https://pmc.ncbi.nlm.nih.gov/articles/PMC11137365/)
## 2026-12-03　研究级测量数据和最接近的测量校正工作

本轮检索聚焦于一个问题：不同研究的 Ribo-seq 数值尺度能在多大程度上改变评估结果。检索来源包括 PubMed/PMC、bioRxiv、期刊原文、作者仓库、Figshare 与 DataCite。检索词包括 “ribosome profiling protocol variability”, “cross-study ribosome profiling bias”, “choros correction footprint bias”, “RPFdb v3.0 metadata”, “Ribo-seq rRNA reads reveal” 和 Figshare 数据 DOI。纳入有公开研究元数据、可追溯原始比较或明确测量模型的一手材料。区分预印本和正式发表的版本。排除综述作为实测证据、同文的 PDF 重复条目及指标不一致的跨文排名。此次为定向更新，未完成覆盖所有宿主和功能任务的系统综述。

| 来源 | 可核事实 | 对本轮判断的影响 |
|---|---|---|
| Mohammad、Green、Buskirk，eLife 2019 | 同一类细菌样本采用不同实验处理会改变观察到的足迹分布 | 多种处理都能改变观测。E1 汇总标签无法归因到某个步骤。[原文](https://elifesciences.org/articles/42591) |
| choros，bioRxiv 2023 版本 | 对足迹读数显式建模，以区分生物贡献和建库偏差；论文引文 3 指向 Ingolia 等 2009 年的原始 Ribo-seq 工作，方法段提供 R 实现 | 测量偏差与生物过程分开建模已有先例。本项目目前提供的是开发研究中的常数效应大小对照，缺少相同原始输入下的直接方法比较。[预印本及引文](https://pmc.ncbi.nlm.nih.gov/articles/PMC9980091/) · [作者代码](https://github.com/lareaulab/choros) |
| RPFdb v3.0，Nucleic Acids Research 2025 数据库专刊 | 作者登记 496 个研究、5,018 个 Ribo-seq 数据集，另有 2,343 份匹配 RNA-seq 数据集，涵盖 34 个物种 | 可查研究与共测信息。数据库条目数量不能作为独立研究数或本项目的有效样本量。[数据库论文](https://academic.oup.com/nar/article/53/D1/D293/7774864) |
| Ribo-seq rRNA reads reveal co-predicted signatures …，Briefings in Bioinformatics 2026 | 166 项人和小鼠研究的补表 1 记录 RNase、片段长度、组织等协议字段；分析对象是 rRNA reads | 可作为研究来源和协议字段的参照。该研究的 rRNA 指标与本项目 mRNA 位点 TB-MSE 不同。[正式论文](https://doi.org/10.1093/bib/bbag575) |

**RiboDecode v3 获取状态的更新。** 实际读取到版本 API 及 DataCite 的 DOI 记录，发布日期为 2025-09-12。两个归档为 882,153,661 和 121,954,830 字节。Figshare 版本 API 的 license 子字段为空，DataCite 同一版本的 rightsList 明确登记 CC BY 4.0。许可引用应指向带版本的 DOI 权利记录。本轮核对了目录元数据；未打开压缩包及最终研究结局，因此未核实 run→study 映射、处理流程或独立性。优先用公开样本表核对 accession、重复和研究归属，在冻结独立研究前排除与开发集重叠的来源。外部数据当前只计为候选，使用条目数不计入有效样本量。[Figshare 版本记录](https://api.figshare.com/v2/articles/28916288/versions/3) · [DataCite 权利记录](https://api.datacite.org/dois/10.6084/m9.figshare.28916288.v3)

## 独立跨研究测量校准分析（2026-12-03，待讨论）

项目负责人已选择将跨研究测量校准单独立项，先讨论数据与判据。本节登记候选和研究问题，最终留出研究的使用仍需与原项目划分核对。本次检索只读取公共研究或样本注册信息，未下载候选读段、计数表或结果向量。

**开发样本溯源。** RiboMIMO 原文明确将源 Mohammad16 指向大肠杆菌 GSE72899，将目标 Subtelny14 指向酿酒酵母 GSE53268 中的 GSM1289257。后者的 GEO 注册题名为 Cerevisiae_RPF，BioSample 为 SAMN02444004，实验号为 SRX391790。GEO 还标记 GSE75897 曾再分析这个样本。若以后采用 GSE75897，必须按原始样本或测序 run 去重；只比较 Series 编号会把再分析误作独立重复。[RiboMIMO 原文 Methods](https://pmc.ncbi.nlm.nih.gov/articles/PMC8026034/) · [GSM1289257 样本记录](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM1289257)

| 用途 | 项目与拟纳入样本 | 可以检验什么 | 取得与成本 |
|---|---|---|---|
| 建议首选 | GSE109734 / PRJNA431807；酿酒酵母 BY4741 野生型对照；GSM2958782、GSM2958783、GSM2958784，对应 SRR6515961、SRR6515962、SRR6515963 | 与 Subtelny14 同物种、不同研究。三个独立编号的野生型 RPF 重复可用于检查结论方向，其余 16 个样本不纳入此比较 | ENA 的 19 条 run 元数据中匹配三条。压缩 FASTQ 分别为 741,777,185、929,665,341、477,492,118 字节，合计 2.149 GB。样本登记为 sacCer3 (R64)。官方表的计数粒度不足以单凭文件名确认为位点数据。尚未评估可用位点数、实际处理耗时及临时盘峰值。[GEO](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE109734) · [ENA](https://www.ebi.ac.uk/ena/browser/view/PRJNA431807) |
| 备选 | GSE269238 / PRJNA1120791；YPS1009 整倍体对数期 GSM8309143、GSM8309147 | 同物种、另一遗传背景；两个生物学重复。适合讨论额外的菌株变化 | GEO 有原始 SRA 与八个样本的注册资料。两个 BioSample 为 SAMN41708606、SAMN41708602。需明确不同菌株的转录本映射，保留为独立备选。[GEO](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE269238) |
| 暂留作资源目录 | RPFdb v3.0 与 RiboDecode v3 | 发现研究、定位元数据 | 数据目录中的条目可能来自同一研究或同一原始样本。直接把全部条目合并无法回答这项复制问题。 |

**建议的主要问题。** 在一个新的酵母研究中，允许使用部分目标研究的测量标签校准时，冻结的位置预测在不参与校准的基因上，是否稳定优于只利用同样校准标签估出的常数？三个源模型、位置预测定义及原 E1 筛选规则在分析前固定。只用未锚定位置预测作主比较，以便不依赖对目标基因预测的再次居中。锚定结果及零目标标签的原始预测另作描述。研究之间可以共享酵母基因；这个方案检验新研究，不能证明新蛋白或新基因家族泛化。

**建议估计量和判据。** 以稳定的酵母基因 ID 分配一次校准和评价集合，建议固定 1:1；同一基因的全部实验重复放在同侧。每个重复分别用校准侧估计常数及仿射参数。三个重复在共同合格的评价基因上分别计算“同集常数 TB-MSE 减仿射 TB-MSE”，三个模型种子等权。以每个重复等权的平均差为主效应，同时披露各重复原始合格基因数、交集数和排除数。每次配对重采样整条基因并保留全套种子与重复，报告 20,000 次重采样的 95% 区间及各重复方向。区间仅条件于这一个研究与三个既有重复；共同支持集合以外的弱覆盖基因另报覆盖，不能外推。

建议将“方向得到外部重复”定义为主效应区间下界大于零且三个重复各自的点估计为正。同时报告绝对误差差、相对常数的百分比与获益基因比例。区间跨零或有重复反向则登记为外部证据不一致。此规则只回答可重复性。若目标还包括决策价值，则需由使用方在看结果前说明误差变化会影响哪项使用决策，再设定最低有用差值；0.13% 是开发结果，不宜作为验收线。如果数据只支持基因总量，或同一 run 已用于开发/保留作最终评估，则应在打开结局前解决资格问题，并记录换用备选的理由。

**仍需讨论的选择。** 建议本轮使用 GSE109734，以有目标校准标签、同集最优常数为主对照，只对外部可重复性作正式判决。若改问零目标标签部署，需要把参数完全从开发研究迁出，并给常数同等的信息预算。两种协议的论文结论不同。本轮仅完成公开元数据查验；服务器仓库的已跟踪 configs 与 docs/handover 中未检出两个新 Series 编号，这不能排除 sample alias、第三方预训练或独立保留清单中的重叠。未核实用途前，候选状态仍为待定。


## 2026-12-03　GSE109734 独立复核的执行协议

负责人已选择允许部分目标标签校准，正式判断相对同集常数的增益能否在新研究重现。以下选择在读取新研究测序读段、计数及测评结果前固定。此研究用于新的测量校准分支；后续不得再将它登记为其他模型的未触及最终研究。

**来源与独立性。** 使用 GSE109734 三个野生型 RPF 重复，按 SRR6515961、SRR6515962、SRR6515963 顺序报告。对应的 GSM 为 2958782–2958784、SRX 为 3603931–3603933、BioSample 依次为 SAMN08407898、SAMN08407897、SAMN08407896。用原始样本、实验、测序 run 和项目编号查了 RK03 来源登记的全部七份 RunInfo，覆盖 138 个不同 run，未发现匹配。G0 v3 实际核查 15 份报告、8 类检查，覆盖开发数据和基线；其中没有按 accession 锁定最终研究的检查。这一历史验收不能为任何一个新研究证明未读。直接使用的三个 RK37 源模型只在 Mohammad16 拟合。研究单位为一项外部研究，三个重复都属于它。[原始研究](https://pubmed.ncbi.nlm.nih.gov/30899024/) · [GEO 元数据](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE109734)

**研究对象与测量。** 仅分析天然酿酒酵母核基因的相对核糖体占据。原作者的差异分析使用逐基因总计数。位点测评从三个公开的单端文库重新生成，各重复单独处理。采用 sacCer3/R64 注释的剪接 CDS 与两侧各 18 nt 基因组序列；按系统 ORF 标识匹配。去掉接头，保留 26–30 nt 片段。以同一参考中的非编码 RNA 为干扰序列，保留唯一、正向的编码转录本最佳命中（Bowtie1，全段最多 1 个错配、最佳等级唯一），按 5′ 端 +15 nt 投影 A 位点并计入其所在密码子。报告各重复长度分布、映射、三个读框、覆盖筛选和共有基因数。若校准侧的第 0 框不占优势、映射身份不清或共有数据不足以形成配对区间，保留数据质量结果，外部可重复性判为无法解释。位点定位和覆盖定义针对该规范，不能单独证明绝对延伸速率。[GEO 作者处理说明](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM2958782) · [固定 A 位点窗口的来源](https://doi.org/10.1093/nar/gkz1074)

**筛选与划分。** 完整、可解码且长度为 3 的整数倍的核 CDS；统计时按冻结的 E1 口径使用每个重复内计数 > 0.5 的位点、全 CDS 正覆盖率 > 0.60、用正位点计数均值归一化、屏蔽起始 5 个和末尾 4 个密码子。对全部参考 ORF ID 排序，再用 NumPy default_rng(20261203) 随机排列，前 floor(N/2) 个为校准侧，其余为留出侧。参考划分先于计数筛选；三个重复共用划分，主分析用全部重复均有资格的基因。保留逐重复入选数量。校准侧以等基因权重估计常数及有非负斜率的仿射模型，主比较使用 RK37 三个冻结种子（1234、2345、3456）的 position_raw_unanchored 输出。该预测器同时含当前密码子和位置特征。无重新选模型、种子或参数的自由度。

**统计与判决。** 对每个留出基因先求位点均方误差，再求常数减仿射的差值。三个源种子和三个实验重复均等权。报告绝对差、相对常数的下降百分比、获益基因比例和三个重复的平均差。配对 bootstrap 20,000 次，从校准基因和留出基因各自有放回抽样，每次重新估计常数及两个仿射参数；在同一侧的所有种子及重复使用相同抽样索引。取 2.5% 和 97.5% 分位数，区间条件于此研究和三个供测重复。只有在质量检查可解释、总体区间下界 > 0 且三个重复的点估计均 > 0 时判为方向重现。其他情况如实报告为证据未满足或测量不可判。实际应用阈值未设定；0.13% 不作为新研究的通过线。

**执行记录。** 原始读段、参考、比对汇总和主要数值产物落在 teams 的 a10/e1/gse109734_v1 下，代码与版本记录位于 /home/codonflow-a10-e1-gse109734。比对为测序数据预处理；被冻结源模型的推断、仿射拟合及重采样使用 CUDA，若 CUDA 不可用则记录失败。复核优先比对既有 E1 预测的特征与留出统计，以及从逐基因结果独立重算的总体效应。图表和稿件按实际结果更新。
