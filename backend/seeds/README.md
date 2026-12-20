# 种子数据

## 文件

- `ingredients.json`：62 个标准食材、分类、默认单位和 70 个别名。
- `confirmed_ingredients.json`：用户在结构化界面明确确认后新增的标准食材；初始为空数组 `[]`，由确认 API 在创建食材/别名并保存库存时原子追加，导入种子时会与 `ingredients.json` 一并加载。
- `ingredient_substitutions.json`：人工审核过的食材替代规则；初始为空数组 `[]`，规则需逐条确认后填写。
- `recipes.json`：20 道已审核菜谱及其食材角色、用量和份数。

## 导入

```bash
docker compose exec backend python -m app.seed
```

也可以在配置好 `DATABASE_URL` 的环境中运行 `python -m app.seed`。导入器按食材标准名和菜谱名执行 upsert，可以重复运行而不产生重复记录。替代规则按 `(ingredient, substitute_ingredient)` 幂等 upsert，并删除种子文件中已移除的数据库规则；因此替代规则文件是该表的种子来源。

## 食材替代规则审核

`ingredient_substitutions.json` 中每条规则格式如下：

```json
{
  "ingredient": "被替代的标准食材名",
  "substitute_ingredient": "库存中可作为替代的标准食材名",
  "note": "替代说明与限制",
  "source_reference": "审核依据",
  "is_reviewed": true,
  "reviewed_by": "审核人",
  "reviewed_at": "2026-12-20T00:00:00Z"
}
```

- `ingredient` 是菜谱需要但库存缺失的食材；`substitute_ingredient` 是库存中已有的替代食材。
- 只有人工审核通过的规则才能设置 `is_reviewed: true`，且必须同时填写 `reviewed_by`、带时区的 `reviewed_at` 和 `source_reference`。
- 未审核规则可以保留为草稿，但不能填写审核人/审核时间，导入后也不会参与匹配。
- V1 替代关系只做提示，不自动换算数量、不扣减库存，也不保证适用于所有菜品；`note` 应写清适用限制。

## 人工审核要求

`curated` 菜谱只有在人工审核后才能标记为 `verified`。审核时请逐道检查：

- 食材名称都能映射到标准食材。
- 必需、可选、调味料的角色划分是否合理。
- 数量、单位和定性用量的表述是否正确。
- 份数、烹饪时间和菜谱名称是否清晰。
- 来源说明是否足以追溯。

审核通过后，在对应菜谱中：

1. 将 `verification_status` 改为 `verified`；
2. 填写 `reviewed_by` 和带时区的 `reviewed_at`；
3. 必要时补充 `source_reference` 或 `source_url`；
4. 重新运行导入命令并提交修改。

校验模型会拒绝没有审核人和审核时间的 `reviewed` / `verified` 菜谱，也会拒绝在 `draft` 菜谱上填写审核信息。

## 当前状态

`recipes.json` 中的 20 道菜谱已完成人工审核，全部为 `verified`，可以进入推荐池。审核人：`chunfeng-k`；审核时间：`2026-12-18T11:34:20Z`。当前来源说明是“项目初始种子（常见家常菜做法整理，经人工审核）”。

## 审核记录（2026-12-18 已通过）

| 菜谱 | 份数 | 必需食材 |
|---|---:|---|
| [x] 番茄炒蛋 | 2 | 西红柿、鸡蛋 |
| [x] 青椒肉丝 | 2 | 猪瘦肉、青椒 |
| [x] 鱼香肉丝 | 2 | 猪瘦肉、木耳、胡萝卜 |
| [x] 宫保鸡丁 | 2 | 鸡胸肉、花生米 |
| [x] 麻婆豆腐 | 2 | 豆腐、猪瘦肉 |
| [x] 红烧肉 | 3 | 五花肉 |
| [x] 可乐鸡翅 | 3 | 鸡翅、可乐 |
| [x] 清炒西兰花 | 2 | 西兰花 |
| [x] 蒜蓉菠菜 | 2 | 菠菜 |
| [x] 酸辣土豆丝 | 2 | 土豆 |
| [x] 地三鲜 | 2 | 茄子、土豆、青椒 |
| [x] 干煸豆角 | 2 | 豆角 |
| [x] 香菇青菜 | 2 | 香菇、白菜 |
| [x] 洋葱炒蛋 | 2 | 洋葱、鸡蛋 |
| [x] 紫菜蛋花汤 | 2 | 紫菜、鸡蛋 |
| [x] 冬瓜排骨汤 | 3 | 冬瓜、猪排骨 |
| [x] 西兰花炒虾仁 | 2 | 西兰花、虾仁 |
| [x] 洋葱炒牛肉 | 2 | 牛肉、洋葱 |
| [x] 蒜蓉金针菇 | 2 | 金针菇 |
| [x] 咖喱鸡 | 3 | 鸡腿肉、土豆、胡萝卜、洋葱 |
