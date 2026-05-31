function AtAGlance({ items, loading }) {
  return (
    <section className="glance-card">
      <div className="glance-header">
        <h2>⚡ At a Glance — Your Priorities</h2>
      </div>

      {loading ? (
        <ul className="glance-list glance-list--loading">
          {[1, 2, 3, 4, 5].map((n) => (
            <li key={n} className="glance-item">
              <span className="glance-index">{n}</span>
              <div className="glance-text">
                <span className="shimmer-line long" />
              </div>
            </li>
          ))}
        </ul>
      ) : items?.length ? (
        <ul className="glance-list">
          {items.map((item, index) => (
            <li key={index} className="glance-item">
              <span className="glance-index">{index + 1}</span>
              <div className="glance-text">
                {typeof item === 'string' ? (
                  <strong>{item}</strong>
                ) : (
                  <>
                    <strong>{item?.title || item?.priority || JSON.stringify(item)}</strong>
                    {item?.reason && <div className="glance-reason">{item.reason}</div>}
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="glance-empty">No major priorities found in the latest emails.</p>
      )}
    </section>
  )
}

export default AtAGlance