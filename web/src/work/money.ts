import type { Currency, DayCosts } from '../api/client'

/**
 * Model costs in the currency a person chose (11.12.2026). Stored are US dollars; euro needs the rate
 * an admin keeps on the settings page. Without a rate, the costs stay in US dollars.
 */
export interface Money {
  currency: Currency
  /** Euro for one US dollar, null without a rate. */
  rate: number | null
  /** The amount in the shown currency. */
  amount: (usd: number) => number
  format: (usd: number | string) => string
  symbol: string
}

function formatter(currency: Currency, value: number): Intl.NumberFormat {
  // Small amounts keep their digits, so 0,000044 $ is not 0,00 $ and 0,0123 $ not 0,01 $.
  const digits =
    value > 0 && value < 0.01
      ? { maximumSignificantDigits: 2 }
      : value < 1
        ? { minimumFractionDigits: 2, maximumFractionDigits: 4 }
        : { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  return new Intl.NumberFormat('de-DE', { style: 'currency', currency, ...digits })
}

export function money(chosen: Currency, costs: DayCosts | null | undefined): Money {
  const rate = costs?.eur_per_usd === null || costs?.eur_per_usd === undefined ? null : Number(costs.eur_per_usd)
  const currency: Currency = chosen === 'EUR' && rate !== null ? 'EUR' : 'USD'
  const amount = (usd: number) => (currency === 'EUR' && rate !== null ? usd * rate : usd)
  return {
    currency,
    rate,
    amount,
    format: (usd) => {
      const value = amount(Number(usd))
      return formatter(currency, value).format(value)
    },
    symbol: currency === 'EUR' ? '€' : '$',
  }
}
