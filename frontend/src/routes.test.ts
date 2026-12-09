import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

/**
 * The old "Four accelerators" overview page was removed on request: the app
 * opens on the Ontology tool, and /home only redirects there. These checks
 * keep it from quietly coming back.
 */
const src = resolve(__dirname)
const app = readFileSync(resolve(src, 'App.tsx'), 'utf-8')
const shell = readFileSync(resolve(src, 'layout/AppShell.tsx'), 'utf-8')

describe('app routes', () => {
  it('opens on the landing page, and the tools live under /tools', () => {
    expect(app).toMatch(/<Route path="\/" element=\{<LandingPage \/>\} \/>/)
    expect(app).toMatch(/path="tools\/ontology" element=\{<SimpleOntology \/>\}/)
    expect(app).toMatch(/path="repository" element=\{<Repository \/>\}/)
  })

  it('keeps /home only as a redirect to the Ontology tool', () => {
    expect(app).toMatch(/path="home" element=\{<Navigate to="\/tools\/ontology" replace \/>\}/)
    expect(app).not.toMatch(/pages\/Home/)
    expect(existsSync(resolve(src, 'pages/Home.tsx'))).toBe(false)
  })

  it('has no sidebar link to the removed page', () => {
    expect(shell).not.toMatch(/to: '\/home'/)
    expect(shell).not.toMatch(/Four tools/)
  })

  it('shows the product journey without Connect or Decision apps', () => {
    expect(shell).toMatch(/label: 'Ontology'/)
    expect(shell).toMatch(/label: 'Data'/)
    expect(shell).toMatch(/label: 'Knowledge graph'/)
    expect(shell).toMatch(/label: 'Chat with data'/)
    expect(shell).not.toMatch(/label: 'Connect'/)
    expect(shell).not.toMatch(/label: 'Decision apps'/)
  })

  it('redirects old Connect / agents / accelerate routes away', () => {
    expect(app).toMatch(/path="onboarding" element=\{<Navigate to="\/tools\/ontology\/new"/)
    expect(app).toMatch(/path="agents" element=\{<Navigate to="\/tools\/ontology"/)
    expect(app).toMatch(/path="tools\/ontology-advanced" element=\{<Navigate to="\/tools\/ontology"/)
  })
})

describe('ontology layers UI', () => {
  const simple = readFileSync(resolve(src, 'pages/ontology/SimpleOntology.tsx'), 'utf-8')
  const foundation = readFileSync(resolve(src, 'pages/ontology/FoundationLayers.tsx'), 'utf-8')

  it('has Data as its own page and Domain/Process panels, no Accelerate', () => {
    expect(app).toMatch(/path="data" element=\{<DataPage \/>\}/)
    expect(simple).not.toMatch(/accelerate/)
    expect(foundation).toMatch(/export function DomainPanel/)
    expect(foundation).toMatch(/export function ProcessPanel/)
    expect(foundation).not.toMatch(/AcceleratePanel/)
  })
})
