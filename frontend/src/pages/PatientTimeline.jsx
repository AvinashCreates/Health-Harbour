import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import LoadingSkeleton from '../components/LoadingSkeleton'

const FILTERS = [
  ['ALL', 'Everything'],
  ['LAB_ORDER', 'Lab orders'],
  ['REPORT', 'Reports'],
  ['PRESCRIPTION', 'Medicines'],
  ['CARE_REVIEW', 'Care reviews'],
  ['REFERRAL', 'Referrals'],
  ['DOCUMENT', 'Documents'],
]

function saveDownload(response, filename) {
  return response.blob().then((blob) => {
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  })
}

function displayDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString()
}

export default function PatientTimeline({ token }) {
  const [events, setEvents] = useState([])
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [filter, setFilter] = useState('ALL')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [timeline, updates] = await Promise.all([
        api.patientTimeline(token, {
          ...(filter !== 'ALL' ? { event_type: filter } : {}),
          start_date: startDate,
          end_date: endDate,
          limit: '200',
        }),
        api.patientNotifications(token),
      ])
      setEvents(timeline)
      setNotifications(updates.notifications || [])
      setUnreadCount(updates.unread_count || 0)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }, [token, filter, startDate, endDate])

  useEffect(() => { refresh() }, [refresh])

  async function markRead(notification) {
    setBusy(notification.id)
    try {
      await api.markPatientNotificationRead(notification.id, token)
      await refresh()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy('')
    }
  }

  async function exportData(format) {
    setBusy(`export-${format}`)
    setError('')
    setMessage('')
    try {
      const response = format === 'pdf'
        ? await api.exportPatientPdf(token)
        : await api.exportPatientFhir(token)
      await saveDownload(response, format === 'pdf' ? 'healthharbor-record-summary.pdf' : 'healthharbor-records.fhir.json')
      setMessage(`${format.toUpperCase()} export downloaded.`)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="overview-stack">
      <section className="card">
        <div className="card-heading-row">
          <div>
            <p className="eyebrow">YOUR UPDATES</p>
            <h2>Notifications {unreadCount > 0 && <span className="pill pill-active">{unreadCount} unread</span>}</h2>
          </div>
          <button type="button" className="btn-ghost" onClick={refresh} disabled={loading}>Refresh</button>
        </div>
        {notifications.length === 0 ? <p className="muted">You’re all caught up. New access requests and care updates will appear here.</p> : (
          <div className="activity-list">
            {notifications.map((notification) => (
              <article className={`notification-row ${notification.read_at ? '' : 'notification-unread'}`} key={notification.id}>
                <div><strong>{notification.title}</strong><span>{notification.message}</span><small>{displayDate(notification.created_at)}</small></div>
                {!notification.read_at && <button type="button" className="btn-ghost" onClick={() => markRead(notification)} disabled={busy === notification.id}>{busy === notification.id ? 'Saving…' : 'Mark as read'}</button>}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <div className="card-heading-row patient-export-heading">
          <div><p className="eyebrow">RECORD PORTABILITY</p><h2>Your health timeline</h2><p className="muted">A dated view of your laboratory, report, medication, document, and care activity.</p></div>
          <div className="action-row">
            <button type="button" className="btn-ghost" disabled={busy.startsWith('export-')} onClick={() => exportData('pdf')}>{busy === 'export-pdf' ? 'Preparing PDF…' : 'Download PDF'}</button>
            <button type="button" className="btn-primary" disabled={busy.startsWith('export-')} onClick={() => exportData('fhir')}>{busy === 'export-fhir' ? 'Preparing FHIR…' : 'Export FHIR'}</button>
          </div>
        </div>
        <p className="field-note">PDF is a readable summary; FHIR is a machine-readable R4-shaped Bundle. Both exports contain sensitive health information—store them securely.</p>
        <div className="timeline-filters" aria-label="Filter timeline">
          <label>Record type<select value={filter} onChange={(event) => setFilter(event.target.value)}>{FILTERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label>From<input type="date" value={startDate} max={endDate || undefined} onChange={(event) => setStartDate(event.target.value)} /></label>
          <label>To<input type="date" value={endDate} min={startDate || undefined} onChange={(event) => setEndDate(event.target.value)} /></label>
          <button type="button" className="btn-ghost" onClick={() => { setFilter('ALL'); setStartDate(''); setEndDate('') }}>Clear filters</button>
        </div>
        {message && <div role="status" className="success">{message}</div>}
        {error && <div role="alert" className="error">{error}</div>}
        {loading ? <LoadingSkeleton cards={3} label="Loading your timeline" /> : events.length === 0 ? <p className="muted">No timeline events match these filters.</p> : (
          <ol className="patient-timeline">
            {events.map((event, index) => (
              <li key={`${event.event_type}-${event.occurred_at}-${index}`}>
                <span className="timeline-marker" aria-hidden="true" />
                <div className="timeline-event">
                  <div><span className="pill">{event.event_type.replaceAll('_', ' ').toLowerCase()}</span>{event.status && <span className="pill">{event.status.replaceAll('_', ' ').toLowerCase()}</span>}</div>
                  <strong>{event.title}</strong>
                  <span>{event.details}</span>
                  <time dateTime={event.occurred_at}>{displayDate(event.occurred_at)}</time>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  )
}
