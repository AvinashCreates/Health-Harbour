import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog'
import LoadingSkeleton from '../components/LoadingSkeleton'

function formatDate(value) {
  const normalized = typeof value === 'string' && !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)
    ? `${value}Z`
    : value
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString()
}

function label(value = '') {
  return value.replaceAll('_', ' ').toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase())
}

function localDateTimeValue(date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function RecordCorrectionForm({ recordType, recordId, onSubmit, disabled }) {
  const [open, setOpen] = useState(false)
  const [description, setDescription] = useState('')
  if (!open) return <button type="button" className="btn-ghost" onClick={() => setOpen(true)}>Request a correction</button>
  return (
    <form className="coordination-inline-form" onSubmit={async (event) => {
      event.preventDefault()
      const succeeded = await onSubmit({ record_type: recordType, record_id: recordId, requested_correction: description })
      if (succeeded) {
        setOpen(false)
        setDescription('')
      }
    }}>
      <label>What appears inaccurate?<textarea required minLength={5} maxLength={2000} rows="3" value={description} onChange={(event) => setDescription(event.target.value)} /></label>
      <p className="field-note">This sends a request to the responsible provider. It does not change the clinical record.</p>
      <div className="coordination-actions">
        <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Keep record as is</button>
        <button type="submit" className="btn-primary" disabled={disabled || description.trim().length < 5}>Send request</button>
      </div>
    </form>
  )
}

function AppointmentCard({ appointment, role, busy, onDecision, onReschedule, onRescheduleDecision, onCancel }) {
  const [newTime, setNewTime] = useState('')
  const [showReschedule, setShowReschedule] = useState(false)
  const isPatient = role === 'patient'
  const proposalFromOther = appointment.status === 'RESCHEDULE_REQUESTED'
    && appointment.proposed_by_id !== appointment.patient_id
      ? isPatient
      : appointment.status === 'RESCHEDULE_REQUESTED'
        && appointment.proposed_by_id === appointment.patient_id && !isPatient

  return (
    <article className="coordination-item">
      <div className="coordination-item-heading">
        <div>
          <h3>{isPatient ? appointment.provider_name : appointment.patient_name}</h3>
          <p>{appointment.organization_name} · {formatDate(appointment.scheduled_at)}</p>
        </div>
        <span className={`registry-status registry-status-${appointment.status.toLowerCase()}`}>{label(appointment.status)}</span>
      </div>
      <p>{appointment.reason}</p>
      {appointment.proposed_at && <p><strong>Proposed time:</strong> {formatDate(appointment.proposed_at)}</p>}
      {appointment.response_reason && <p className="muted">{appointment.response_reason}</p>}
      {appointment.cancellation_reason && <p className="muted">Cancellation reason: {appointment.cancellation_reason}</p>}
      <div className="coordination-actions">
        {!isPatient && appointment.status === 'REQUESTED' && <>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => onDecision(appointment.id, 'ACCEPTED')}>Accept request</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => onDecision(appointment.id, 'DECLINED')}>Decline</button>
        </>}
        {proposalFromOther && <>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => onRescheduleDecision(appointment.id, 'ACCEPTED')}>Accept proposed time</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => onRescheduleDecision(appointment.id, 'DECLINED')}>Keep current time</button>
        </>}
        {appointment.status === 'ACCEPTED' && !showReschedule && <button type="button" className="btn-ghost" onClick={() => setShowReschedule(true)}>Request new time</button>}
        {['REQUESTED', 'ACCEPTED', 'RESCHEDULE_REQUESTED'].includes(appointment.status) && (
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => onCancel(appointment.id)}>Cancel appointment</button>
        )}
      </div>
      {showReschedule && appointment.status === 'ACCEPTED' && <form className="coordination-inline-form" onSubmit={async (event) => {
        event.preventDefault()
        const succeeded = await onReschedule(appointment.id, new Date(newTime).toISOString())
        if (succeeded) setShowReschedule(false)
      }}>
        <label>Proposed date and time<input type="datetime-local" required min={localDateTimeValue(new Date(Date.now() + 60 * 60 * 1000))} value={newTime} onChange={(event) => setNewTime(event.target.value)} /></label>
        <div className="coordination-actions"><button type="button" className="btn-ghost" onClick={() => setShowReschedule(false)}>Keep current time</button><button type="submit" className="btn-primary" disabled={busy || !newTime}>Send proposal</button></div>
      </form>}
    </article>
  )
}

export default function CareCoordination({ token, user }) {
  const isPatient = user.role === 'patient'
  const [data, setData] = useState({})
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [appointmentForm, setAppointmentForm] = useState({ connection_id: '', scheduled_at: '', reason: '', duration_minutes: 30 })
  const [medicationFlag, setMedicationFlag] = useState({})
  const [correctionResponse, setCorrectionResponse] = useState({})
  const [flagResponse, setFlagResponse] = useState({})
  const [correctionDecision, setCorrectionDecision] = useState({})
  const [selectedPatient, setSelectedPatient] = useState('')
  const [selectedPatientMedications, setSelectedPatientMedications] = useState([])
  const [medicationLoadError, setMedicationLoadError] = useState('')
  const [cancelAppointmentId, setCancelAppointmentId] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    const loaders = isPatient
      ? [
          ['appointments', api.patientAppointments],
          ['connections', api.myPatientCareConnections],
          ['medications', api.myPatientPrescriptions],
          ['flags', api.patientMedicationFlags],
          ['corrections', api.patientRecordCorrections],
          ['reports', api.listDiagnosticReports],
        ]
      : [
          ['appointments', api.providerAppointments],
          ['flags', api.providerMedicationFlags],
          ['corrections', api.providerRecordCorrections],
          ['patients', api.accessiblePatients],
        ]
    const results = await Promise.allSettled(loaders.map(([, load]) => load(token)))
    setData(Object.fromEntries(results.map((result, index) => [
      loaders[index][0],
      result.status === 'fulfilled' ? result.value : [],
    ])))
    const failures = results.flatMap((result) => result.status === 'rejected' ? [result.reason.message] : [])
    if (failures.length) setError(`Some coordination information could not be loaded. ${failures[0]}`)
    setLoading(false)
  }, [isPatient, token])

  useEffect(() => { refresh() }, [refresh])

  useEffect(() => {
    if (isPatient || !selectedPatient) {
      setSelectedPatientMedications([])
      setMedicationLoadError('')
      return undefined
    }
    let active = true
    setMedicationLoadError('')
    api.patientMedicationHistory(selectedPatient, token).then((items) => {
      if (active) setSelectedPatientMedications(items)
    }).catch((reason) => {
      if (active) setMedicationLoadError(reason.message)
    })
    return () => { active = false }
  }, [isPatient, selectedPatient, token])

  async function runAction(key, action, success) {
    setBusy(key)
    setError('')
    setMessage('')
    try {
      await action()
      setMessage(success)
      await refresh()
      return true
    } catch (reason) {
      setError(reason.message)
      return false
    } finally {
      setBusy('')
    }
  }

  async function submitAppointment(event) {
    event.preventDefault()
    const connection = data.connections?.find((item) => item.id === appointmentForm.connection_id)
    if (!connection) return
    const succeeded = await runAction('appointment-request', () => api.requestAppointment({
      provider_id: connection.provider_id,
      organization_id: connection.organization_id,
      scheduled_at: new Date(appointmentForm.scheduled_at).toISOString(),
      duration_minutes: Number(appointmentForm.duration_minutes),
      reason: appointmentForm.reason,
    }, token), 'Appointment request sent. The provider must confirm it.')
    if (succeeded) setAppointmentForm((current) => ({ ...current, reason: '', scheduled_at: '' }))
  }

  const appointmentDecision = (id, decision) => runAction(`appointment-${id}`, () => api.decideAppointment(id, { decision }, token), `Appointment request ${decision.toLowerCase()}.`)
  const reschedule = (id, scheduled_at) => runAction(`appointment-${id}`, () => api.proposeAppointmentReschedule(id, { scheduled_at }, token), 'Reschedule proposal sent for the other participant to review.')
  const rescheduleDecision = (id, decision) => runAction(`appointment-${id}`, () => api.decideAppointmentReschedule(id, { decision }, token), decision === 'ACCEPTED' ? 'Proposed appointment time accepted.' : 'Proposed time declined; the existing appointment remains.')
  const cancelAppointment = () => runAction(`appointment-${cancelAppointmentId}`, () => api.cancelAppointment(cancelAppointmentId, { reason: 'Cancelled by participant.' }, token), 'Appointment cancelled.')

  async function submitMedicationFlag(event, prescriptionId) {
    event.preventDefault()
    const fields = medicationFlag[prescriptionId] || {}
    const succeeded = await runAction(`medication-${prescriptionId}`, () => api.createMedicationReviewFlag(
      prescriptionId,
      { flag_type: fields.flag_type || 'OTHER', patient_note: fields.patient_note || null },
      token,
    ), 'Medication question sent to the prescribing clinician.')
    if (succeeded) setMedicationFlag((current) => ({ ...current, [prescriptionId]: {} }))
  }

  async function submitCorrection(payload) {
    return runAction(`correction-${payload.record_id}`, () => api.createRecordCorrection(payload, token), 'Correction request sent. The original record has not been changed.')
  }

  async function respondToFlag(event, id) {
    event.preventDefault()
    const response = flagResponse[id]?.trim()
    if (!response) return
    const succeeded = await runAction(`flag-${id}`, () => api.respondToMedicationFlag(id, { response }, token), 'Medication question reviewed.')
    if (succeeded) setFlagResponse((current) => ({ ...current, [id]: '' }))
  }

  async function respondToCorrection(event, item) {
    event.preventDefault()
    const response = correctionResponse[item.id]?.trim()
    if (!response) return
    const succeeded = await runAction(`correction-${item.id}`, () => api.respondToRecordCorrection(item.id, {
      decision: correctionDecision[item.id] || 'ACCEPTED',
      response,
    }, token), 'Correction request response recorded. The source record remains unchanged.')
    if (succeeded) setCorrectionResponse((current) => ({ ...current, [item.id]: '' }))
  }

  const acceptedConnections = data.connections?.filter((item) => item.status === 'ACCEPTED') || []

  if (loading) return <LoadingSkeleton cards={3} label="Loading care coordination" />

  return (
    <div className="coordination-stack">
      {error && <div className="error" role="alert">{error}</div>}
      {message && <div className="success" role="status">{message}</div>}

      <section className="card">
        <div className="card-heading-row"><div><p className="eyebrow">APPOINTMENT COORDINATION</p><h2>{isPatient ? 'Request and manage appointments' : 'Review appointment requests'}</h2></div></div>
        {isPatient && <form className="coordination-form" onSubmit={submitAppointment}>
          {acceptedConnections.length === 0 ? <p className="muted">An accepted care connection is required before you can request an appointment. Visit Care network to connect with a provider.</p> : <>
            <label>Provider and organization<select required value={appointmentForm.connection_id} onChange={(event) => setAppointmentForm({ ...appointmentForm, connection_id: event.target.value })}>
              <option value="">Choose an accepted care connection</option>
              {acceptedConnections.map((item) => <option key={item.id} value={item.id}>{item.provider_name} · {item.organization_name}</option>)}
            </select></label>
            <div className="coordination-form-row">
              <label>Date and time<input type="datetime-local" required min={localDateTimeValue(new Date(Date.now() + 60 * 60 * 1000))} value={appointmentForm.scheduled_at} onChange={(event) => setAppointmentForm({ ...appointmentForm, scheduled_at: event.target.value })} /></label>
              <label>Duration<select value={appointmentForm.duration_minutes} onChange={(event) => setAppointmentForm({ ...appointmentForm, duration_minutes: event.target.value })}><option value={15}>15 minutes</option><option value={30}>30 minutes</option><option value={45}>45 minutes</option><option value={60}>60 minutes</option><option value={90}>90 minutes</option><option value={120}>2 hours</option></select></label>
            </div>
            <label>Reason for the visit<input required minLength={3} maxLength={1000} value={appointmentForm.reason} onChange={(event) => setAppointmentForm({ ...appointmentForm, reason: event.target.value })} /></label>
            <p className="field-note">Times are sent with your local time zone converted to UTC. A request is not confirmed until the provider accepts it.</p>
            <button type="submit" className="btn-primary" disabled={busy === 'appointment-request' || !appointmentForm.connection_id}>{busy === 'appointment-request' ? 'Sending…' : 'Request appointment'}</button>
          </>}
        </form>}
        <div className="coordination-list">
          {(data.appointments || []).map((item) => <AppointmentCard
            key={item.id}
            appointment={item}
            role={user.role}
            busy={busy === `appointment-${item.id}`}
            onDecision={appointmentDecision}
            onReschedule={reschedule}
            onRescheduleDecision={rescheduleDecision}
            onCancel={setCancelAppointmentId}
          />)}
          {data.appointments?.length === 0 && <p className="muted">No appointment requests or bookings yet.</p>}
        </div>
      </section>

      <section className="card">
        <div className="card-heading-row"><div><p className="eyebrow">MEDICATION RECONCILIATION</p><h2>{isPatient ? 'Your medication history' : 'Medication review'}</h2></div></div>
        <p className="muted">Medication entries are shown as recorded. A review request or response does not silently edit the prescription.</p>
        {isPatient ? <div className="coordination-list">
          {(data.medications || []).map((item) => {
            const fields = medicationFlag[item.id] || {}
            return <article className="coordination-item" key={item.id}>
              <div className="coordination-item-heading"><div><h3>{item.medication_name}</h3><p>{item.dosage} · {item.frequency} · {label(item.status)}</p></div><span className="registry-status">{formatDate(item.created_at)}</span></div>
              {item.instructions && <p>{item.instructions}</p>}
              <form className="coordination-inline-form" onSubmit={(event) => submitMedicationFlag(event, item.id)}>
                <label>Ask your clinician to review
                  <select value={fields.flag_type || ''} onChange={(event) => setMedicationFlag((current) => ({ ...current, [item.id]: { ...fields, flag_type: event.target.value } }))}>
                    <option value="">Choose a concern</option><option value="POSSIBLE_DUPLICATE">Possible duplicate</option><option value="OUTDATED">May be outdated</option><option value="OTHER">Other medication question</option>
                  </select>
                </label>
                <label>Optional note<input maxLength={1000} value={fields.patient_note || ''} onChange={(event) => setMedicationFlag((current) => ({ ...current, [item.id]: { ...fields, patient_note: event.target.value } }))} /></label>
                <div className="coordination-actions">
                  <button type="submit" className="btn-ghost" disabled={busy === `medication-${item.id}` || !fields.flag_type}>Request medication review</button>
                  <RecordCorrectionForm recordType="PRESCRIPTION" recordId={item.id} onSubmit={submitCorrection} disabled={busy === `correction-${item.id}`} />
                </div>
              </form>
            </article>
          })}
          {data.medications?.length === 0 && <p className="muted">No medication entries are available yet.</p>}
        </div> : <>
          <label className="coordination-patient-select">Review an authorized patient's medications
            <select value={selectedPatient} onChange={(event) => setSelectedPatient(event.target.value)}><option value="">Choose a patient with active access</option>{(data.patients || []).map((item) => <option value={item.id} key={item.id}>{item.full_name}</option>)}</select>
          </label>
          {medicationLoadError && <div className="error" role="alert">{medicationLoadError}</div>}
          <div className="coordination-list">{selectedPatientMedications.map((item) => <article className="coordination-item" key={item.id}><h3>{item.medication_name}</h3><p>{item.patient_name} · {item.dosage} · {item.frequency} · {label(item.status)}</p><p className="muted">Use the patient-submitted review request below to document possible conflicts or outdated entries.</p></article>)}{selectedPatient && selectedPatientMedications.length === 0 && !medicationLoadError && <p className="muted">No medication history is available for this patient.</p>}</div>
          <div className="coordination-list">{(data.flags || []).map((item) => <article className="coordination-item" key={item.id}>
            <div className="coordination-item-heading"><div><h3>{item.medication_name} · {item.dosage}</h3><p>{item.patient_name} · {label(item.flag_type)} · {formatDate(item.created_at)}</p></div><span className="registry-status">Needs review</span></div>
            {item.patient_note && <p>Patient note: {item.patient_note}</p>}
            <form className="coordination-inline-form" onSubmit={(event) => respondToFlag(event, item.id)}>
              <label>Clinical response<textarea required minLength={3} maxLength={1000} rows="3" value={flagResponse[item.id] || ''} onChange={(event) => setFlagResponse((current) => ({ ...current, [item.id]: event.target.value }))} /></label>
              <button type="submit" className="btn-primary" disabled={busy === `flag-${item.id}` || !(flagResponse[item.id] || '').trim()}>Record review response</button>
            </form>
          </article>)}</div>
          {data.flags?.length === 0 && <p className="muted">No medication questions are awaiting review.</p>}
        </>}
      </section>

      <section className="card">
        <div className="card-heading-row"><div><p className="eyebrow">RECORD CORRECTIONS</p><h2>{isPatient ? 'Requests and provider responses' : 'Patient correction requests'}</h2></div></div>
        <p className="muted">Requests are tracked separately from clinical records. The original entry remains unchanged unless a provider makes a separately documented clinical update.</p>
        {isPatient ? <div className="coordination-list">
          {(data.reports || []).map((item) => {
            const reportId = item.fhir_id || item.id
            const reportTitle = item.resource_data?.code?.text || item.resource_data?.code?.coding?.[0]?.display || 'Diagnostic report'
            return <article className="coordination-item" key={reportId}><div className="coordination-item-heading"><div><h3>{reportTitle}</h3><p>Diagnostic report · {formatDate(item.created_at)}</p></div></div><RecordCorrectionForm recordType="DIAGNOSTIC_REPORT" recordId={reportId} onSubmit={submitCorrection} disabled={busy === `correction-${reportId}`} /></article>
          })}
          {(data.corrections || []).map((item) => <article className="coordination-item" key={item.id}>
            <div className="coordination-item-heading"><div><h3>{item.record_title}</h3><p>{label(item.record_type)} · requested {formatDate(item.created_at)}</p></div><span className={`registry-status registry-status-${item.status.toLowerCase()}`}>{label(item.status)}</span></div>
            <p>{item.requested_correction}</p>{item.provider_response && <p><strong>Provider response:</strong> {item.provider_response}</p>}
          </article>)}
          {data.reports?.length === 0 && data.corrections?.length === 0 && <p className="muted">No diagnostic reports or correction requests are available.</p>}
        </div> : <div className="coordination-list">
          {(data.corrections || []).map((item) => <article className="coordination-item" key={item.id}>
            <div className="coordination-item-heading"><div><h3>{item.record_title} · {item.patient_name}</h3><p>{label(item.record_type)} · requested {formatDate(item.created_at)}</p></div><span className="registry-status">Awaiting response</span></div>
            <p>{item.requested_correction}</p>
            <form className="coordination-inline-form" onSubmit={(event) => respondToCorrection(event, item)}>
              <label>Decision<select value={correctionDecision[item.id] || 'ACCEPTED'} onChange={(event) => setCorrectionDecision((current) => ({ ...current, [item.id]: event.target.value }))}><option value="ACCEPTED">Acknowledge and address separately</option><option value="DECLINED">Decline the request</option></select></label>
              <label>Response<textarea required minLength={3} maxLength={2000} rows="3" value={correctionResponse[item.id] || ''} onChange={(event) => setCorrectionResponse((current) => ({ ...current, [item.id]: event.target.value }))} /></label>
              <button type="submit" className="btn-primary" disabled={busy === `correction-${item.id}` || !(correctionResponse[item.id] || '').trim()}>Send response</button>
            </form>
          </article>)}
          {data.corrections?.length === 0 && <p className="muted">No patient correction requests are awaiting response.</p>}
        </div>}
      </section>

      <ConfirmDialog
        open={Boolean(cancelAppointmentId)}
        title="Cancel this appointment?"
        description="The other participant will be notified. If you still need care, request a new time after the cancellation."
        confirmLabel="Cancel appointment"
        danger
        busy={busy === `appointment-${cancelAppointmentId}`}
        onCancel={() => setCancelAppointmentId('')}
        onConfirm={async () => { if (await cancelAppointment()) setCancelAppointmentId('') }}
      />
    </div>
  )
}
