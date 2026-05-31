import { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import { useDebounce } from './hooks/useDebounce'
import AtAGlance from './components/AtAGlance'
import CategoryTabs from './components/CategoryTabs'
import EmailList from './components/EmailList'
import Pagination from './components/Pagination'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

const CATEGORIES = [
  'All',
  'Action Required',
  'Invoices/Billing',
  'Newsletters',
  'Social',
  'Personal',
  'Other',
]

const buildUrl = (path) => `${API_BASE}${path}`

function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(null)
  const [userEmail, setUserEmail] = useState('')
  const [emails, setEmails] = useState([])
  const [currentPage, setCurrentPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [totalEmails, setTotalEmails] = useState(0)

  const [loading, setLoading] = useState(true)
  const [enriching, setEnriching] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [glanceLoading, setGlanceLoading] = useState(true)

  const [atAGlance, setAtAGlance] = useState([])
  const [error, setError] = useState('')
  const [selectedCategory, setSelectedCategory] = useState('All')
  const [searchQuery, setSearchQuery] = useState('')

  const debouncedQuery = useDebounce(searchQuery, 250)
  const requestIdRef = useRef(0)

  const fetchJson = useCallback(async (path) => {
    const response = await fetch(buildUrl(path), {
      method: 'GET',
      credentials: 'include',
    })

    if (response.status === 401) {
      throw new Error('UNAUTHORIZED')
    }

    if (!response.ok) {
      throw new Error(`REQUEST_FAILED_${response.status}`)
    }

    return response.json()
  }, [])

  const fetchUserProfile = useCallback(async () => {
    try {
      const data = await fetchJson('/api/auth/user')
      setUserEmail(data.email || '')
    } catch {
      setUserEmail('')
    }
  }, [fetchJson])

  const fetchAtAGlance = useCallback(
    async (forceRefresh = false) => {
      setGlanceLoading(true)
      try {
        const data = await fetchJson(
          `/api/at-a-glance${forceRefresh ? '?refresh=true' : ''}`
        )
        setAtAGlance(Array.isArray(data.items) ? data.items : [])
      } catch (err) {
        if (err.message === 'UNAUTHORIZED') {
          setIsAuthenticated(false)
        }
        setAtAGlance([])
      } finally {
        setGlanceLoading(false)
      }
    },
    [fetchJson]
  )

  const loadPage = useCallback(
    async (page, forceRefresh = false) => {
      const requestId = ++requestIdRef.current

      setLoading(true)
      setEnriching(false)
      setError('')

      try {
        const rawData = await fetchJson(
          `/api/emails?page=${page}${forceRefresh ? '&refresh=true' : ''}`
        )

        if (requestId !== requestIdRef.current) return

        const normalizedEmails = (rawData.emails || []).map((email) => ({
          ...email,
          summary: null,
          category: null,
          priority: null,
          action_item: '',
          deadline_hint: '',
        }))

        setEmails(normalizedEmails)
        setCurrentPage(rawData.page || page)
        setTotalPages(rawData.total_pages || 1)
        setTotalEmails(rawData.total || 0)
        setLoading(false)
        setEnriching(true)

        const enrichData = await fetchJson(
          `/api/emails/enrich?page=${rawData.page || page}${forceRefresh ? '&refresh=true' : ''}`
        )

        if (requestId !== requestIdRef.current) return

        const enrichMap = new Map()
        for (const item of enrichData.enrichments || []) {
          if (item?.id) enrichMap.set(item.id, item)
        }

        setEmails((prev) =>
          prev.map((email) => {
            const enrichment = enrichMap.get(email.id)
            return enrichment
              ? {
                  ...email,
                  summary: enrichment.summary,
                  category: enrichment.category,
                  priority: enrichment.priority,
                  action_item: enrichment.action_item || '',
                  deadline_hint: enrichment.deadline_hint || '',
                }
              : email
          })
        )
      } catch (err) {
        if (err.message === 'UNAUTHORIZED') {
          setIsAuthenticated(false)
          setError('Session expired. Please connect Gmail again.')
        } else {
          setError('Failed to load emails.')
        }
      } finally {
        if (requestId === requestIdRef.current) {
          setLoading(false)
          setEnriching(false)
          setRefreshing(false)
        }
      }
    },
    [fetchJson]
  )

  const checkAuth = useCallback(async () => {
    try {
      const data = await fetchJson('/api/auth/status')
      setIsAuthenticated(Boolean(data.authenticated))

      if (data.authenticated) {
        // Fire ALL THREE in parallel — don't block on each other
        fetchUserProfile()
        loadPage(1)
        fetchAtAGlance()
      } else {
        setLoading(false)
        setGlanceLoading(false)
      }
    } catch {
      setIsAuthenticated(false)
      setError('Cannot connect to backend.')
      setLoading(false)
      setGlanceLoading(false)
    }
  }, [fetchJson, fetchUserProfile, loadPage, fetchAtAGlance])

  useEffect(() => {
    checkAuth()
  }, [checkAuth])

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [currentPage])

  const handleRefresh = async () => {
    setRefreshing(true)
    await loadPage(currentPage, true)
    await fetchAtAGlance(true)
  }

  const handlePageChange = (page) => {
    setCurrentPage(page)
    loadPage(page)
  }

  const handleConnect = async () => {
    setError('')
    try {
      const data = await fetchJson('/api/auth/login')
      if (data.auth_url) {
        window.location.href = data.auth_url
      }
    } catch {
      setError('Failed to initiate login.')
    }
  }

  const handleLogout = () => {
    window.location.href = buildUrl('/api/auth/logout')
  }

  const filteredEmails = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase()

    return emails.filter((email) => {
      const matchesCategory =
        selectedCategory === 'All' || email.category === selectedCategory

      const haystack = [
        email.sender,
        email.subject,
        email.summary,
        email.snippet,
        email.category,
        email.priority,
        email.action_item,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()

      const matchesQuery = !q || haystack.includes(q)

      return matchesCategory && matchesQuery
    })
  }, [emails, selectedCategory, debouncedQuery])

  const categoryCounts = useMemo(() => {
    const counts = Object.fromEntries(CATEGORIES.map((cat) => [cat, 0]))
    counts.All = emails.length

    for (const email of emails) {
      if (email.category && counts[email.category] !== undefined) {
        counts[email.category] += 1
      }
    }

    return counts
  }, [emails])

  if (isAuthenticated === false) {
    return (
      <main className="auth-screen">
        <section className="auth-card">
          <div className="auth-badge">AI Email Intelligence</div>
          <h1>Connect your Gmail</h1>
          <p>
            Turn your inbox into a clean dashboard with AI summaries, category
            grouping, and top priorities extracted from your latest 50 emails.
          </p>

          {error ? <div className="error-banner">{error}</div> : null}

          <button className="primary-btn" onClick={handleConnect}>
            Connect Gmail
          </button>
        </section>
      </main>
    )
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <span className="eyebrow">Email Intelligence Hub</span>
          <h1>Inbox Dashboard</h1>
          <p className="topbar-subtitle">
            {userEmail ? `Connected as ${userEmail}` : 'Analyzing your inbox'}
          </p>
        </div>

        <div className="topbar-actions">
          <button
            className="secondary-btn"
            onClick={handleRefresh}
            disabled={refreshing}
          >
            {refreshing ? 'Refreshing...' : 'Refresh'}
          </button>
          <button className="ghost-btn" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </header>

      {error ? <div className="error-banner">{error}</div> : null}

      <AtAGlance items={atAGlance} loading={glanceLoading} />

      <section className="toolbar">
        <div className="toolbar-meta">
          <strong>{totalEmails}</strong>
          <span>emails</span>
          <span className="toolbar-status">Page {currentPage}</span>
          {enriching ? <span className="toolbar-status">Analyzing page…</span> : null}
        </div>

        <div className="search-input-wrap">
          <input
            className="search-input"
            type="text"
            placeholder="Search sender, subject, summary..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>
      </section>

      <CategoryTabs
        categories={CATEGORIES}
        counts={categoryCounts}
        selected={selectedCategory}
        onSelect={setSelectedCategory}
      />

      <EmailList emails={filteredEmails} loading={loading} />

      <Pagination
        currentPage={currentPage}
        totalPages={totalPages}
        onPageChange={handlePageChange}
      />
    </main>
  )
}

export default App