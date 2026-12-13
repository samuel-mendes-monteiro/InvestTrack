import { useId } from 'react'

/**
 * A chart card's place while its numbers aren't final: same title and about
 * the same height, so nothing jumps when the chart arrives. The bar shows how
 * much of the history download is stored. No role="status" here: the pages
 * that wait on a download already announce it in their alert.
 */
export function ChartLoading({
  title,
  height = 280,
  progress,
}: {
  title: string
  /** The chart's height in px, to hold its space. */
  height?: number
  /** Share of the download stored, 0 to 1. Missing: not started or not known yet. */
  progress?: number | null
}) {
  const labelId = useId()
  const percent = Math.round((progress ?? 0) * 100)

  return (
    <div className="card chart-card" aria-busy="true">
      <div className="card-head">
        <h2>{title}</h2>
      </div>
      <div className="chart-loading" style={{ minHeight: height }}>
        <p className="muted" id={labelId}>
          {progress == null ? 'Calculando…' : `Baixando o histórico… ${percent}%`}
        </p>
        <div
          className="progress"
          role="progressbar"
          aria-labelledby={labelId}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
        >
          <div className="progress-fill" style={{ transform: `scaleX(${percent / 100})` }} />
        </div>
      </div>
    </div>
  )
}
