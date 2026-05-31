import EmailCard from './EmailCard'

function SkeletonCard({ index }) {
  return (
    <div className="email-card email-card--skeleton" style={{ animationDelay: `${index * 50}ms` }}>
      <div className="email-card__top">
        <span className="shimmer-line medium" />
        <span className="shimmer-line short" />
      </div>
      <div style={{ marginTop: 14 }}>
        <span className="shimmer-line long" />
      </div>
      <div style={{ marginTop: 14 }}>
        <span className="shimmer-line long" />
        <span className="shimmer-line medium" style={{ marginTop: 10 }} />
      </div>
    </div>
  )
}

function EmailList({ emails, loading }) {
  if (loading) {
    return (
      <section className="email-list">
        {Array.from({ length: 6 }).map((_, index) => (
          <SkeletonCard key={index} index={index} />
        ))}
      </section>
    )
  }

  if (!emails?.length) {
    return (
      <section className="email-list email-list--empty">
        <p>No emails match your current filters.</p>
      </section>
    )
  }

  return (
    <section className="email-list">
      {emails.map((email) => (
        <EmailCard key={email.id} email={email} />
      ))}
    </section>
  )
}

export default EmailList