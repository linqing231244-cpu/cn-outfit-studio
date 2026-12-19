# 市场研究增量模块

主版本仍为 V9.0。通过 trend_index.json 确认研究日期、缺口和平台边界。只为新搭配提供辅助候选，禁止把周报当作长期偏好、品牌入榜条件、已审图或成交证据。仅收到周报才更新，不启动后台采集。所有相对命令从完整安装目录运行。数据库单独压缩包须与原安装目录合用。

## 读取

- python scripts/market.py suggest 14 --season 冬 --palette C12
- python scripts/market.py suggest 11 --custom 藏蓝 米白 酒红
- python scripts/market.py suggest 10 --palette 都市机能
- python scripts/market.py check

先按本人性别、净体围度与服装余量、场合、授权、城市和天气确定需要。实温与体感分开，低温有风提高防风层，湿冷查面料与鞋面耐湿，闷热优先轻薄透气，室内久坐或冷热切换使用可脱层，个人怕冷和户外时长调整保温。同月不同城市独立处理。四季储备按实际体感筛选，季节参数仅初筛，历史材料保留日期。资料不足沿用原天气假设披露。

只认 ../style_master_table.json 的 no 和名称。../style_guides.json 的旧 styleNo 不能直接关联，旧 11 为日系、14 为嘻哈。style_candidates 保留边界、别名与观察优先级。配色对所有风格开放，用户覆盖优先，指定配色覆盖公式默认 palette。先看面料和版型，不用营销标题定性。fabric_catalog 的 actual_composition 留空，单品以成分标和官方依据回填 actual_fabric。视觉、营销与化纤仿材分开。已有产品、品牌和原有 G 库仍为原路径，不能凭观察名单授予资格。H 不查新品。轨道一原款参考不受平替上限影响，轨道二全部新增件按预算分摊，明确要求限价购买原款时执行原购买约束。

## 周报增量

1. 固定上一版只读快照。核报告编号、日期、原始链接、统计期、平台、单位和授权。按 trend_index.platforms 单独取证。估算、内容互动、GMV、付款人数、累计销量不进成交快照。未核报告只存周报缺口。历史来源不得静默覆盖。
2. 在新副本追加 sources 和 weekly_reports。先查正式名称、中英文别名、品牌实际主体及旧条目。按稳定编号、原名和语义查重，修改关联而非重建母表。AP 等短名先消歧。新趋势只在 watch 观察。维护公式、配色、面料及品牌观察，变更须写来源或标编辑建议。
3. 商品按 verified_products.template 填全。未知用 null，历史数组无记录用 []。product_id 必须稳定且区分平台、款号、颜色和 SKU。引用原商品库身份，不复制全库。类型储备只在 product_candidates.types。候选与合格记录按 ID 互斥，迁移时保留来源与历史。L0 线索，L1 待核，L2 须核商品身份、官图同款同色 SKU、实图、母表匹配及原质检证据，L3 还需官方销量及真实排名范围和区间的可追溯凭据。qc_evidence 用 identity、same_color_sku、actual_image、style_match、original_gate 对应证据定位。商品认证不能代替本轮独立审核或当前在售验证。L2 不报畅销。不得自动升级。
4. 更新价格、价格日期、币种、在售、链接状态与核验日期，按日期追加 price_history、sales_history、rank_history。下架或失效标记 availability 和 link_status，禁止挂购买链接，历史保留。没有复核不得沿用上周在售结论。L3 的当前排名索引与商品逐一对应，失效先归档原快照与排名，撤销当期资格。
5. python scripts/market.py sales90 windows.json YYYY-MM-DD。输入为已选的官方窗口数组，日期含首尾。优先单段90天，否则同品连续三个30天。每行含 id、product_id、sku、color、platform、scope、metric（成交件数）、unit（件）、basis（支付、退款规则等）、source_id、evidence、start、end、sales、verified、official、estimated。淘宝联盟另需 authorized 为真，scope 格式为“淘宝联盟覆盖/具体范围”。来源变更先人工核对。窗口不重叠也不能留空档。输出 rank 为空，不能凭三个排名推导90天排名。仅在获得完整同范围数据或官方榜后按性别、风格、季节、品类发布，最多20件，不足不补。禁止将联盟当全站。
6. python scripts/market.py diff 上版市场目录。检查差异，写新增、保留、观察、淘汰、全部路径及版本至 changelog，保留历史。实际淘汰需要独立证据；单次热点不得删母表。第一期只建基线。运行 check、python scripts/market_test.py，重放原排序、交付和质检测试，人工查来源与实物，再提交。脚本只能核字段与关系，不能证明交易、授权或图片真实。未通过保留旧版。
