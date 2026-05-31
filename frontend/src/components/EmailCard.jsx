import { useMemo, useState } from 'react'

const categoryTheme = {
  'Action Required': { label: 'Action', icon: '⚠', className: 'category-pill action' },
  'Invoices/Billing': { label: 'Billing', icon: '₹', className: 'category-pill billing' },
  Newsletters: { label: 'News', icon: '✦', className: 'category-pill newsletters' },
  Social: { label: 'Social', icon: '◉', className: 'category-pill social' },
  Personal: { label: 'Personal', icon: '☺', className: 'category-pill personal' },
  Other: { label: 'Other', icon: '•', className: 'category-pill other' },
}

function formatDate(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString(undefined, {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function EmailCard({ email }) {
  const [expanded, setExpanded] = useState(false)

  const isEnriched = Boolean(email.summary && email.category && email.priority)

  const senderName = useMemo(() => {
    if (!email.sender) return 'Unknown sender'
    return email.sender.split('<')[0].trim().replace(/"/g, '') || email.sender
  }, [email.sender])

  const category = categoryTheme[email.category] || categoryTheme.Other

  return (
    <article className={`email-card ${expanded ? 'expanded' : ''}`}>
      <button
        type="button"
        className="email-card__main"
        onClick={() => setExpanded((prev) => !prev)}
      >
        <div className="email-card__top">
          <div className="email-card__sender-wrap">
            <span className="email-card__sender">{senderName}</span>
          </div>
          <span className="email-card__date">{formatDate(email.date)}</span>
        </div>

        <h3 className="email-card__subject">{email.subject || 'No Subject'}</h3>

        <div className="email-card__summary-wrap">
          {isEnriched ? (
            <p className="email-card__summary">{email.summary}</p>
          ) : (
            <div className="email-card__summary-skeleton">
              <span className="shimmer-line long" />
              <span className="shimmer-line medium" />
            </div>
          )}
        </div>

        <div className="email-card__bottom">
          {isEnriched ? (
            <>
              <span className={category.className}>
                <span>{category.icon}</span>
                <span>{category.label}</span>
              </span>

              <span className={`priority-pill ${email.priority}`}>
                <span className={`priority-dot ${email.priority}`} />
                {email.priority}
              </span>
            </>
          ) : (
            <span className="email-card__pending">Analyzing email…</span>
          )}

          <span className="email-card__toggle">{expanded ? '▲' : '▼'}</span>
        </div>
      </button>

      {expanded ? (
        <div className="email-card__details">
          <dl className="email-card__meta">
            <div>
              <dt>From</dt>
              <dd>{email.sender || 'Unknown sender'}</dd>
            </div>

            {email.action_item ? (
              <div>
                <dt>Action</dt>
                <dd>{email.action_item}</dd>
              </div>
            ) : null}

            {email.deadline_hint ? (
              <div>
                <dt>Deadline</dt>
                <dd>{email.deadline_hint}</dd>
              </div>
            ) : null}
          </dl>

          <div className="email-card__detail-body">
            <strong>Preview</strong>
            <p>{email.summary || email.snippet || 'No preview available.'}</p>
          </div>
        </div>
      ) : null}
    </article>
  )
}

export default EmailCard