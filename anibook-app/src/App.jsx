import { useEffect, useState, useCallback, useRef } from 'react'

const j = (url) => fetch(url).then((r) => r.json())
const QS = (o) => new URLSearchParams(o).toString()
const TABS = [['anime', 'anime'], ['books', 'books'], ['local', 'local'],
              ['continue', 'continue'], ['playlists', 'playlists']]

function PlaylistPicker({ item, onToast }) {
  const [open, setOpen] = useState(false)
  const [lists, setLists] = useState([])
  const [name, setName] = useState('')

  const toggle = () => { if (!open) j('/api/playlists').then((d) => setLists(d.lists || [])); setOpen(!open) }
  const addTo = async (list) => {
    await j('/api/playlist_add?' + QS({ name: list, title: item.title, mal: item.mal_id || '', image: item.image || '' }))
    setOpen(false); onToast('saved to ' + list)
  }
  const create = async () => {
    if (!name.trim()) return
    await j('/api/playlist_create?' + QS({ name })); await addTo(name); setName('')
  }

  return (
    <span>
      <button onClick={toggle}>save</button>
      {open && (
        <span>
          {' '}
          {lists.map((l) => <span key={l.name}><a onClick={() => addTo(l.name)}>{l.name}</a>{' '}</span>)}
          <input value={name} placeholder="new list" size="10"
                 onChange={(e) => setName(e.target.value)}
                 onKeyDown={(e) => e.key === 'Enter' && create()} />
          {' '}<a onClick={create}>create</a>
        </span>
      )}
    </span>
  )
}

function Detail({ a, onBack, onPlay, onPick, onToast }) {
  const [manual, setManual] = useState('')
  const [recs, setRecs] = useState([])
  useEffect(() => { j('/api/recommend?' + QS({ mal: a.mal_id })).then((d) => setRecs(d.items || [])) }, [a.mal_id])
  const n = a.episodes || 0
  const meta = [a.type, n && `${n} eps`, a.year, a.studio, a.status].filter(Boolean).join(' · ')

  return (
    <div className="detail">
      <p><a onClick={onBack}>&lt; back</a></p>
      <img src={a.image} onError={(e) => (e.target.style.opacity = .2)} alt="" />
      <h2>{a.title}</h2>
      <div className="meta">
        {a.score ? `${a.score} · ` : ''}{meta}
        {a.genres?.length ? ` · ${a.genres.join(', ')}` : ''}
      </div>
      <p>{a.synopsis || 'No description.'}</p>
      <p><PlaylistPicker item={a} onToast={onToast} /></p>

      <div className="eps">
        <div className="meta">{n ? `episodes (${n})` : 'episode count unknown'}</div>
        {Array.from({ length: Math.min(n, 500) }, (_, i) => i + 1).map((ep) => (
          <a key={ep} onClick={() => onPlay(a.title, ep, a.mal_id)}>{ep}</a>
        ))}
        <div style={{ marginTop: 8 }}>
          <input value={manual} size="4" placeholder="ep"
                 onChange={(e) => setManual(e.target.value)}
                 onKeyDown={(e) => e.key === 'Enter' && manual && onPlay(a.title, manual, a.mal_id)} />
          {' '}<button onClick={() => manual && onPlay(a.title, manual, a.mal_id)}>play</button>
        </div>
      </div>

      {recs.length > 0 && (
        <div className="recs">
          <div className="meta">related</div>
          {recs.map((r) => <div key={r.mal_id}><a onClick={() => onPick(r.title)}>{r.title}</a></div>)}
        </div>
      )}
    </div>
  )
}

export default function App() {
  const [tab, setTab] = useState('anime')
  const [detail, setDetail] = useState(null)
  const [nsfw, setNsfw] = useState(false)
  const [q, setQ] = useState('')
  const [items, setItems] = useState([])
  const [lists, setLists] = useState([])
  const [openList, setOpenList] = useState(null)
  const [newList, setNewList] = useState('')
  const [local, setLocal] = useState({ dir: '', items: [] })
  const [openLocal, setOpenLocal] = useState(null)
  const [loading, setLoading] = useState(false)
  const [searched, setSearched] = useState(false)
  const [toast, setToast] = useState(null)
  const [playState, setPlayState] = useState(null)
  const [status, setStatus] = useState({ ani: true, player: 'vlc' })
  const tRef = useRef()

  const showToast = useCallback((m) => {
    setToast(m); clearTimeout(tRef.current); tRef.current = setTimeout(() => setToast(null), 3000)
  }, [])

  const run = useCallback(async (term, t, ns, openFirst) => {
    const cur = t || tab
    setLoading(true); setSearched(true); setDetail(null)
    try {
      if (cur === 'continue') setItems((await j('/api/continue')).items || [])
      else {
        if (!term.trim()) { setSearched(false); setItems([]); setLoading(false); return }
        const res = (await j('/api/search?' + QS({ type: cur, q: term, nsfw: (ns ?? nsfw) ? '1' : '' }))).items || []
        setItems(res)
        if (openFirst && cur === 'anime' && res.length) setDetail(res[0])
      }
    } catch { showToast('search failed') }
    setLoading(false)
  }, [tab, nsfw, showToast])

  const loadLists = useCallback(() => j('/api/playlists').then((d) => setLists(d.lists || [])), [])
  const openPlaylist = useCallback((name) => {
    setOpenList(name); j('/api/playlist?' + QS({ name })).then((d) => setItems(d.items || []))
  }, [])

  useEffect(() => {
    j('/api/status').then(setStatus).catch(() => {})
    const p = new URLSearchParams(window.location.search)
    const t = p.get('type'), term = p.get('q')
    if (t && TABS.some(([b]) => b === t)) setTab(t)
    if (term) { setQ(term); setTimeout(() => run(term, t || 'anime', undefined, p.get('open') === '1'), 0) }
  }, []) // eslint-disable-line

  useEffect(() => {
    setItems([]); setSearched(false); setOpenList(null); setDetail(null); setOpenLocal(null)
    if (tab === 'continue') run('', 'continue')
    if (tab === 'playlists') loadLists()
    if (tab === 'local') j('/api/local').then(setLocal).catch(() => {})
  }, [tab]) // eslint-disable-line

  // Playback is not instant: ani-cli has to find a working source, and often
  // an episode has none. Poll the job so the user sees loading, then the
  // real outcome, instead of a message that lies.
  const play = useCallback(async (title, ep, mal) => {
    const label = `${title}${ep ? ' ep ' + ep : ''}`
    setPlayState({ state: 'loading', msg: `loading ${label}...` })
    let id
    try { id = (await j('/api/play?' + QS({ title, ep, mal: mal || '' }))).id }
    catch { setPlayState({ state: 'error', msg: 'could not reach anibook' }); return }

    for (let n = 0; n < 90; n++) {
      await new Promise((r) => setTimeout(r, 800))
      let s
      try { s = await j('/api/play_status?' + QS({ id })) } catch { continue }
      if (s.state === 'playing') {
        setPlayState({ state: 'playing', msg: `playing ${label}. ${s.msg}` })
        setTimeout(() => setPlayState(null), 4000)
        return
      }
      if (s.state === 'error') { setPlayState({ state: 'error', msg: `${label}: ${s.msg}` }); return }
      if (s.state === 'unknown') { setPlayState(null); return }
    }
    setPlayState({ state: 'error', msg: `${label}: gave up waiting for the player.` })
  }, [])

  const pickTitle = useCallback((title) => {
    setTab('anime'); setQ(title); setTimeout(() => run(title, 'anime'), 0)
  }, [run])

  const openRead = (url) => url && window.open(url, '_blank')
  const isSearch = tab === 'anime' || tab === 'books'

  return (
    <>
      <div className="nav">
        {TABS.map(([id, label]) => (
          <a key={id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}</a>
        ))}
        <span className="st">
          {status.ani ? status.player : 'ani-cli missing'}
          {tab === 'anime' && <> · <a onClick={() => { const v = !nsfw; setNsfw(v); if (q) run(q, 'anime', v) }}>
            {nsfw ? 'adult: on' : 'adult: off'}</a></>}
        </span>
      </div>

      <div className="page">
        {isSearch && !detail && (
          <form className="searchrow" onSubmit={(e) => { e.preventDefault(); run(q) }}>
            <input value={q} onChange={(e) => setQ(e.target.value)} autoFocus
                   placeholder={tab === 'books' ? 'search books' : 'search anime'} />
            {' '}<button type="submit">search</button>
          </form>
        )}

        {detail ? (
          <Detail a={detail} onBack={() => setDetail(null)} onPlay={play}
                  onPick={pickTitle} onToast={showToast} />
        ) : loading ? <div className="empty">loading...</div> : <>
          {isSearch && searched && <div className="count">{items.length} results</div>}

          {isSearch && items.length > 0 && (
            <div className="grid">
              {tab === 'anime' ? items.map((a) => (
                <button className="tile" key={a.mal_id} onClick={() => setDetail(a)}>
                  <img loading="lazy" src={a.image} onError={(e) => (e.target.style.opacity = .2)} alt="" />
                  <div className="t">{a.title}</div>
                  <div className="s">{[a.score, a.episodes && `${a.episodes} eps`, a.year].filter(Boolean).join(' · ')}</div>
                </button>
              )) : items.map((b, i) => (
                <button className="tile" key={i}
                        onClick={() => openRead(b.ia ? `https://archive.org/details/${b.ia}` : `https://openlibrary.org${b.key}`)}>
                  <img loading="lazy" src={b.cover} onError={(e) => (e.target.style.opacity = .2)} alt="" />
                  <div className="t">{b.title}</div>
                  <div className="s">{[b.author, b.year].filter(Boolean).join(' · ')}{b.ia ? ' · free' : ''}</div>
                </button>
              ))}
            </div>
          )}

          {tab === 'continue' && items.map((e, i) => (
            <div key={i}>
              {e.title} - ep {e.episode}{' '}
              <a onClick={() => play(e.title, (+e.episode) + 1, e.mal_id)}>next</a>{' '}
              <a onClick={() => play(e.title, e.episode, e.mal_id)}>replay</a>
            </div>
          ))}

          {tab === 'local' && openLocal === null && <>
            <div className="count">{local.dir}</div>
            {local.items.map((t) => (
              <div key={t.path}>
                <a onClick={() => setOpenLocal(t)}>{t.title}</a> ({t.episodes.length})
              </div>
            ))}
            {local.items.length === 0 && (
              <div className="empty">
                no files found. put anime folders in {local.dir || 'your local folder'}
                <br />one folder per title, video files inside.
              </div>
            )}
          </>}

          {tab === 'local' && openLocal !== null && <>
            <p><a onClick={() => setOpenLocal(null)}>&lt; back</a> - {openLocal.title}</p>
            {openLocal.episodes.map((e) => (
              <div key={e.file}>
                <a onClick={async () => {
                  setPlayState({ state: 'loading', msg: `opening ${e.name}...` })
                  const r = await j('/api/local_play?' + QS({ file: e.file }))
                  setPlayState({ state: r.ok ? 'playing' : 'error', msg: r.msg })
                  if (r.ok) setTimeout(() => setPlayState(null), 3000)
                }}>{e.n}. {e.name}</a>
              </div>
            ))}
          </>}

          {tab === 'playlists' && openList === null && <>
            {lists.map((l) => (
              <div key={l.name}>
                <a onClick={() => openPlaylist(l.name)}>{l.name}</a> ({l.count})
                {l.name !== 'Watch Later' && <> {' '}
                  <a onClick={async () => { await j('/api/playlist_delete?' + QS({ name: l.name })); loadLists() }}>delete</a>
                </>}
              </div>
            ))}
            <div style={{ marginTop: 10 }}>
              <input value={newList} placeholder="new playlist" onChange={(e) => setNewList(e.target.value)}
                     onKeyDown={async (e) => {
                       if (e.key === 'Enter' && newList.trim()) {
                         await j('/api/playlist_create?' + QS({ name: newList })); setNewList(''); loadLists()
                       }
                     }} />
            </div>
          </>}

          {tab === 'playlists' && openList !== null && <>
            <p><a onClick={() => { setOpenList(null); loadLists() }}>&lt; back</a> - {openList}</p>
            {items.map((a, i) => (
              <div key={i}>
                {a.title}{' '}
                <a onClick={() => play(a.title, a.episode || '', a.mal_id)}>play</a>{' '}
                <a onClick={async () => { await j('/api/playlist_remove?' + QS({ name: openList, i })); openPlaylist(openList) }}>remove</a>
              </div>
            ))}
            {items.length === 0 && <div className="empty">empty</div>}
          </>}

          {isSearch && searched && items.length === 0 && <div className="empty">no results</div>}
          {tab === 'continue' && searched && items.length === 0 && <div className="empty">nothing watched yet</div>}
        </>}
      </div>

      <div className={'toast' + (toast || playState ? ' show' : '')}>
        {playState
          ? <span className={playState.state}>
              {playState.state === 'loading' ? '... ' : playState.state === 'error' ? '! ' : ''}
              {playState.msg}
              {playState.state === 'error' && <> <a onClick={() => setPlayState(null)}>dismiss</a></>}
            </span>
          : toast}
      </div>
    </>
  )
}
