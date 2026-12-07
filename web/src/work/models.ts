import type { Models } from '../api/client'

/** The name of a model for people (decision 0054); without a known name its ID. */
export function modelLabel(models: Models | undefined, id: string): string {
  const known = [...(models?.choices ?? []), ...Object.values(models?.defaults ?? {})]
  return known.find((choice) => choice.id === id)?.label ?? id
}
