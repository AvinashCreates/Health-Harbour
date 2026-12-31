import { useEffect, useState } from 'react'
import { api } from '../api'

const REFERRAL_SCOPES = [
  ['Patient', 'Patient profile'],
  ['Document', 'Documents and reports'],
  ['ServiceRequest', 'Laboratory requests'],
  ['Observation', 'Test observations'],
  ['DiagnosticReport', 'Diagnostic reports'],
  ['MedicationRequest', 'Medicine information'],
]

export default function ReferralWorkspace({ token }) {
  const [patients, setPatients] = useState([])
  const [affiliations, setAffiliations] = useState([])
  const [providers, setProviders] = useState([])
  const [referrals, setReferrals] = useState([])
  const [receivedReferrals, setReceivedReferrals] = useState([])
  const [form, setForm] = useState({
    patient_id: '',
    source_organization_id: '',
    target_provider_id: '',
    target_organization_id: '',
    reason: '',
    duration_days: 7,
    resource_types: ['Document', 'DiagnosticReport'],
  })
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  async function refresh() {
    setLoading(true)
    setError('')
    const results = await Promise.allSettled([
      api.accessiblePatients(token),
      api.myProviderAffiliations(token),
      api.registryProviders(token, { limit: 100 }),
      api.myProviderReferrals(token),
      api.receivedProviderReferrals(token),
    ])
    const failed = results.find((result) => result.status === 'rejected')
    if (failed) setError(failed.reason?.message || 'Could not load referral information.')
    setPatients(results[0].status === 'fulfilled' ? results[0].value : [])
    setAffiliations(results[1].status === 'fulfilled' ? results[1].value.filter((item) => item.status === 'ACTIVE') : [])
    setProviders(results[2].status === 'fulfilled' ? results[2].value : [])
    setReferrals(results[3].status === 'fulfilled' ? results[3].value : [])
    setReceivedReferrals(results[4].status === 'fulfilled' ? results[4].value : [])
    setLoading(false)
  }

  useEffect(() => { refresh() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const activeProviders = new Set(affiliations.map((item) => item.provider_id))
  const targetProviders = providers.filter((provider) => !activeProviders.has(provider.id))
  const selectedTarget = targetProviders.find((provider) => provider.id === form.target_provider_id)

  function toggleScope(scope) {
    setForm((current) => ({
      ...current,
      resource_types: current.resource_types.includes(scope)
        ? current.resource_types.filter((item) => item !== scope)
        : [...current.resource_types, scope],
    }))
  }

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(''); setMessage('')
    try {
      await api.createReferral(form, token)
      setMessage('Referral sent to the patient for review. No access is granted until the patient approves it.')
      setForm((current) => ({ ...current, reason: '' }))
      await refresh()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="overview-stack">
      <section className="card">
        <p className="eyebrow">PATIENT-CONTROLLED REFERRAL</p>
        <h2>Refer a patient to another verified provider</h2>
        <p className="muted">The patient reviews the destination, reason, record scope, and duration. Creating a referral does not itself grant access.</p>
        {error && <div className="error" role="alert">{error}</div>}
        {message && <div className="success" role="status">{message}</div>}
        {loading ? <p className="muted">Loading eligible patients and care teams…</p> : (
          <form className="referral-form" onSubmit={submit}>
            <label>Patient<select required value={form.patient_id} onChange={(event) => setForm({ ...form, patient_id: event.target.value })}><option value="">Choose an authorized patient</option>{patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.full_name}</option>)}</select></label>
            <label>Your organization<select required value={form.source_organization_id} onChange={(event) => setForm({ ...form, source_organization_id: event.target.value })}><option value="">Choose your organization</option>{affiliations.map((item) => <option key={item.organization_id} value={item.organization_id}>{item.organization_name}</option>)}</select></label>
            <label>Referred provider<select required value={form.target_provider_id} onChange={(event) => setForm({ ...form, target_provider_id: event.target.value, target_organization_id: '' })}><option value="">Choose a verified provider</option>{targetProviders.map((provider) => <option key={provider.id} value={provider.id}>{provider.professional_name} · {provider.specialization || 'Provider'}</option>)}</select></label>
            <label>Destination organization<select required disabled={!selectedTarget} value={form.target_organization_id} onChange={(event) => setForm({ ...form, target_organization_id: event.target.value })}><option value="">Choose an organization</option>{(selectedTarget?.organizations || []).map((organization) => <option key={organization.id} value={organization.id}>{organization.display_name}</option>)}</select></label>
            <label className="referral-reason">Referral reason<textarea required minLength={3} maxLength={1000} value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} /></label>
            <label>Access duration<select value={form.duration_days} onChange={(event) => setForm({ ...form, duration_days: Number(event.target.value) })}><option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option></select></label>
            <fieldset className="scope-fieldset"><legend>Records to request if the patient approves</legend><div className="scope-list">{REFERRAL_SCOPES.map(([scope, label]) => <label className="scope-option" key={scope}><input type="checkbox" checked={form.resource_types.includes(scope)} onChange={() => toggleScope(scope)} />{label}</label>)}</div></fieldset>
            <button className="btn-primary" disabled={busy || !form.patient_id || !form.source_organization_id || !form.target_provider_id || !form.target_organization_id || !form.resource_types.length}>{busy ? 'Sending referral…' : 'Send referral for patient approval'}</button>
          </form>
        )}
      </section>
      <section className="card">
        <p className="eyebrow">REFERRAL HISTORY</p>
        <h2>Referrals you initiated</h2>
        {referrals.length === 0 ? <p className="muted">No referrals have been initiated.</p> : <div className="permission-list">{referrals.map((referral) => <article className="permission-row" key={referral.id}><div><strong>{referral.patient_name} → {referral.target_provider_name}</strong><small>{referral.target_organization_name} · {referral.reason}</small><small>Requested access: {referral.resource_types.join(', ')} for {referral.duration_days} days</small></div><span className={`pill ${referral.status === 'APPROVED' ? 'pill-active' : ''}`}>{referral.status}</span></article>)}</div>}
      </section>
      <section className="card">
        <p className="eyebrow">PATIENT-APPROVED REFERRALS</p>
        <h2>Referrals sent to your care team</h2>
        {receivedReferrals.length === 0 ? <p className="muted">No patients have approved referrals to you.</p> : <div className="permission-list">{receivedReferrals.map((referral) => <article className="permission-row" key={referral.id}><div><strong>{referral.patient_name} · referred by {referral.source_provider_name}</strong><small>{referral.source_organization_name} → {referral.target_organization_name}</small><small>Approved records: {referral.resource_types.join(', ')} for {referral.duration_days} days</small><small>Reason: {referral.reason}</small></div><span className="pill pill-active">Patient approved</span></article>)}</div>}
      </section>
    </div>
  )
}
