# V9.0 融合版 操作与交付

在本轮工作目录操作，S 指向本技能的 scripts 目录。用 Python 3.10+ 与 Pillow。以下为命令参数示例，替换路径与单品键。真实材料与用户资料放在当前用户的工作目录，不写入安装包。失败不能自签、绕开或伪造记录。

## 每套一个记录

运行 `python "$S/design.py" mark events.jsonl start`。在 selection、design、render、hair、repair、outfit、white、final、saved 分别记实际节点。注明使用的原照、缓存命中、等待、返工原因及计数，使用 --note 和已存在的 --package 路径。没有的步骤不要补造。只有审核完、保存完成才记 saved。新故障或用户纠错记 revoked 和 feedback；额度或必要原件受阻记 blocked。新进度存放同一位置，确保恢复时能找到。中断和投诉的 note 写位置、原因、已完成阶段、下一步和材料目录。用户重新要求继续、执行条件恢复时运行 `python "$S/design.py" resume events.jsonl`，检查全部未决项、原照、对应上一阶段 check 和文件，再记 resumed。事件只记录事实，不调度后台任务。不以开始到最后事件的时长代替完成耗时。

## 造型与方案审查

先按 [整套选款](selection.md) 从 draft.json 生成 UTF-8 的 plan.json，局部修改用 edit，不能以缺少选款记录的旧方案直接启动新交付。所有设计说明填写具体观察。每个单品以唯一且固定的小写英文键关联真实来源和图片，补齐所有实际上身件。字段如下。

| 字段 | 内容 |
|---|---|
| mode、budget | style、top50 或 wardrobe。平替预算用数字，不限为 null。衣橱可略预算 |
| show_sections | 默认省略或 []。仅用户在本轮完整试穿中明确要求额外展示时，按需填入 hair、review、white 的字符串数组。衣橱不含 white。每轮从空列表开始，不能因上次展开、要求完整交付或选项 G 而开启 |
| scene、weather、preferences | 场景、气温依据和限制、本人偏好与纠错。没有历史可写“首次试穿，无历史反馈” |
| concepts、choice、choice_reason | 新套按选款脚本生成路线和单件对照、零起始胜出下标与理由。C 微调写两个单点做法 |
| selection | 新套保留已排序依据。微调保留原方案和非目标实图指纹，不能修改历史基线 |
| aesthetic | 对象，style、fit、palette、material、proportion、coherence 分别写风格依据、体型、配色、材质、比例、整体协调 |
| hair | 对象，baseline、now、future、selected、reason、maintenance 是原型、当前可做、未来选项、定款名、选择依据和维护。action 取调整、保留、留长预览、回退之一 |
| recent | 最近三套优先的数组，每项含 brands 字符串列表及 signature。能复核时一并填 shape 和 families。首次用 []。用同一种说法描述主搭品类、轮廓和鞋型，不用 SKU 代替 |
| signature | 本套 Top50 必填。若品牌组合或轮廓重复，先换构思。确需保留时用 novelty 说明实质差异，若全是母表重叠品牌则用 outside_reason 说明表外为何不宜 |
| items | 对象，如 {"coat":{"label":"夹克","type":"短夹克","brand":"品牌原名","source":"可核来源定位","area":"torso_thigh","feature":"素面朝外、尖领和双贴袋"}}。每件写真实依据，含颜色和关键结构。部位 label 唯一，area 取 face、hand、torso_thigh、feet。常规商品品牌无证据写“未核验”，G 顶层用 gender 指定 men 或 women，逐件用 board 指定 men、women、jewelry_watch、shoes_bags，按实际品类核品牌，母表重叠另写 difference。自有件加 owned 为 true，衣橱可不写品牌；仅衣橱已有明确文字说明可标 text_only 为 true，并以说明文件代参考图 |

G 执行 `python "$S/design.py" pool --summary` 检查四榜。仅查表外名单时才用 --outside。原榜主件兼查母表内外品牌，扩展榜另核具体款。详见 [G 选款](selection.md)。检查原上传、方案和真实单品，执行下列命令，每件各传一次 --reference。

```bash
sources=(--plan plan.json --original upload/front.jpg --reference coat=coat.png --reference shoes=shoes.jpg)
python "$S/design.py" prepare "${sources[@]}" --out design-review.json
# 独立 C 亲自检查后在模板填写 reviewer_id、independent、observed 和 status，保留指纹。
python "$S/design.py" prepare "${sources[@]}" --decision design-review.json --author-id maker
```

C 只在实际独立审过方案、个人适配、发型、真实各款和差异后写 independent 为 true、具体观察及 PASS。FAIL 退回相应角色，PENDING 补证。decision 校验通过才进入生成。方案或实物变更重新开版。局部修复不改设计即可保留该次方案结论。

## 上身和最终整包

从新读取的原照确认 regions.json，face 覆盖整个发顶、脸和下颌，hand 覆盖整只可见手和腕袖，torso_thigh 覆盖领口至大腿，feet 覆盖双脚和裤脚。每个值为原图像素 [左,上,右,下]。增设需要的局部框。登记投诉用 --issue 'hand:食指末节弧度' 等，每项重复传入。支持 hand、hair、face、feet、torso_thigh、full、delivery、white，后两种仅整包使用。每轮沿用所有相关问题，注明修复结果。源图遮挡写原因，禁止把新增缺失解释成源照限制。

```bash
base=(--source-dir upload --source-name front.jpg --expected-source-sha "$ORIGINAL_SHA" --candidate fit.png --regions regions.json --author-id maker --hand-method unmodified_source --plan plan.json --design-review design-review.json --reference coat=coat.png --reference shoes=shoes.jpg)
python "$S/review_gate.py" prepare "${base[@]}" --stage outfit --out upper1
# C 在本轮目录独立填写 c-review.json 后
python "$S/review_gate.py" check --package upper1/package.json --review upper1/c-review.json
# 通过后才制作白底。用最终文件写好完整待发 Markdown，按下述格式交审。
python "$S/review_gate.py" prepare "${base[@]}" --stage final --out final1 --outfit-package upper1/package.json --outfit-review upper1/c-review.json --white-reference coat=w-coat.png --white-reference shoes=w-shoes.png --evidence white_board=board.jpg --evidence compare_actual=real.jpg --evidence delivery=delivery.md
# C 对当前整包重新填写报告后
python "$S/review_gate.py" check --package final1/package.json --review final1/c-review.json
```

ORIGINAL_SHA 是从登记原上传取得的 SHA256。仅确实未动原手才用 unmodified_source；原照前景合成用 source_matte 和逐份 --hand-asset 路径。附加对照用 --evidence compare_名称=路径。自定义人脸对照用 compare_face_final，否则以本次自动生成的 face-native.png 为准。两次提交时上身材料须一致。衣橱最终只追加 delivery，去掉白底及品牌材料。各轮用新目录。若命令在准备时已报告正文问题，先修好再建新目录，勿覆盖旧版。

### C 填写当前模板

实际核验后填写本人 reviewer_id、independent、overall、每项 status、observed 和 evidence 列表，保持模板绑定值。证据用 package.json 的 files 键名。禁止复制空泛套话、整份文件清单通填或程序填 PASS。上身和最终都要独立回看。逐项最低证据如下，涉及其他图另加。

- 上身与最终阶段都单列 skin_realism，引用 original、candidate、compare_face、compare_full，最终另含 compare_face_final。记录原照与本版在皮肤质感、反光和眼周等处的具体对照。五官相似不代表肤质合格。
- source_visual 用 original、candidate、compare_full。face 用 original、compare_face。hair 用 original、compare_face、compare_full、plan。
- proportions_background 用 compare_full、compare_torso_thigh、compare_feet。pose 用 compare_full、compare_hand、compare_feet。junctions 用 compare_face、compare_hand_4x、compare_torso_thigh、compare_feet。
- garments 用 candidate、compare_torso_thigh、plan。每件 item_reviews 用该件键、candidate、对应 compare_区域名。hand_restoration 用 original 和两张手部并排。手部各项用 compare_hand、compare_hand_4x，整体动作另用 compare_full。
- issue_resolutions 引用 candidate 和问题区域对照，手用 compare_hand_4x，头发用 compare_face，正文用 delivery，白底用 white_board。unobservable_limits 列明原本不可见范围。
- 最终 white_images 用 white_board 及所有 white_单品键。white_item_reviews 逐件引用原实图键及对应 white_键。delivery_complete 用 delivery、compare_face_final、candidate、plan，非衣橱加 white_board、compare_actual。
- 只有 C 实际确认、所有必要项 PASS、脚本返回 ALLOWED_RECORDS_ONLY 且没有新投诉或材料变更，才按阶段继续。返回值仅验证记录。脚本不可用先恢复依赖，不得跳过独立审核。

## 正文格式

将内部审核包与实际可见正文分开。完整保留上面的审查步骤和所需材料。delivery.md 只放实际待发的文字与图片链接，C 同时核对未展示的内部材料。公开结果不附发型卡、质检结论表、手部核验链接、白底合集或逐件白底图。仅保存公开交付图为本次用户可见文件。内部资料留在工作区。心愿单沿用同一展示范围。旧版已签记录仅用于回看，不能作为新交付模板。


排版时可先运行 `python "$S/delivery.py" plan.json delivery.md` 查漏。此命令仅检查草稿，正式放行还需核实际文件及 C 独立审核。

按下列顺序用 Markdown 二级标题各一次，默认不加章节编号，末尾只使用固定 A–H 选项卡。图文放正文，链接用最终可访问的绝对 sandbox 路径，保存前后核字节和可见性。版本、造型与个人表述按当轮写，别留占位。可选商业信息写“未核验”。修复历史用“首版…已修复”并与当前结论分开。任何当前必要项未解决不得发布。只引用真实图源，未核购买入口不挂。

1. 搭配思路。风格、场景、体型、剪裁、色彩和品牌依据。
2. 本人全身试穿。版本及返工位置，内嵌一张 candidate。
3. 人脸并排比对。左右说明，内嵌一张 compare_face_final。
4. 品牌真款单品表。表头“部位 | 品牌·品名 | 货号/色号 | 官网价 | 尺码建议 | 渠道/链接”。部位与 label 一致，第二列包含原样 brand 与 type。新 G 方案在第二列逐件加且只加一个来源，如 〔原榜·男装〕、〔原榜·女装〕、〔原榜·珠宝腕表〕、〔原榜·鞋包〕或 〔扩展榜·X2A〕。调用 P/X 目录款需在第二或第三列保留 model 原文，系列名放第二列，实际货号未知仍写未核验。旧档微调冻结且无榜别的只标〔历史保留〕。
5. 品牌真实同款全貌图。内嵌一张 compare_actual 实物全貌合集。
6. 平替预算及搜款表。写“目标预算 ¥金额”和“实际分摊合计 ¥金额”。表头“部位 | 款式 | 分摊价 | 搜款关键词 | 尺码建议”。不限预算可写“未分摊”。逐件金额须与已审 allocation 一致，分摊上限不代表报价。
7. 下一步。把 [固定 A–H 选项卡](next_steps.md) 原文放在最后一节。标题与完整说明均保留。可用 `python "$S/choices.py" >> delivery.md` 追加到空的「下一步」标题下。不要额外加说明、删改、换序或回用数字菜单。历史数字菜单仅可用于复核旧档案。

自有衣橱改用以下标题顺序，盘点列出主搭各 label，保留相同的本人、发型和独立检查标准。

衣橱盘点 → 搭配思路 → 备选组合 → 本人全身试穿 → 人脸并排比对 → 下一步。缺口在盘点内标「待补」，不得当成已有物品。末节同样逐字使用固定 A–H 选项卡。


### 仅本轮点名展示

单独索取其中一项时只给该项，不触发整套试穿。完整试穿额外点名时，按 show_sections 仅加入指定项。发型卡和质检报告按此顺序置于人脸及原款信息之后、预算表之前，白底搜款图放在预算表之后、菜单之前。衣橱的额外项放在菜单之前。额外栏目按下述标准验收。

- hair 对应发型设计方案卡。用原样 action 和 selected，写本人依据、领口、长度、发顶、方向、纹理、原生发色或授权颜色、造型品、时间、原因、实际效果及给理发师的具体剪吹话术。
- review 对应独立质检报告。人脸表首列“人脸部位”，服装表首列“单品”，逐件用 label。列原貌、比例、服装、发型、姿态五项结论，整手指尖、指宽、指缝、袖口与其他接缝、返工及遮挡限制。
- white 对应平替白底搜款图。内嵌 white_board，另给每件单独的普通图片链接，文件名含本件 label。每个文件与审核材料一致。
