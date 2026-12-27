# 高股息率组合的 A 股权益分派

截至 2026 年 12 月 25 日，按各股票首次出现的日期起查。5 只股票共 **26 次现金分红**，均按 A 股实际每股税前金额记录。按[四次配置](../../../dot记录/老倌慢谈_雪球自建组合与高股息调仓.md)次日执行，登记日仍持仓时可计 22 次。海螺水泥在 2025 年 5 月调出，之后 4 次留给继续持有的对照。雪球五粮液 2025 年 12 月 18 日和陕西煤业 2026 年 6 月 26 日的重复卡各计一次。

| 股票及新浪分红配股页 | 起查日 | 实施次数 | 全窗每股合计（元） | 跟随四次配置时持有的分红次数 |
|---|---|---:|---:|---:|
| [600585 海螺水泥](https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/600585.phtml) | 2020-10-27 | 8 | 8.63 | 4 |
| [000333 美的集团](https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/000333.phtml) | 2021-05-18 | 8 | 17.101479 | 8 |
| [601318 中国平安](https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/601318.phtml) | 2025-05-08 | 4 | 5.30 | 4 |
| [000858 五粮液](https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/000858.phtml) | 2025-07-14 | 3 | 8.3266852 | 3 |
| [601225 陕西煤业](https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/601225.phtml) | 2025-07-14 | 3 | 1.006 | 3 |

## 口径与容易出错的地方

[逐笔分红表](dividends.csv)的来源列链接到巨潮资讯各公司实施公告。26 次的股权登记日均为除息前一交易日，现金发放日均与除息日相同。按登记日收盘在册股数计算，除息日买入不计该次分红。税前金额未按投资者身份、持有期或账户规则调整，亦未核实券商具体入账时刻。

- [美的 2021 年更正公告](https://static.cninfo.com.cn/finalpage/2021-05-26/1210091871.PDF)涉及现金发放年份，使用[更新后的实施公告](https://static.cninfo.com.cn/finalpage/2021-05-26/1210091870.PDF)。与[2022 年实施公告](https://static.cninfo.com.cn/finalpage/2022-05-27/1213516434.PDF)分别按每十股 16.005847 元和 17.008943 元处理。
- [五粮液 2026 年实施公告](https://static.cninfo.com.cn/finalpage/2026-07-10/1225417855.PDF)对参与分配股东每十股派 25.796852 元。因回购账户股份不参与分配，计算除息参考价时按总股本折算的每股金额与普通股东实际获得的 2.5796852 元不同。
- [登记日与交叉核对表](registrations.csv)含公告文件 SHA-256、[东方财富分红送转](https://data.eastmoney.com/yjfp/)及新浪税前每十股数值。按代码在东方财富 `RPT_SHAREBONUS_DET` 查询已实施记录，比较除息日、登记日和每十股分红。新浪上述三笔显示精度较低，采用与实施公告一致的完整精度。
- 在这些起止日期内，新浪配股表及两套分红送转表未列出配股、送股或资本公积转增。另查巨潮资讯各代码的送股、转增、配股、拆股、缩股公告，未见需要调整在手股份数量的事件。美的检索命中的分拆子公司材料不改变母公司股票的持股数量。该项核查限公开披露，未还原个人税单、分红到账后的再投资或账户流水。

从仓库根目录运行 `python3 followup/highdiv/evidence/check.py`，离线核对事件数、登记日和各项金额。加 `--pdf` 可用 curl 逐一下载 26 份实施公告至内存并校验哈希。
