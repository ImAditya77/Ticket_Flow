import { useEffect, useRef, useState } from 'react'
import { money, showtime } from './Catalog'

async function decode(source) {
  const {default: jsQR} = await import('jsqr')
  const canvas = document.createElement('canvas')
  const width = source.videoWidth || source.width
  const height = source.videoHeight || source.height
  const scale = Math.min(1, 1800 / Math.max(width, height))
  canvas.width = Math.round(width * scale)
  canvas.height = Math.round(height * scale)
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = 'white'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height)
  return jsQR(pixels.data, pixels.width, pixels.height)?.data
}

export default function Operations({event, api}) {
  const [stats, setStats] = useState(null)
  const [statsError, setStatsError] = useState(false)
  const [busy, setBusy] = useState(false)
  const [camera, setCamera] = useState(false)
  const [result, setResult] = useState(null)
  const video = useRef(null)
  const stream = useRef(null)
  const revision = useRef(0)

  async function refresh() {
    const request = ++revision.current
    try {
      const data = await api('events/' + event.id + '/stats')
      if (request === revision.current) {
        setStats(data)
        setStatsError(false)
      }
    } catch {
      if (request === revision.current) setStatsError(true)
    }
  }
  function stop() {
    stream.current?.getTracks().forEach(track => track.stop())
    stream.current = null
  }
  useEffect(() => {
    refresh()
    return stop
  }, [])
  useEffect(() => {
    if (!result?.admit) return
    const timer = setTimeout(() => setResult(null), 5000)
    return () => clearTimeout(timer)
  }, [result])

  async function startCamera() {
    setBusy(true)
    setResult(null)
    try {
      const media = await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}})
      stream.current = media
      if (!video.current) return stop()
      video.current.srcObject = media
      await video.current.play()
      setCamera(true)
    } catch {
      stop()
      setResult({message:'Camera unavailable. Choose a QR image or use a handheld reader.'})
    } finally {
      setBusy(false)
    }
  }

  async function scan(read) {
    setBusy(true)
    setResult(null)
    let token
    try {
      token = await read()
      if (!/^[a-f0-9]{64}$/.test(token)) {
        setResult({message:'No TicketFlow QR found. Try a clearer image.'})
        return
      }
      const answer = await api('tickets/validate', 'POST', {event_id:event.id, token})
      if (answer.status !== 'ADMIT') throw new Error()
      setResult({admit:true, message:answer.section + ' · ' + answer.label})
      refresh()
    } catch (error) {
      const reason = [403,404,409,429].includes(error.status) ? error.message
        : token ? 'Entry unconfirmed. Check the connection and ticket status.' : 'Could not read this image.'
      setResult({message:reason})
    } finally {
      setBusy(false)
    }
  }

  const local = date => new Date(date).toLocaleString('en-IN', {
    dateStyle:'medium', timeStyle:'short', timeZone:event.timezone,
  })
  return <>
    <section className="panel">
      <p className="date">{showtime(event)} · {event.timezone}</p>
      <div className="heading flex-wrap">
        <h2>{event.title}</h2>
        <button className="secondary" disabled={busy} onClick={refresh}>Refresh totals</button>
      </div>
      {statsError && <p role="alert">Could not refresh totals. Figures may be out of date.</p>}
      {stats && <dl className="staff-grid">
        {Object.entries({
          'Seats sold':stats.sold + ' / ' + stats.capacity,
          Occupancy:stats.occupancy == null ? '—' : stats.occupancy + '%',
          Admitted:stats.admitted, 'Ticket sales':money(stats.sales_paise), Fees:money(stats.fees_paise),
        }).map(([name,value]) => <div key={name} className="rounded-xl bg-violet-50 p-4">
          <dt className="text-sm">{name}</dt><dd className="text-xl font-bold">{value}</dd>
        </div>)}
      </dl>}
    </section>
    <fieldset disabled={busy} className="panel min-w-0">
      <h2>Check entry</h2>
      {stats && <p className="muted">{local(stats.opens_at)} – {local(stats.closes_at)} · {event.timezone}</p>}
      <p className="muted">Each successful scan admits one guest and marks their ticket used.</p>
      <div role="status" aria-live="assertive">
        {busy && <p className="mt-4">Please wait…</p>}
        {result && <div className={'mt-4 rounded-xl p-4 font-bold ' +
          (result.admit ? 'bg-emerald-100 text-emerald-900' : 'bg-rose-100 text-rose-900')}>
          {result.admit ? 'Admit one' : 'Do not admit'} · {result.message}
        </div>}
      </div>
      <video muted playsInline hidden={!camera} ref={video} className="mt-4 max-h-72 rounded-xl"/>
      <div className="actions">
        {camera ? <>
          <button className="primary" onClick={() => scan(() => decode(video.current))}>Scan ticket</button>
          <button className="secondary" onClick={() => { stop(); setCamera(false); setResult(null) }}>Stop camera</button>
        </> : <button className="primary" onClick={startCamera}>Start camera</button>}
        <label>Choose QR image
          <input type="file" accept="image/*" className="max-w-full" onChange={e => {
            const file = e.target.files[0]
            e.target.value = ''
            if (file) scan(async () => {
              const bitmap = await createImageBitmap(file)
              try { return await decode(bitmap) } finally { bitmap.close() }
            })
          }}/>
        </label>
      </div>
      <form className="mt-4" onSubmit={e => {
        e.preventDefault()
        const input = e.currentTarget.elements.credential
        const token = input.value.trim()
        input.value = ''
        scan(() => token)
      }}>
        <label>Handheld reader
          <input type="password" name="credential" autoComplete="off" required maxLength={128}
            placeholder="Scan the QR with a connected reader" onChange={() => setResult(null)}/>
        </label>
        <button className="secondary" type="submit">Validate ticket</button>
      </form>
    </fieldset>
  </>
}
