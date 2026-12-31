import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import LoadingSkeleton from '../components/LoadingSkeleton'

function formatDate(value) {
  const normalized = typeof value === 'string' && !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)
    ? `${value}Z`
    : value
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString()
}

function Metric({ title, value, description }) {
  return <article className="metric-card"><span>{title}</span><strong>{value}</strong><small>{description}</small></article>
}

export default function OperationsDashboard({ token }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      setData(await api.operationsDashboard(token))
    } catch (reason) {
      setError(reason.message)
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => { refresh() }, [refresh])

  if (loading) return <LoadingSkeleton cards={3} label="Loading operational health" />

  return (
    <div className="operations-stack">
      {error && <div className="error" role="alert">Operations data could not be loaded. {error}</div>}
      {data && <>
        <section className="card">
          <div className="card-heading-row"><div><p className="eyebrow">OPERATIONAL HEALTH</p><h2>{data.scope === 'platform' ? 'Platform overview' : 'Your organization overview'}</h2><p className="muted">Updated {formatDate(data.observed_at)} · Stuck threshold: {data.stuck_threshold_hours} hours</p></div><button type="button" className="btn-ghost" onClick={refresh}>Refresh</button></div>
          <div className="metric-grid">
            <Metric title="Open workflow items" value={data.stuck_workflow_count} description="Open for longer than the threshold" />
            <Metric title="Failed FHIR syncs" value={(data.fhir_sync_counts.FAILED || 0) + (data.fhir_sync_counts.PERMANENT_FAILED || 0)} description="Retries and permanent failures" />
            <Metric title="Pending FHIR syncs" value={data.fhir_sync_counts.PENDING || 0} description="Waiting to synchronize" />
          </div>
          <div className="operations-health-grid">
            {Object.entries(data.service_health || {}).map(([service, status]) => <div className="operations-health-item" key={service}><span>{service.toUpperCase()}</span><strong className={`health-${status}`}>{status.replaceAll('_', ' ')}</strong></div>)}
          </div>
        </section>

        <section className="card">
          <div className="card-heading-row"><div><p className="eyebrow">WORKFLOW QUEUE</p><h2>Items needing attention</h2></div></div>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Workflow reference</th><th>Current stage</th><th>Age</th></tr></thead>
            <tbody>
              {(data.stuck_workflows || []).map((item) => <tr key={item.workflow_id}><td><code>{item.workflow_id}</code></td><td>{item.status.replaceAll('_', ' ')}</td><td>{item.age_hours} hours</td></tr>)}
              {data.stuck_workflows?.length === 0 && <tr><td colSpan={3} className="muted">No workflow items exceed the stuck threshold.</td></tr>}
            </tbody>
          </table></div>
        </section>

        <section className="card">
          <div className="card-heading-row"><div><p className="eyebrow">FHIR SYNCHRONIZATION</p><h2>Recent failures</h2></div></div>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Resource</th><th>Status</th><th>Failure category</th><th>Attempts</th><th>Last update</th></tr></thead>
            <tbody>
              {(data.recent_fhir_failures || []).map((item, index) => <tr key={`${item.resource_type}-${item.updated_at}-${index}`}><td>{item.resource_type}</td><td>{item.status.replaceAll('_', ' ')}</td><td>{item.error_category || 'Uncategorized'}</td><td>{item.attempt_count}</td><td>{formatDate(item.updated_at)}</td></tr>)}
              {data.recent_fhir_failures?.length === 0 && <tr><td colSpan={5} className="muted">No recent synchronization failures.</td></tr>}
            </tbody>
          </table></div>
          <p className="field-note">Patient identifiers, clinical payloads, and raw error messages are intentionally excluded from this operations view.</p>
        </section>
      </>}
    </div>
  )
}
