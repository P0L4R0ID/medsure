export function calculateVisitScenario(item, selection) {
  if (selection !== 'initial' && selection !== 'followup') return null
  const alternatives = item.flags?.find((flag) => flag.flag_type === 'context_needed')?.alternatives || item.alternatives || []
  const suffix = selection === 'initial' ? 'first_private' : 'followup_private'
  const tier = alternatives.find((option) => option.matched_id?.endsWith(suffix))
  if (!tier) return null
  const quantity = Number(item.quantity)
  const cap = Number(tier.reference_max)
  const billed = quantity > 1 ? Number(item.unit_price) : Number(item.total_price)
  const canCalculate = Number.isInteger(quantity) && quantity >= 1 && Number.isFinite(billed) && billed >= 0 && Number.isFinite(cap) && cap > 0 && (quantity === 1 || item.unit_price != null)
  return {
    ...tier,
    billed: canCalculate ? billed : null,
    excess: canCalculate ? Math.round(Math.max(0, billed - cap) * quantity * 100) / 100 : 0,
    canCalculate,
  }
}
