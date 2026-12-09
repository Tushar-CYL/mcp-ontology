import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppErrorBoundary } from './components/AppErrorBoundary'
import { SourceProvider } from './context/SourceProvider'
import { ToastProvider } from './context/ToastProvider'
import { AppShell } from './layout/AppShell'
import { LandingPage } from './pages/landing/LandingPage'
import { NotFound } from './pages/NotFound'
import { SimpleOntology } from './pages/ontology/SimpleOntology'
import { TermsPage } from './pages/ontology/TermsPage'
import { DataPage } from './pages/ontology/DataPage'
import { KnowledgeGraphTool } from './pages/graph/KnowledgeGraphTool'
import { ContextTool } from './pages/context/ContextTool'
import { SemanticTool } from './pages/semantic/SemanticTool'
import { GlobalChat } from './pages/chat/GlobalChat'
import { Repository } from './pages/repository/Repository'

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <SourceProvider>
          <AppErrorBoundary>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="login" element={<Navigate to="/?signin=1" replace />} />
              <Route element={<AppShell />}>
                <Route path="home" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="terms" element={<TermsPage />} />
                <Route path="data" element={<DataPage />} />
                <Route path="tools/ontology" element={<SimpleOntology />} />
                <Route path="tools/ontology/:oid" element={<SimpleOntology />} />
                <Route path="tools/graph" element={<KnowledgeGraphTool />} />
                <Route path="tools/graph/:oid" element={<KnowledgeGraphTool />} />
                <Route path="tools/semantic" element={<SemanticTool />} />
                <Route path="tools/semantic/:oid" element={<SemanticTool />} />
                <Route path="tools/context" element={<ContextTool />} />
                <Route path="tools/context/:oid" element={<ContextTool />} />
                <Route path="tools/ontology-advanced" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="tools/ontology-advanced/:oid" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="repository" element={<Repository />} />
                <Route path="chat" element={<GlobalChat />} />
                <Route path="chat/:oid" element={<GlobalChat />} />
                <Route path="onboarding" element={<Navigate to="/tools/ontology/new" replace />} />
                <Route path="layers" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="layers/ontology" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="layers/graph" element={<Navigate to="/tools/graph" replace />} />
                <Route path="layers/semantic" element={<Navigate to="/tools/semantic" replace />} />
                <Route path="layers/context" element={<Navigate to="/tools/context" replace />} />
                <Route path="agents" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="agents/older" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="agents/:oid" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="use" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="connections" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="factory" element={<Navigate to="/tools/context" replace />} />
                <Route path="glossary" element={<Navigate to="/tools/semantic" replace />} />
                <Route path="certification" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="studio" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="agent/*" element={<Navigate to="/tools/ontology" replace />} />
                <Route path="*" element={<NotFound />} />
              </Route>
            </Routes>
          </AppErrorBoundary>
        </SourceProvider>
      </ToastProvider>
    </BrowserRouter>
  )
}
