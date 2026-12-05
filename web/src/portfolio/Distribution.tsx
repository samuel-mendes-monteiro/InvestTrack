import { useState } from 'react'
import { Cell, Pie, PieChart, Sector } from 'recharts'
import { sumDecimals } from '../format'
import { usePrivateFormat } from '../privacy'

// The donut's own palette (--cat-1…8 in tokens.css, stepped for light and dark).
// Order matters: each neighbour, the last and first included, stays apart for
// colour-blind readers. A 9th item never gets a new hue: it goes into "Outros".
const COLORS = Array.from({ length: 8 }, (_, i) => `var(--cat-${i + 1})`)
const OTHERS = 'var(--cat-other)'
const MAX_SLICES = COLORS.length

const SIZE = 188
const INNER = 72
const OUTER = 86 // a thin ring: the colour is the data, the centre carries the figure
const GROW = 4 // how much the slice under the mouse sticks out

export type Slice = { name: string; value: string }

/**
 * Donut of where the money is, with a legend that carries the exact values.
 * The biggest slices get their own color; the rest are grouped as "Outros",
 * since 20 thin slices can't be told apart.
 *
 * Hovering a slice or its legend row puts it in focus: it grows, the others
 * fade, and the center shows its share instead of the total. The center, not
 * a floating tooltip: it never covers the donut, and it is always in the same place.
 */
export function Distribution({ slices }: { slices: Slice[] }) {
  const { brl } = usePrivateFormat()
  const [active, setActive] = useState<number | null>(null)

  // Number() only to draw and to show shares: a pixel or a rounded 12,3% can't
  // be wrong by a cent. Every amount shown is still the API's exact string.
  const sorted = [...slices].sort((a, b) => Number(b.value) - Number(a.value))
  const total = sorted.reduce((sum, s) => sum + Number(s.value), 0)
  if (total <= 0) return <p className="muted">Sem cotações para montar o gráfico.</p>

  const shown = sorted.slice(0, sorted.length > MAX_SLICES ? MAX_SLICES - 1 : MAX_SLICES)
  const rest = sorted.slice(shown.length)
  const data = shown.map((s, i) => ({ name: s.name, amount: brl(s.value), size: Number(s.value), color: COLORS[i] }))
  if (rest.length) {
    const amount = sumDecimals(rest.map((s) => s.value))
    data.push({ name: `Outros (${rest.length})`, amount: brl(amount), size: Number(amount), color: OTHERS })
  }
  const share = (size: number) => `${((size / total) * 100).toFixed(1).replace('.', ',')}%`
  const focus = active == null ? null : data[active]
  const faded = (i: number) => active != null && i !== active

  return (
    <div className="distribution" onMouseLeave={() => setActive(null)}>
      <div className="donut">
        <PieChart width={SIZE} height={SIZE} aria-hidden="true">
          <Pie
            data={data}
            dataKey="size"
            nameKey="name"
            innerRadius={INNER}
            outerRadius={OUTER}
            // Slices are parted by a hairline in the page's colour, not by gaps.
            stroke="var(--bg)"
            strokeWidth={data.length > 1 ? 2 : 0}
            isAnimationActive={false}
            onMouseEnter={(_, i) => setActive(i)}
            shape={(props) => (
              <Sector
                {...props}
                outerRadius={props.index === active ? OUTER + GROW : OUTER}
                fillOpacity={faded(props.index) ? 0.35 : 1}
                className="donut-slice"
              />
            )}
          >
            {data.map((d) => (
              <Cell key={d.name} fill={d.color} />
            ))}
          </Pie>
        </PieChart>
        {/* Exact sum of the API strings, not of the Numbers drawn above. */}
        <div className="donut-center" aria-hidden="true">
          {focus ? (
            <>
              <span className="donut-label">{focus.name}</span>
              <strong className="donut-figure">{share(focus.size)}</strong>
              <span className="donut-note">{focus.amount}</span>
            </>
          ) : (
            <>
              <span className="donut-label">Total</span>
              <strong className="donut-figure">{brl(sumDecimals(slices.map((s) => s.value)))}</strong>
              <span className="donut-note">
                {slices.length} {slices.length === 1 ? 'item' : 'itens'}
              </span>
            </>
          )}
        </div>
      </div>
      <table className="legend" aria-label="Distribuição">
        <tbody>
          {data.map((d, i) => (
            <tr key={d.name} className={faded(i) ? 'faded' : undefined} onMouseEnter={() => setActive(i)}>
              <td className="legend-name">
                <span className="swatch" style={{ background: d.color }} />
                <span className="legend-text">{d.name}</span>
              </td>
              <td className="num legend-share">{share(d.size)}</td>
              <td className="num legend-amount">{d.amount}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
