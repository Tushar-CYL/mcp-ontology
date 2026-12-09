import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  ArrowRight, ChevronRight, Database, GitBranch, Layers, MessageSquareText, Network, Scale, Sparkles,
} from 'lucide-react'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { readSession } from '../../session'
import { AuthModal } from './AuthModal'
import './landing.css'

const NAV = [
  { id: 'platform', label: 'Platform' },
  { id: 'capabilities', label: 'Capabilities' },
  { id: 'industries', label: 'Industries' },
  { id: 'technology', label: 'Technology' },
  { id: 'about', label: 'About' },
] as const

const CAPABILITIES = [
  {
    title: 'Ontology Intelligence',
    body: 'Create a structured representation of business concepts, classifications, properties and relationships.',
    icon: Network,
  },
  {
    title: 'Knowledge Graph',
    body: 'Connect enterprise entities and discover complex relationships across business domains.',
    icon: GitBranch,
  },
  {
    title: 'Context Intelligence',
    body: 'Bring metadata, documentation, business rules and source information together to provide meaningful context.',
    icon: Layers,
  },
  {
    title: 'Semantic Layer',
    body: 'Translate technical data into business-ready definitions, metrics, dimensions and relationships.',
    icon: Scale,
  },
] as const

const STEPS = [
  {
    n: '01',
    title: 'Connect Data Sources',
    body: 'Connect databases, cloud platforms, APIs, warehouses and enterprise systems.',
  },
  {
    n: '02',
    title: 'Discover and Model',
    body: 'Discover entities, relationships, business concepts and domain ontologies.',
  },
  {
    n: '03',
    title: 'Build Intelligence',
    body: 'Connect the knowledge graph, business context and semantic definitions.',
  },
  {
    n: '04',
    title: 'Activate Intelligence',
    body: 'Enable natural-language business questions, SQL generation, analytics and intelligent insights.',
  },
] as const

const INDUSTRIES = [
  {
    title: 'Pharma & Life Sciences',
    points: ['Drug and molecule relationships', 'Clinical and research data', 'Regulatory and scientific knowledge'],
  },
  {
    title: 'Consumer Goods & CPG',
    points: ['Product and brand relationships', 'Supply chain intelligence', 'Customer and market understanding'],
  },
  {
    title: 'Retail',
    points: ['Product catalog intelligence', 'Customer relationships', 'Sales and inventory context'],
  },
] as const

const ARCH = [
  'Data Sources', 'Ontology', 'Knowledge Graph', 'Context', 'Semantic Layer', 'AI Intelligence', 'Business Applications',
] as const

function scrollToId(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function Reveal({ children, className = '' }: { children: ReactNode; className?: string }) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      className={className}
      initial={reduce ? false : { opacity: 0, y: 28 }}
      whileInView={reduce ? undefined : { opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.2 }}
      transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  )
}

/** Public EY Ontology Intelligence landing — no app chrome. */
export function LandingPage() {
  useDocumentTitle('Strata')
  const [params, setParams] = useSearchParams()
  const signedIn = Boolean(readSession())
  const next = params.get('next') || '/tools/ontology'
  const wantSignIn = params.get('signin') === '1'
  const [authOpen, setAuthOpen] = useState(wantSignIn)

  useEffect(() => {
    if (wantSignIn) setAuthOpen(true)
  }, [wantSignIn])

  const openAuth = () => {
    setAuthOpen(true)
    const nextParams = new URLSearchParams(params)
    nextParams.set('signin', '1')
    setParams(nextParams, { replace: true })
  }

  const closeAuth = () => {
    setAuthOpen(false)
    const nextParams = new URLSearchParams(params)
    nextParams.delete('signin')
    setParams(nextParams, { replace: true })
  }

  const year = useMemo(() => new Date().getFullYear(), [])

  if (signedIn && !wantSignIn) {
    return <Navigate to="/tools/ontology" replace />
  }

  return (
    <div className="lp">
      <a className="lp-skip" href="#main">Skip to content</a>

      <header className="lp-nav">
        <div className="lp-nav__brand" aria-label="EY">
          <img src="/ey-com-logo.png" alt="EY" className="lp-nav__logo" width={36} height={36} />
        </div>
        <div className="lp-nav__crumbs" aria-label="Breadcrumb">
          <span className="lp-nav__crumb-label">Workspace</span>
          <ChevronRight size={13} aria-hidden="true" />
          <span className="lp-nav__crumb-current">Strata</span>
        </div>
        <nav className="lp-nav__links" aria-label="Primary">
          {NAV.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => scrollToId(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <div className="lp-nav__right">
          <button type="button" className="lp-btn lp-btn--primary" onClick={openAuth}>
            Get Started
          </button>
        </div>
      </header>

      <main id="main">
        <section className="lp-hero" id="top">
          <div className="lp-hero__copy">
            <p className="lp-eyebrow">EY · Strata</p>
            <h1>Transform Enterprise Data Into Business Intelligence.</h1>
            <p className="lp-lead">
              Connect data, understand business relationships and unlock enterprise intelligence through ontology,
              knowledge graphs, semantic context and AI-powered reasoning.
            </p>
            <div className="lp-hero__cta">
              <button type="button" className="lp-btn lp-btn--primary lp-btn--lg" onClick={openAuth}>
                Get Started <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </section>

        <section className="lp-section lp-section--light" id="platform">
          <Reveal>
            <div className="lp-section__head">
              <p className="lp-eyebrow">Platform</p>
              <h2>One Connected Intelligence Foundation.</h2>
              <p className="lp-lead">
                Bring enterprise data, business meaning and relationships together in a unified intelligence foundation.
              </p>
            </div>
          </Reveal>
          <div className="lp-cap-grid" id="capabilities">
            {CAPABILITIES.map((cap, i) => {
              const Icon = cap.icon
              return (
                <Reveal key={cap.title} className="lp-cap">
                  <span className="lp-cap__index">0{i + 1}</span>
                  <Icon size={22} aria-hidden="true" />
                  <h3>{cap.title}</h3>
                  <p>{cap.body}</p>
                </Reveal>
              )
            })}
          </div>
        </section>

        <section className="lp-section" id="about">
          <Reveal>
            <div className="lp-section__head">
              <p className="lp-eyebrow">How it works</p>
              <h2>From Disconnected Data to Connected Intelligence.</h2>
            </div>
          </Reveal>
          <ol className="lp-steps">
            {STEPS.map((step, i) => (
              <Reveal key={step.n} className="lp-step">
                <span className="lp-step__n">{step.n}</span>
                <div>
                  <h3>{step.title}</h3>
                  <p>{step.body}</p>
                </div>
                {i < STEPS.length - 1 ? <span className="lp-step__rail" aria-hidden="true" /> : null}
              </Reveal>
            ))}
          </ol>
        </section>

        <section className="lp-section lp-section--light" id="industries">
          <Reveal>
            <div className="lp-section__head">
              <p className="lp-eyebrow">Industries</p>
              <h2>Built for Complex Enterprise Domains.</h2>
            </div>
          </Reveal>
          <div className="lp-industries">
            {INDUSTRIES.map((ind) => (
              <Reveal key={ind.title} className="lp-industry">
                <h3>{ind.title}</h3>
                <ul>
                  {ind.points.map((p) => <li key={p}>{p}</li>)}
                </ul>
              </Reveal>
            ))}
          </div>
        </section>

        <section className="lp-section" id="ask">
          <Reveal>
            <div className="lp-section__head">
              <p className="lp-eyebrow">AI-powered business intelligence</p>
              <h2>Ask Questions. Understand Relationships. Discover Insights.</h2>
            </div>
          </Reveal>
          <Reveal className="lp-mock">
            <div className="lp-mock__chat">
              <div className="lp-mock__user">
                <MessageSquareText size={15} aria-hidden="true" />
                <p>Which product categories generated the highest revenue in India last quarter?</p>
              </div>
              <div className="lp-mock__bot">
                <p>
                  Based on the published semantic metrics and product–market relationships, Beauty Care and
                  Personal Wash led revenue in India last quarter. Figures below are illustrative of the answer
                  pattern — not live enterprise results.
                </p>
                <pre className="lp-mock__sql">{`SELECT category, SUM(revenue) AS revenue
FROM sem.revenue_by_category
WHERE market = 'India'
  AND quarter = '2025-Q3'
GROUP BY category
ORDER BY revenue DESC;`}</pre>
                <div className="lp-mock__table-wrap">
                  <table>
                    <thead>
                      <tr><th>Category</th><th>Revenue</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>Beauty Care</td><td>₹184.2M</td></tr>
                      <tr><td>Personal Wash</td><td>₹151.8M</td></tr>
                      <tr><td>Home Care</td><td>₹97.4M</td></tr>
                    </tbody>
                  </table>
                </div>
                <div className="lp-mock__bars" aria-hidden="true">
                  <div style={{ width: '92%' }} /><div style={{ width: '76%' }} /><div style={{ width: '49%' }} />
                </div>
                <p className="lp-mock__note">Illustrative mockup · grounded by ontology · graph · context · semantic definitions</p>
              </div>
            </div>
          </Reveal>
        </section>

        <section className="lp-section lp-section--light" id="technology">
          <Reveal>
            <div className="lp-section__head">
              <p className="lp-eyebrow">Technology</p>
              <h2>An Intelligence Architecture Designed for Enterprise Data.</h2>
            </div>
          </Reveal>
          <Reveal className="lp-arch">
            {ARCH.map((label, i) => (
              <div key={label} className="lp-arch__item">
                <span>{label}</span>
                {i < ARCH.length - 1 ? <ArrowRight size={14} aria-hidden="true" /> : null}
              </div>
            ))}
          </Reveal>
          <Reveal className="lp-arch__icons">
            <Database size={18} aria-hidden="true" />
            <Network size={18} aria-hidden="true" />
            <GitBranch size={18} aria-hidden="true" />
            <Layers size={18} aria-hidden="true" />
            <Scale size={18} aria-hidden="true" />
            <Sparkles size={18} aria-hidden="true" />
            <MessageSquareText size={18} aria-hidden="true" />
          </Reveal>
        </section>

        <section className="lp-cta">
          <Reveal>
            <h2>Give Your Enterprise Data Meaning.</h2>
            <p>
              Build a connected foundation for business understanding, intelligent discovery and AI-powered
              decision-making.
            </p>
          </Reveal>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-footer__top">
          <div className="lp-footer__brand">
            <img src="/ey-com-logo.png" alt="EY" width={32} height={32} />
            <div>
              <strong>Strata</strong>
              <span>Enterprise knowledge for AI</span>
            </div>
          </div>
          <div className="lp-footer__cols">
            <div>
              <p>Platform</p>
              <button type="button" onClick={() => scrollToId('platform')}>Overview</button>
              <button type="button" onClick={() => scrollToId('capabilities')}>Capabilities</button>
            </div>
            <div>
              <p>Explore</p>
              <button type="button" onClick={() => scrollToId('industries')}>Industries</button>
              <button type="button" onClick={() => scrollToId('technology')}>Technology</button>
            </div>
            <div>
              <p>Legal</p>
              <span>Privacy</span>
              <span>Contact</span>
            </div>
          </div>
        </div>
        <div className="lp-footer__bottom">
          <span>© {year} EY. Strata.</span>
        </div>
      </footer>

      <AuthModal open={authOpen} onClose={closeAuth} next={next} />
    </div>
  )
}
