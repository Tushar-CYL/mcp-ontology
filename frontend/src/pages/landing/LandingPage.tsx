import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useReducedMotion } from 'framer-motion'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { ArrowRight } from 'lucide-react'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { readSession } from '../../session'
import { AuthModal } from './AuthModal'
import './landing.css'

gsap.registerPlugin(ScrollTrigger)

const NAV = [
  { id: 'spine', label: 'How it works' },
  { id: 'layers', label: 'Layers' },
  { id: 'trust', label: 'Trust' },
  { id: 'serve', label: 'Serve' },
] as const

const SPINE = [
  { n: '01', title: 'Connect', body: 'Bring databases, files, and warehouses into one create path.' },
  { n: '02', title: 'Build with AI', body: 'Generate ontology, graph, semantic, and context from the data.' },
  { n: '03', title: 'Certify', body: 'Humans review drafts, approve meaning, and publish versioned assets.' },
  { n: '04', title: 'Serve over MCP', body: 'Agents read only published, pinned versions — never drafts.' },
] as const

const LAYER_BLOCKS = [
  {
    id: 'ontology',
    n: '01',
    title: 'Ontology',
    body: 'Business concepts, classifications, and relationships with clear ownership.',
  },
  {
    id: 'knowledge',
    n: '02',
    title: 'Knowledge Graph',
    body: 'Connected entities across domains so questions can traverse real links.',
  },
  {
    id: 'semantic',
    n: '03',
    title: 'Semantic',
    body: 'How the business counts — metrics, dimensions, and certified definitions.',
  },
  {
    id: 'context',
    n: '04',
    title: 'Context',
    body: 'Rules, evidence, and source trails that explain why an answer holds.',
  },
] as const

const TRUST = [
  {
    title: 'Draft is not published',
    body: 'Build freely. Consumers and agents only see assets that cleared review.',
  },
  {
    title: 'Human certify gate',
    body: 'AI proposes meaning. People decide what becomes the source of truth.',
  },
  {
    title: 'Version-pinned MCP',
    body: 'Agents bind to id@vN with least privilege — stable meaning under change.',
  },
] as const

function scrollToId(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

/** EY-style Strata landing — centered shell, block-wise layer motion. */
export function LandingPage() {
  useDocumentTitle('Strata')
  const [params, setParams] = useSearchParams()
  const signedIn = Boolean(readSession())
  const next = params.get('next') || '/tools/ontology'
  const wantSignIn = params.get('signin') === '1'
  const [authOpen, setAuthOpen] = useState(wantSignIn)
  const reduce = useReducedMotion()
  const rootRef = useRef<HTMLDivElement>(null)
  const year = useMemo(() => new Date().getFullYear(), [])

  useEffect(() => {
    if (wantSignIn) setAuthOpen(true)
  }, [wantSignIn])

  useLayoutEffect(() => {
    const root = rootRef.current
    if (!root || reduce) return

    const ctx = gsap.context(() => {
      gsap.utils.toArray<HTMLElement>('.lp-reveal').forEach((el) => {
        gsap.fromTo(
          el,
          { opacity: 0, y: 28 },
          {
            opacity: 1,
            y: 0,
            duration: 0.65,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: el,
              start: 'top 86%',
              toggleActions: 'play none none none',
            },
          },
        )
      })

      gsap.utils.toArray<HTMLElement>('.lp-layer-block').forEach((el) => {
        gsap.fromTo(
          el,
          { opacity: 0, y: 40 },
          {
            opacity: 1,
            y: 0,
            duration: 0.7,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: el,
              start: 'top 82%',
              toggleActions: 'play none none none',
            },
          },
        )
        gsap.fromTo(
          el.querySelector('.lp-layer-block__bar'),
          { scaleY: 0 },
          {
            scaleY: 1,
            duration: 0.55,
            ease: 'power2.out',
            transformOrigin: 'top',
            scrollTrigger: {
              trigger: el,
              start: 'top 82%',
              toggleActions: 'play none none none',
            },
          },
        )
      })
    }, root)

    return () => ctx.revert()
  }, [reduce])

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

  if (signedIn && !wantSignIn) {
    return <Navigate to="/tools/ontology" replace />
  }

  return (
    <div className={`lp${reduce ? '' : ' lp-motion'}`} ref={rootRef}>
      <a className="lp-skip" href="#main">Skip to content</a>

      <header className="lp-nav">
        <div className="lp-yellow-bar" aria-hidden="true" />
        <div className="lp-wrap lp-nav__inner">
          <div className="lp-nav__brand" aria-label="EY Strata">
            <img src="/ey-com-logo.png" alt="EY" className="lp-nav__logo" width={40} height={40} />
            <div className="lp-nav__titles">
              <span className="lp-nav__wordmark">Strata</span>
              <span className="lp-nav__tag">Shape the future with confidence</span>
            </div>
          </div>
          <nav className="lp-nav__links" aria-label="Primary">
            {NAV.map((item) => (
              <button key={item.id} type="button" onClick={() => scrollToId(item.id)}>
                {item.label}
              </button>
            ))}
          </nav>
          <div className="lp-nav__right">
            <button type="button" className="lp-btn lp-btn--ghost" onClick={openAuth}>
              Sign in
            </button>
            <button type="button" className="lp-btn lp-btn--primary" onClick={openAuth}>
              Get started
            </button>
          </div>
        </div>
      </header>

      <main id="main">
        <section className="lp-hero" id="top">
          <div className="lp-wrap lp-hero__grid">
            <div className="lp-hero__copy lp-reveal">
              <p className="lp-eyebrow">EY · Strata</p>
              <h1>
                Certified meaning
                <br />
                under every agent.
              </h1>
              <p className="lp-lead">
                Connect data, let AI build the ontology stack, certify what is true, publish once —
                then serve agents over MCP without owning the client’s storage.
              </p>
              <p className="lp-status">Certified · published · version-pinned</p>
              <div className="lp-hero__cta">
                <button type="button" className="lp-btn lp-btn--primary lp-btn--lg" onClick={openAuth}>
                  Get started <ArrowRight size={16} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="lp-btn lp-btn--line lp-btn--lg"
                  onClick={() => scrollToId('layers')}
                >
                  See the layers
                </button>
              </div>
            </div>
            <aside className="lp-hero__aside lp-reveal" aria-label="Meaning stack preview">
              <p className="lp-hero__aside-label">Meaning stack</p>
              <ol className="lp-hero__aside-list">
                {LAYER_BLOCKS.map((layer) => (
                  <li key={layer.id}>
                    <span>{layer.n}</span>
                    <strong>{layer.title}</strong>
                  </li>
                ))}
              </ol>
            </aside>
          </div>
        </section>

        <section className="lp-section" id="spine">
          <div className="lp-wrap">
            <div className="lp-section__head lp-reveal">
              <p className="lp-eyebrow">How it works</p>
              <h2>Build. Certify. Publish. Consume.</h2>
              <p className="lp-lead">
                Governance for agent-ready meaning — not a BI suite, not a storage product.
              </p>
            </div>
            <ol className="lp-spine">
              {SPINE.map((step) => (
                <li key={step.n} className="lp-spine__item lp-reveal">
                  <span className="lp-spine__n">{step.n}</span>
                  <h3>{step.title}</h3>
                  <p>{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="lp-section lp-section--band" id="layers">
          <div className="lp-wrap">
            <div className="lp-section__head lp-reveal">
              <p className="lp-eyebrow">Meaning stack</p>
              <h2>Four layers. One certifiable asset.</h2>
              <p className="lp-lead">
                Each block arrives in order as you scroll — Ontology, Knowledge, Semantic, Context.
              </p>
            </div>
            <div className="lp-layer-stack">
              {LAYER_BLOCKS.map((layer) => (
                <article key={layer.id} className="lp-layer-block" id={`layer-${layer.id}`}>
                  <span className="lp-layer-block__bar" aria-hidden="true" />
                  <div className="lp-layer-block__inner">
                    <span className="lp-layer-block__n">{layer.n}</span>
                    <h3>{layer.title}</h3>
                    <p>{layer.body}</p>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section" id="trust">
          <div className="lp-wrap">
            <div className="lp-section__head lp-reveal">
              <p className="lp-eyebrow">Trust</p>
              <h2>AI proposes. People certify.</h2>
              <p className="lp-lead">
                Strata wraps build and govern. The client chooses where published artifacts live.
              </p>
            </div>
            <div className="lp-trust">
              {TRUST.map((item) => (
                <div key={item.title} className="lp-trust__row lp-reveal">
                  <h3>{item.title}</h3>
                  <p>{item.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section lp-section--band" id="serve">
          <div className="lp-wrap">
            <div className="lp-section__head lp-reveal">
              <p className="lp-eyebrow">Serve</p>
              <h2>Published meaning, ready for agents.</h2>
              <p className="lp-lead">
                MCP is the outgoing protocol — agents and apps load certified versions only.
              </p>
            </div>
            <div className="lp-flow lp-reveal">
              <span>Client store</span>
              <span className="lp-flow__sep" aria-hidden="true" />
              <span className="lp-flow__accent">Strata certify</span>
              <span className="lp-flow__sep" aria-hidden="true" />
              <span>MCP · id@vN</span>
            </div>
            <p className="lp-flow__note lp-reveal">
              Demo today: create → build → review → publish → MCP on one machine. Next: adapters,
              export, scale — same spine.
            </p>
          </div>
        </section>

        <section className="lp-cta" id="cta">
          <div className="lp-wrap lp-reveal">
            <p className="lp-eyebrow">EY · Strata</p>
            <h2>Govern meaning. Leave storage to the client.</h2>
            <p>
              Start with the ontology spine that already works end to end — then publish into the store
              your enterprise already trusts.
            </p>
            <button type="button" className="lp-btn lp-btn--primary lp-btn--lg" onClick={openAuth}>
              Get started <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-wrap">
          <div className="lp-footer__top">
            <div className="lp-footer__brand">
              <img src="/ey-com-logo.png" alt="EY" width={36} height={36} />
              <div>
                <strong>Strata</strong>
                <span>Certified context for every agent</span>
              </div>
            </div>
            <div className="lp-footer__cols">
              <div>
                <p>Product</p>
                <button type="button" onClick={() => scrollToId('spine')}>How it works</button>
                <button type="button" onClick={() => scrollToId('layers')}>Layers</button>
              </div>
              <div>
                <p>Trust</p>
                <button type="button" onClick={() => scrollToId('trust')}>Governance</button>
                <button type="button" onClick={() => scrollToId('serve')}>MCP serve</button>
              </div>
              <div>
                <p>Access</p>
                <button type="button" onClick={openAuth}>Sign in</button>
                <button type="button" onClick={openAuth}>Get started</button>
              </div>
            </div>
          </div>
          <div className="lp-footer__bottom">
            <span>© {year} EY. Strata.</span>
            <span className="lp-footer__legal">
              EY refers to the global organization, and may refer to one or more, of the member firms
              of Ernst &amp; Young Global Limited.
            </span>
          </div>
        </div>
      </footer>

      <AuthModal open={authOpen} onClose={closeAuth} next={next} />
    </div>
  )
}
