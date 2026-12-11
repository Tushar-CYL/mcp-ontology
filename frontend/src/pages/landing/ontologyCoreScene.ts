import * as THREE from 'three'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

gsap.registerPlugin(ScrollTrigger)

const YELLOW = 0xffe600
const EMERALD = 0x0d9488
const CYAN = 0x22d3ee
const ZINC = 0xa1a1aa
const BG = 0x0a0a0a

const NODE_LABELS = ['Ontology', 'Graph', 'Semantic', 'Context', 'MCP'] as const

export type OntologyCoreHandle = {
  dispose: () => void
  setVisible: (visible: boolean) => void
  resize: () => void
}

export type OntologyCoreOptions = {
  canvas: HTMLCanvasElement
  heroEl: HTMLElement
  reducedMotion: boolean
}

/** Procedural Ontology Core — glass disk stack, orbit nodes, scroll camera push-in. */
export function createOntologyCoreScene(opts: OntologyCoreOptions): OntologyCoreHandle {
  const { canvas, heroEl, reducedMotion } = opts

  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: 'high-performance',
  })
  renderer.setClearColor(BG, 0)
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75))
  renderer.outputColorSpace = THREE.SRGBColorSpace

  const scene = new THREE.Scene()
  scene.fog = new THREE.FogExp2(BG, 0.045)

  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100)
  const camStartZ = 7.2
  const camEndZ = 5.1
  camera.position.set(1.15, 0.55, camStartZ)
  camera.lookAt(0, 0.15, 0)

  const ambient = new THREE.AmbientLight(0xffffff, 0.35)
  const key = new THREE.DirectionalLight(0xffffff, 0.85)
  key.position.set(4, 6, 5)
  const rim = new THREE.PointLight(EMERALD, 1.1, 18)
  rim.position.set(-2.5, 1.2, 2)
  const accent = new THREE.PointLight(YELLOW, 0.55, 12)
  accent.position.set(2.2, -0.4, 3)
  scene.add(ambient, key, rim, accent)

  const root = new THREE.Group()
  scene.add(root)

  // --- Core: 4 optical-glass disks ---
  const core = new THREE.Group()
  const diskMat = new THREE.MeshStandardMaterial({
    color: 0x1a1a1e,
    metalness: 0.85,
    roughness: 0.18,
    transparent: true,
    opacity: 0.42,
    side: THREE.DoubleSide,
  })
  const rimMat = new THREE.MeshStandardMaterial({
    color: EMERALD,
    emissive: EMERALD,
    emissiveIntensity: 0.55,
    metalness: 0.4,
    roughness: 0.35,
    transparent: true,
    opacity: 0.9,
  })

  for (let i = 0; i < 4; i++) {
    const disk = new THREE.Mesh(new THREE.CylinderGeometry(1.15 - i * 0.04, 1.15 - i * 0.04, 0.06, 64), diskMat.clone())
    disk.position.y = (i - 1.5) * 0.28
    const ring = new THREE.Mesh(new THREE.TorusGeometry(1.15 - i * 0.04, 0.012, 8, 96), rimMat.clone())
    ring.rotation.x = Math.PI / 2
    ring.position.y = disk.position.y
    core.add(disk, ring)
  }
  root.add(core)

  // --- Nucleus ---
  const nucleus = new THREE.Mesh(
    new THREE.IcosahedronGeometry(0.28, 1),
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      emissive: YELLOW,
      emissiveIntensity: 0.35,
      metalness: 0.6,
      roughness: 0.25,
    }),
  )
  root.add(nucleus)

  const glow = new THREE.Points(
    (() => {
      const g = new THREE.BufferGeometry()
      const n = 48
      const pos = new Float32Array(n * 3)
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2
        pos[i * 3] = Math.cos(a) * 0.45
        pos[i * 3 + 1] = (Math.random() - 0.5) * 0.2
        pos[i * 3 + 2] = Math.sin(a) * 0.45
      }
      g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
      return g
    })(),
    new THREE.PointsMaterial({
      color: YELLOW,
      size: 0.04,
      transparent: true,
      opacity: 0.55,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  )
  root.add(glow)

  // --- Orbit ring + nodes ---
  const orbitRadius = 2.55
  const orbit = new THREE.Group()
  const orbitCurve = new THREE.EllipseCurve(0, 0, orbitRadius, orbitRadius, 0, Math.PI * 2, false, 0)
  const orbitPts = orbitCurve.getPoints(128).map((p) => new THREE.Vector3(p.x, 0, p.y))
  const orbitLine = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(orbitPts),
    new THREE.LineBasicMaterial({ color: 0x3f3f46, transparent: true, opacity: 0.55 }),
  )
  orbitLine.rotation.x = Math.PI * 0.12
  orbit.add(orbitLine)

  type NodeObj = {
    mesh: THREE.Mesh
    label: string
    accent: boolean
    angle: number
    pulse: THREE.Mesh
  }
  const nodes: NodeObj[] = []
  const edgeLines: THREE.Line[] = []
  const pulseDots: THREE.Mesh[] = []

  NODE_LABELS.forEach((label, i) => {
    const accent = label === 'MCP'
    const angle = (i / NODE_LABELS.length) * Math.PI * 2 - Math.PI / 2
    const mesh = new THREE.Mesh(
      new THREE.OctahedronGeometry(accent ? 0.14 : 0.11, 0),
      new THREE.MeshStandardMaterial({
        color: accent ? YELLOW : ZINC,
        emissive: accent ? YELLOW : ZINC,
        emissiveIntensity: accent ? 0.65 : 0.15,
        metalness: 0.5,
        roughness: 0.3,
      }),
    )
    const pulse = new THREE.Mesh(
      new THREE.SphereGeometry(0.05, 8, 8),
      new THREE.MeshBasicMaterial({
        color: CYAN,
        transparent: true,
        opacity: 0,
        depthWrite: false,
      }),
    )
    const x = Math.cos(angle) * orbitRadius
    const z = Math.sin(angle) * orbitRadius
    mesh.position.set(x, Math.sin(angle * 2) * 0.15, z)
    orbit.add(mesh)

    const edgeGeom = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(0, 0, 0),
      mesh.position.clone(),
    ])
    const edge = new THREE.Line(
      edgeGeom,
      new THREE.LineBasicMaterial({
        color: accent ? YELLOW : EMERALD,
        transparent: true,
        opacity: accent ? 0.45 : 0.28,
      }),
    )
    orbit.add(edge)
    edgeLines.push(edge)
    pulseDots.push(pulse)
    orbit.add(pulse)

    nodes.push({ mesh, label, accent, angle, pulse })
  })
  root.add(orbit)

  // --- Sparse field points ---
  const fieldCount = 1000
  const fieldPos = new Float32Array(fieldCount * 3)
  for (let i = 0; i < fieldCount; i++) {
    const r = 3.2 + Math.random() * 4.5
    const theta = Math.random() * Math.PI * 2
    const phi = Math.acos(2 * Math.random() - 1)
    fieldPos[i * 3] = r * Math.sin(phi) * Math.cos(theta)
    fieldPos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta) * 0.55
    fieldPos[i * 3 + 2] = r * Math.cos(phi)
  }
  const field = new THREE.Points(
    (() => {
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.BufferAttribute(fieldPos, 3))
      return g
    })(),
    new THREE.PointsMaterial({
      color: 0x52525b,
      size: 0.025,
      transparent: true,
      opacity: 0.45,
      depthWrite: false,
    }),
  )
  scene.add(field)

  // --- CSS2D-like labels via DOM overlay handled outside; store positions for optional use ---
  // Labels are rendered as HTML siblings in HeroCanvas for crisp type (JetBrains Mono).

  const camState = { z: camStartZ, fov: 42 }
  let scrollTrigger: ScrollTrigger | null = null

  if (!reducedMotion) {
    scrollTrigger = ScrollTrigger.create({
      trigger: heroEl,
      start: 'top top',
      end: 'bottom top',
      scrub: 0.65,
      onUpdate: (self) => {
        camState.z = camStartZ + (camEndZ - camStartZ) * self.progress
        camState.fov = 42 - 4 * self.progress
      },
    })
  }

  let visible = true
  let raf = 0
  let disposed = false
  const clock = new THREE.Clock()
  let pulseT = 0

  const resize = () => {
    const parent = canvas.parentElement
    if (!parent) return
    const w = parent.clientWidth
    const h = parent.clientHeight
    if (w < 2 || h < 2) return
    renderer.setSize(w, h, false)
    camera.aspect = w / h
    camera.updateProjectionMatrix()
  }
  resize()

  const updateNodePositions = (t: number) => {
    const spin = reducedMotion ? 0 : t * 0.08
    orbit.rotation.y = spin
    core.rotation.y = spin * 0.6
    nucleus.rotation.y = -spin * 1.2
    nucleus.rotation.x = t * 0.15

    nodes.forEach((node, i) => {
      const angle = node.angle
      const x = Math.cos(angle) * orbitRadius
      const z = Math.sin(angle) * orbitRadius
      const y = Math.sin(angle * 2 + t * 0.4) * 0.12
      // positions in orbit local space (orbit rotates as group)
      node.mesh.position.set(x, y, z)

      const edge = edgeLines[i]
      const pos = edge.geometry.attributes.position as THREE.BufferAttribute
      pos.setXYZ(0, 0, 0, 0)
      pos.setXYZ(1, x, y, z)
      pos.needsUpdate = true

      // query pulse along edge
      if (!reducedMotion) {
        const phase = (pulseT + i * 0.55) % 3.2
        const u = phase < 1.6 ? phase / 1.6 : -1
        const mat = node.pulse.material as THREE.MeshBasicMaterial
        if (u >= 0) {
          node.pulse.position.set(x * u, y * u, z * u)
          mat.opacity = 0.85 * (1 - Math.abs(u - 0.5) * 2)
        } else {
          mat.opacity = 0
        }
      }
    })
  }

  const getLabelAnchors = () =>
    nodes.map((n) => {
      const world = new THREE.Vector3()
      n.mesh.getWorldPosition(world)
      world.project(camera)
      return {
        label: n.label,
        accent: n.accent,
        x: (world.x * 0.5 + 0.5) * canvas.clientWidth,
        y: (-world.y * 0.5 + 0.5) * canvas.clientHeight,
        visible: world.z < 1,
      }
    })

  // expose anchors via canvas dataset callback
  ;(canvas as HTMLCanvasElement & { __labelAnchors?: () => ReturnType<typeof getLabelAnchors> }).__labelAnchors =
    getLabelAnchors

  const renderFrame = () => {
    if (disposed) return
    const t = clock.getElapsedTime()
    pulseT = t
    camera.position.z = camState.z
    camera.fov = camState.fov
    camera.updateProjectionMatrix()
    if (!reducedMotion) updateNodePositions(t)
    else updateNodePositions(0)
    renderer.render(scene, camera)
  }

  const loop = () => {
    if (disposed) return
    raf = requestAnimationFrame(loop)
    if (!visible) return
    renderFrame()
  }

  if (!reducedMotion) loop()
  else {
    updateNodePositions(0)
    renderFrame()
  }

  const setVisible = (v: boolean) => {
    visible = v
    if (v && !reducedMotion && !raf && !disposed) loop()
  }

  const dispose = () => {
    disposed = true
    cancelAnimationFrame(raf)
    raf = 0
    scrollTrigger?.kill()
    scrollTrigger = null
    renderer.dispose()
    scene.traverse((obj) => {
      const mesh = obj as THREE.Mesh
      if (mesh.geometry) mesh.geometry.dispose()
      const mat = mesh.material
      if (Array.isArray(mat)) mat.forEach((m) => m.dispose())
      else if (mat) (mat as THREE.Material).dispose()
    })
  }

  return { dispose, setVisible, resize }
}

export type LabelAnchor = {
  label: string
  accent: boolean
  x: number
  y: number
  visible: boolean
}
