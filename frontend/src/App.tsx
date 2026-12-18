import './App.css'

const modules = [
  {
    name: '库存',
    description: '用自然语言录入食材，确认后保存到库存。',
  },
  {
    name: '推荐',
    description: '根据现有食材匹配标准菜谱，查看缺失和待确认项。',
  },
  {
    name: '发现菜品',
    description: '输入目标菜品，优先查找标准菜谱，再按来源策略回退。',
  },
  {
    name: '采购清单',
    description: '汇总缺失食材，区分确定数量和需要确认的项目。',
  },
  {
    name: '视频',
    description: '检索真实教程链接，并明确区分视频结果与平台搜索入口。',
  },
]

function App() {
  return (
    <div className="app-shell">
      <header className="hero">
        <p className="eyebrow">Milestone 0 · 工程脚手架</p>
        <h1>Cooking Assistant</h1>
        <p className="lede">
          从“冰箱里有什么”到“今天做什么、还缺什么”的烹饪助手。当前已完成前后端、数据库与质量门禁的基础骨架，
          业务功能会按计划逐步接入。
        </p>
      </header>

      <main>
        <section aria-labelledby="modules-heading">
          <h2 id="modules-heading">V1 功能模块</h2>
          <ul className="module-grid">
            {modules.map((module) => (
              <li className="module-card" key={module.name}>
                <h3>{module.name}</h3>
                <p>{module.description}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="status-panel" aria-labelledby="status-heading">
          <h2 id="status-heading">当前状态</h2>
          <dl className="status-list">
            <div>
              <dt>后端</dt>
              <dd>
                FastAPI · <code>GET /health</code> 健康检查
              </dd>
            </div>
            <div>
              <dt>前端</dt>
              <dd>React + TypeScript + Vite</dd>
            </div>
            <div>
              <dt>数据库</dt>
              <dd>PostgreSQL 16 · Docker Compose</dd>
            </div>
            <div>
              <dt>质量门禁</dt>
              <dd>Ruff · mypy · pytest · ESLint · Prettier · Vitest</dd>
            </div>
          </dl>
        </section>
      </main>

      <footer>
        <p>匿名模式的数据说明与核心功能将在后续里程碑实现。</p>
      </footer>
    </div>
  )
}

export default App
