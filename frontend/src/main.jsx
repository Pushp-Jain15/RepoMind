import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowDown, ArrowRight, ArrowUpRight, Braces, ChevronRight, CircleHelp,
  Clock3, Code2, GitBranch, GitFork, GitPullRequest, Github, LayoutDashboard, Link2,
  LoaderCircle, Search, ShieldCheck, Sparkles, Star, Users, X,
} from 'lucide-react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import './styles.css'

const navigation = [
  ['Overview', LayoutDashboard], ['File risk', ShieldCheck],
  ['Code quality', Code2], ['History', Clock3],
]
const riskColors = { HIGH: '#eb745f', MEDIUM: '#eab35a', LOW: '#4bbf9b' }
const languageColors = ['#397bee', '#56bdb4', '#a98aec', '#f0a95a', '#8597ab']
const number = value => value == null ? '—' : new Intl.NumberFormat().format(value)
const titleCase = value => value?.toLowerCase().replaceAll('_', ' ') ?? ''
const formatDate = value => value && new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

async function api(path, options) {
  const response = await fetch(path, options)
  const data = await response.json()
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed. Please try again.')
  }
  return data
}

function App() {
  const [report, setReport] = useState(null)
  const [url, setUrl] = useState('')
  const [page, setPage] = useState('Overview')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [history, setHistory] = useState([])
  const [historyBusy, setHistoryBusy] = useState(false)
  const [ai, setAi] = useState(false)

  useEffect(() => {
    api('/api/demo').then(setReport).catch(err => setError(err.message))
    api('/api/settings').then(data => setAi(data.ai_enabled)).catch(() => {})
  }, [])

  useEffect(() => {
    if (page !== 'History') return
    let active = true
    setHistoryBusy(true)
    api('/api/history')
      .then(items => { if (active) setHistory(items) })
      .catch(err => { if (active) setError(err.message) })
      .finally(() => { if (active) setHistoryBusy(false) })
    return () => { active = false }
  }, [page])

  function navigate(nextPage) {
    setPage(nextPage)
    setError('')
    window.scrollTo({ top: 0 })
  }

  async function load(path, nextUrl) {
    setBusy(true)
    setError('')
    try {
      const result = await api(path)
      setReport(result)
      setUrl(nextUrl ?? result.repository.url ?? '')
      setSelected(null)
      navigate('Overview')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function analyze(event) {
    event.preventDefault()
    load('/analyze?' + new URLSearchParams({ github_url: url.trim() }), url.trim())
  }

  const repo = report?.repository
  return (
    <div className="shell">
      <aside className="sidebar">
        <button className="brand" onClick={() => navigate('Overview')}>
          <span className="brand-icon"><Braces size={20} /></span>
          <span>RepoMind<small>Repository intelligence</small></span>
        </button>
        <nav aria-label="Dashboard sections">
          {navigation.map(([label, Icon]) => (
            <button key={label} className={page === label ? 'nav-item active' : 'nav-item'}
              aria-current={page === label ? 'page' : undefined} onClick={() => navigate(label)}>
              <Icon size={17} /> <span>{label}</span>
            </button>
          ))}
        </nav>
        <a className="nav-item api-link" href="/docs" target="_blank" rel="noreferrer">
          <CircleHelp size={17} /> API documentation <ArrowUpRight size={14} />
        </a>
      </aside>

      <main>
        <div className="topbar">
          <span><Github size={17} /> Repository workspace</span>
          <button className="text-button sample-link" disabled={busy} onClick={() => load('/api/demo', '')}>
            Load sample report
          </button>
        </div>
        <div className="content">
          <header className="page-heading">
            <h1>{page === 'Overview' ? 'Repository overview' : page === 'History' ? 'Analysis history' : page}</h1>
            <p>{{
              Overview: 'Review repository health, recent activity, and files that need attention.',
              'File risk': 'Inspect the evidence behind each file’s review priority.',
              'Code quality': 'Compare size, code density, and Python complexity across sampled files.',
              History: 'Reopen previous GitHub repository analyses.',
            }[page]}</p>
          </header>
          <form className="analysis-form panel" onSubmit={analyze}>
            <label htmlFor="repo-url">GitHub repository URL</label>
            <div className="form-row">
              <div className="url-input"><Link2 size={18} /><input id="repo-url" type="url"
                required value={url} maxLength={512} onChange={event => setUrl(event.target.value)}
                placeholder="https://github.com/owner/repository" /></div>
              <button className="primary" disabled={busy}>
                {busy ? <LoaderCircle className="spin" size={17} /> : <ArrowRight size={17} />}
                {busy ? 'Analyzing…' : 'Analyze repository'}
              </button>
            </div>
            {busy && <p role="status">Fetching GitHub metadata, commit details, and source files…</p>}
          </form>
          {error && <div className="feedback error" role="alert">{error}</div>}

          {page === 'History' ? (
            <History entries={history} pending={historyBusy} busy={busy} open={id => load('/api/history/' + id)} />
          ) : report && (
            <>
              <section className="repo-heading" aria-label="Current repository">
                <div className="repo-icon"><Github size={24} /></div>
                <div>
                  <div className="repo-title"><h2>{repo.full_name}</h2>
                    {report.demo && <span className="tag">Sample data</span>}</div>
                  <p>{repo.description || 'No repository description provided.'}</p>
                  <span className="branch"><GitBranch size={13} /> {repo.default_branch}</span>
                </div>
                {repo.url && <a className="secondary github-link" href={repo.url} target="_blank" rel="noreferrer">
                  View on GitHub <ArrowUpRight size={15} /></a>}
              </section>
              {report.warnings?.map(warning => (
                <div key={warning} className="feedback warning" role="status">{warning}</div>
              ))}
              {page === 'Overview' && <>
                <Metrics report={report} />
                <div className="chart-grid">
                  <Health report={report} />
                  <RiskChart report={report} />
                  <Languages languages={report.languages} />
                </div>
                <RiskTable report={report} compact open={setSelected} more={() => navigate('File risk')} />
              </>}
              {page === 'File risk' && <RiskTable report={report} open={setSelected} />}
              {page === 'Code quality' && <CodeTable report={report} open={setSelected} />}
              <footer>
                {number(report.commits.detail_sample)} commit details analyzed (up to {report.coverage.commit_limit}) ·{' '}
                {number(Object.keys(report.code_metrics).length)} of {number(report.file_structure.source_file_count)}
                {' '}source files measured (up to {report.coverage.code_limit}). Contributor and open issue/PR counts are sampled.
                {report.analyzed_at && <span> · Analyzed {formatDate(report.analyzed_at)}</span>}
              </footer>
            </>
          )}
          {!report && !error && page !== 'History' && <p role="status">Loading dashboard…</p>}
        </div>
      </main>
      {selected && <FileDetail row={selected} report={report} ai={ai} close={() => setSelected(null)} />}
    </div>
  )
}

function Metrics({ report }) {
  const cards = [
    [Star, 'Stars', report.repository.stars], [GitFork, 'Forks', report.repository.forks],
    [Users, 'Contributors sampled', report.contributors.total],
    [GitBranch, 'Commits listed', report.commits.analyzed],
    [Activity, 'Open issues sampled', report.issues.actual_open_issues],
    [GitPullRequest, 'Open PRs sampled', report.issues.open_pull_requests],
  ]
  return <div className="stat-grid">
    {cards.map(([Icon, name, value]) => <article className="panel stat" key={name}>
      <Icon size={17} /><span>{name}</span><strong>{number(value)}</strong>
    </article>)}
  </div>
}

function Health({ report }) {
  const health = report.health_score
  return <article className="panel chart-card">
    <h3>Repository health</h3>
    <p>Heuristic based on sampled development activity</p>
    {health ? <>
      <div className="health-value">{health.score}<span> / 100</span><span className="health-tag">{titleCase(health.category)}</span></div>
      <meter min="0" max="100" value={health.score} aria-label="Repository health score" />
      <div className="health-list">
        {Object.entries(report.health_indicators).map(([label, value]) => (
          <div key={label}><span>{titleCase(label)}</span><strong>{titleCase(value)}</strong></div>
        ))}
      </div>
    </> : <div className="empty">Insufficient data to score health.</div>}
  </article>
}

function RiskChart({ report }) {
  const values = ['HIGH', 'MEDIUM', 'LOW'].map(level => ({
    name: titleCase(level), value: report.risk_summary[level.toLowerCase() + '_risk_files'],
    color: riskColors[level],
  }))
  const total = report.risk_summary.total_risky_files
  return <article className="panel chart-card">
    <h3>File risk distribution</h3><p>Rule-based review priorities</p>
    {total ? <div className="donut">
      <ResponsiveContainer width="100%" height={134}>
        <PieChart><Pie data={values} dataKey="value" innerRadius={43} outerRadius={59} stroke="none"
          startAngle={90} endAngle={-270} isAnimationActive={false}>
          {values.map(item => <Cell key={item.name} fill={item.color} />)}
        </Pie><Tooltip /></PieChart>
      </ResponsiveContainer>
      <div className="donut-label"><strong>{number(total)}</strong><span>files</span></div>
    </div> : <div className="empty">No files in the analyzed sample.</div>}
    <div className="legend">
      {values.map(item => <div key={item.name}><i style={{ background: item.color }} /> {item.name}
        <strong>{number(item.value)}</strong></div>)}
    </div>
  </article>
}

function Languages({ languages }) {
  const ordered = Object.entries(languages).sort((a, b) => b[1] - a[1])
  const total = ordered.reduce((sum, [, bytes]) => sum + bytes, 0)
  const largest = ordered.slice(0, 4)
  if (ordered.length > 4) largest.push(['Other', ordered.slice(4).reduce((sum, [, bytes]) => sum + bytes, 0)])
  return <article className="panel chart-card">
    <h3>Languages</h3><p>Share of bytes reported by GitHub</p>
    {total ? <>
      <div className="language-bar" aria-hidden="true">
        {largest.map(([name, bytes], index) => <i key={name}
          style={{ flex: bytes, background: languageColors[index] }} />)}
      </div>
      <div className="legend language-legend">
        {largest.map(([name, bytes], index) => <div key={name}>
          <i style={{ background: languageColors[index] }} /> {name}
          <strong>{(100 * bytes / total).toFixed(1)}%</strong>
        </div>)}
      </div>
    </> : <div className="empty">No language data available.</div>}
  </article>
}

function RiskTable({ report, open, compact = false, more }) {
  const [search, setSearch] = useState('')
  const [level, setLevel] = useState('ALL')
  const [sort, setSort] = useState('risk_score')
  const visible = report.file_risk.filter(row => (
    row.file.toLowerCase().includes(search.toLowerCase()) && (level === 'ALL' || row.risk_level === level)
  )).sort((a, b) => (b[sort] ?? -1) - (a[sort] ?? -1))
  const rows = compact ? visible.slice(0, 6) : visible
  const showML = report.model.available && report.model.scored_files > 0

  return <section className="panel table-panel">
    <header className="table-heading">
      <div><h3>{compact ? 'Files to review' : 'File review priorities'}</h3>
        <p>{showML ? report.model.name + ' scores shown for measured files' : 'Priority scores combine code and commit signals'}</p></div>
      {compact && <button className="secondary" onClick={more}>View all <ArrowRight size={15} /></button>}
    </header>
    {!compact && <div className="filters">
      <label className="search-input"><Search size={16} /><input aria-label="Filter by file path"
        placeholder="Filter by file path" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <select aria-label="Risk level" value={level} onChange={e => setLevel(e.target.value)}>
        <option value="ALL">All levels</option><option value="HIGH">High</option>
        <option value="MEDIUM">Medium</option><option value="LOW">Low</option>
      </select>
      <select aria-label="Sort files" value={sort} onChange={e => setSort(e.target.value)}>
        <option value="risk_score">Priority score</option><option value="churn">Churn</option>
        <option value="changes">Changes</option>{showML && <option value="ml_score">Model score</option>}
      </select>
    </div>}
    {showML && !compact && <div className="model-note">
      <strong>Model target</strong> {report.model.target}. Held-out F1 {report.model.evaluation.test.f1.toFixed(2)} ·
      ROC-AUC {report.model.evaluation.test.roc_auc.toFixed(2)}.
      {report.model.scope && <p>{report.model.scope}</p>}
    </div>}
    {rows.length ? <div className="table-scroll"><table>
      <thead><tr><th scope="col">File</th><th scope="col">Level</th><th scope="col">Score <ArrowDown size={12} /></th>
        <th scope="col">Churn</th><th scope="col">Main signal</th>{showML && <th scope="col">Model score</th>}</tr></thead>
      <tbody>{rows.map(row => <tr key={row.file}>
        <td><button className="file-link" onClick={() => open(row)}><Code2 size={15} />{row.file}</button></td>
        <td><RiskBadge level={row.risk_level} /></td><td><strong>{row.risk_score}</strong><span className="muted"> / 100</span></td>
        <td>{number(row.churn)}</td><td className="muted">{row.reasons[0] || 'No threshold reached'}</td>
        {showML && <td>{row.ml_score == null ? '—' : row.ml_score.toFixed(2)}</td>}
      </tr>)}</tbody>
    </table></div> : <div className="empty">No files match the current view.</div>}
  </section>
}

function RiskBadge({ level }) {
  return <span className={'risk-tag ' + level.toLowerCase()}><i />{titleCase(level)}</span>
}

function CodeTable({ report, open }) {
  const [sort, setSort] = useState('total_lines')
  const rows = Object.entries(report.code_metrics).sort(([, a], [, b]) => (b[sort] ?? -1) - (a[sort] ?? -1))
  const risk = new Map(report.file_risk.map(row => [row.file, row]))
  const settings = [
    ['total_lines', 'Lines'], ['code_lines', 'Code lines'], ['blank_lines', 'Blank lines'],
    ['comment_lines', 'Comments'], ['file_size_kb', 'Size (KB)'], ['code_density', 'Density (%)'],
    ['complexity', 'Complexity'],
  ]
  return <section className="panel table-panel">
    <header className="table-heading"><div><h3>Source code metrics</h3>
      <p>Complexity is the maximum cyclomatic complexity among blocks in each Python file.</p></div></header>
    {rows.length ? <div className="table-scroll"><table>
      <thead><tr><th scope="col">File</th>{settings.map(([key, label]) => (
        <th key={key} scope="col" aria-sort={key === sort ? 'descending' : 'none'}>
          <button className="sort-button" onClick={() => setSort(key)}>{label}
            {key === sort && <ArrowDown size={12} />}</button></th>
      ))}</tr></thead>
      <tbody>{rows.map(([path, row]) => <tr key={path}>
        <td><button className="file-link" onClick={() => open(risk.get(path))}><Code2 size={15} />{path}</button></td>
        {settings.map(([key]) => <td key={key}>{number(row[key])}</td>)}
      </tr>)}</tbody>
    </table></div> : <div className="empty">No source metrics available for this repository.</div>}
  </section>
}

function History({ entries, pending, busy, open }) {
  return <section className="panel table-panel">
    <header className="table-heading"><div><h3>Saved reports</h3><p>Live analyses are stored in SQLite.</p></div></header>
    {pending ? <div className="empty" role="status">Loading saved reports…</div> : !entries.length ?
      <div className="empty">Run a GitHub analysis to add a report to history.</div> :
      <div className="table-scroll"><table>
        <thead><tr><th scope="col">Repository</th><th scope="col">Analyzed</th><th scope="col">Report</th></tr></thead>
        <tbody>{entries.map(item => <tr key={item.id}>
          <td>{item.repository}</td><td>{formatDate(item.analyzed_at)}</td>
          <td>{item.available ? <button className="text-button" disabled={busy} onClick={() => open(item.id)}>
            Open report <ChevronRight size={14} /></button> : 'Summary only'}</td>
        </tr>)}</tbody>
      </table></div>}
  </section>
}

function FileDetail({ row, report, ai, close }) {
  const dialog = React.useRef(null)
  const [summary, setSummary] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const data = report.code_metrics[row.file]
  useEffect(() => { dialog.current.showModal() }, [])

  async function explain() {
    setBusy(true)
    setError('')
    try {
      const result = await api('/api/explain', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file: row.file, analysis_id: report.analysis_id ?? null }),
      })
      setSummary(result.text)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return <dialog ref={dialog} onCancel={close} aria-labelledby="file-detail-title">
    <div className="detail-head">
      <div><h2 id="file-detail-title">{row.file}</h2><div className="detail-score">
        <RiskBadge level={row.risk_level} /> <strong>{row.risk_score}/100</strong> review priority
      </div></div>
      <button className="icon-button" aria-label="Close file details" onClick={close} autoFocus><X size={19} /></button>
    </div>
    <dl className="detail-metrics">
      {[
        ['Changes', row.changes], ['Churn', row.churn], ['Contributors', row.contributor_count],
        ['Recent changes', row.recent_changes], ['Lines of code', data?.total_lines], ['Complexity', data?.complexity],
      ].map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{number(value)}</dd></div>)}
    </dl>
    <h3>Evidence and recommendations</h3>
    {row.evidence.length ? <ul className="evidence">
      {row.evidence.map(item => <li key={item.signal}><strong>{item.reason} · {number(item.value)}</strong>
        <p>{item.action}</p></li>)}</ul> : <p className="muted">No configured thresholds were reached in the analyzed sample.</p>}
    {row.co_changes?.length > 0 && <><h3>Frequently changed together</h3><ul className="cochanges">
      {row.co_changes.map(item => <li key={item.file}>{item.file} <strong>{item.commits} commits</strong></li>)}</ul></>}
    {data?.complex_blocks?.some(block => block.complexity >= 5) && <>
      <h3>Python blocks to review for test coverage</h3>
      <ul className="cochanges">{data.complex_blocks.filter(block => block.complexity >= 5).map(block =>
        <li key={block.line + block.name}>{block.name}, line {block.line} <strong>Complexity {block.complexity}</strong></li>
      )}</ul>
    </>}
    <div className="ai-box">
      <h3><Sparkles size={17} /> AI explanation</h3>
      {summary ? <p role="status">{summary}</p> : ai ? <>
        <p>Generate a summary from this file path and the evidence above. Those fields are sent to OpenAI.</p>
        <button className="secondary" disabled={busy} onClick={explain}>{busy ? 'Generating…' : 'Generate explanation'}</button>
      </> : <p>Set a server-side OpenAI API key to enable generated explanations.</p>}
      {error && <div className="feedback error" role="alert">{error}</div>}
    </div>
  </dialog>
}

createRoot(document.getElementById('root')).render(<App />)
