import type { RecipeMatchItem, RecipeMatchSummary, SubstitutableIngredient } from '../api/client'
import { MATCH_ITEM_STATUS_LABELS, ROLE_LABELS, formatQuantity } from '../recipeLabels'

interface MatchGroupProps {
  title: string
  items: RecipeMatchItem[] | SubstitutableIngredient[]
  emptyText: string
  showSubstitutes?: boolean
}

function hasSubstitutes(
  item: RecipeMatchItem | SubstitutableIngredient,
): item is SubstitutableIngredient {
  return 'substitutes' in item
}

function MatchGroup({ title, items, emptyText, showSubstitutes = false }: MatchGroupProps) {
  return (
    <section className="match-group" aria-label={title}>
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="helper-text">{emptyText}</p>
      ) : (
        <ul className="match-list">
          {items.map((item) => (
            <li className="match-item" key={`${title}-${item.ingredient_id}`}>
              <div className="match-item-main">
                <strong>{item.canonical_name}</strong>
                <span className="badge badge--role">{ROLE_LABELS[item.role]}</span>
                <span className={`badge badge--match-item-${item.status}`}>
                  {MATCH_ITEM_STATUS_LABELS[item.status]}
                </span>
              </div>
              <p className="helper-text">
                需要 {formatQuantity(item.required_quantity, item.unit)}
                {item.amount_text ? `（${item.amount_text}）` : ''}
                {item.inventory_quantity !== null
                  ? ` · 现有 ${formatQuantity(item.inventory_quantity, item.inventory_unit)}`
                  : ''}
              </p>
              {showSubstitutes && hasSubstitutes(item) && item.substitutes.length > 0 && (
                <p className="helper-text">
                  可用替代：
                  {item.substitutes.map((substitute) => substitute.canonical_name).join('、')}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function RecipeMatchDetails({ summary }: { summary: RecipeMatchSummary }) {
  return (
    <div className="match-breakdown">
      <MatchGroup
        title="已拥有"
        items={summary.matched_ingredients}
        emptyText="暂无直接满足的食材。"
      />
      <MatchGroup
        title="缺少必需食材"
        items={summary.missing_required_ingredients}
        emptyText="必需食材没有缺失或不足。"
      />
      <MatchGroup
        title="缺少调味料"
        items={summary.missing_seasonings}
        emptyText="调味料没有缺失或不足。"
      />
      <MatchGroup
        title="缺少可选食材"
        items={summary.missing_optional_ingredients}
        emptyText="可选食材没有缺失或不足。"
      />
      <MatchGroup
        title="需要确认"
        items={summary.needs_confirmation_ingredients}
        emptyText="没有需要确认数量的食材。"
      />
      <MatchGroup
        title="可替代项"
        items={summary.substitutable_ingredients}
        emptyText="没有可用的已审核替代食材。"
        showSubstitutes
      />
    </div>
  )
}
