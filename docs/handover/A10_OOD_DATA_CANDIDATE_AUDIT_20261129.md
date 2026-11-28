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