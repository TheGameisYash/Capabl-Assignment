function CategoryTabs({ categories, counts, selected, onSelect }) {
  return (
    <div className="category-tabs">
      {categories.map((category) => (
        <button
          key={category}
          className={`category-tab ${selected === category ? 'active' : ''}`}
          onClick={() => onSelect(category)}
          type="button"
        >
          <span className="category-tab__label">{category}</span>
          <span className="category-tab__count">{counts?.[category] ?? 0}</span>
        </button>
      ))}
    </div>
  )
}

export default CategoryTabs