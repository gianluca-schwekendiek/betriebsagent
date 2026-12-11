/**
 * Short names of model IDs (decision 0041, 11.12.2026): "eu.amazon.nova-2-lite-v1:0" becomes a small
 * EU badge and "nova-2-lite-v1:0", with the provider in grey; the full ID stays as a tooltip. The same
 * model can run on Bedrock and on Vertex AI (decision 0062), the provider tells them apart.
 */

export type ModelParts = { name: string; provider: 'Bedrock' | 'Vertex' | null; eu: boolean }

// Geographic prefixes of Bedrock inference profiles; a model without one runs in the region of the
// call, which is Frankfurt (decision 0052).
const GEO = new Set(['eu', 'us', 'us-gov', 'apac', 'jp', 'au', 'ca', 'global'])

export function modelParts(id: string): ModelParts {
  if (id === 'scripted') return { name: 'Testmodell', provider: null, eu: false }
  const vertex = /^vertex:([a-z0-9-]+):(.+)$/.exec(id)
  if (vertex !== null) return { name: vertex[2] ?? id, provider: 'Vertex', eu: vertex[1] === 'eu' }
  const parts = id.split('.')
  const geo = parts.length > 2 && GEO.has(parts[0] ?? '') ? parts[0] : null
  const rest = geo === null ? parts : parts.slice(1)
  // The vendor (amazon, anthropic, mistral, openai, ...) is dropped; dots of the name stay.
  const name = rest.length > 1 ? rest.slice(1).join('.') : id
  return { name, provider: 'Bedrock', eu: geo === 'eu' || geo === null }
}
