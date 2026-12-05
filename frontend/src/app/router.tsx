import { Navigate, Route, Routes } from 'react-router-dom'
import { ConsoleLayout } from '../layouts/ConsoleLayout'
import { AgentsPage } from '../pages/Agents'
import { AuditPage } from '../pages/Audit'
import { ContextPage } from '../pages/Context'
import { CostsPage } from '../pages/Costs'
import { DashboardPage } from '../pages/Dashboard'
import { DecisionsPage } from '../pages/Decisions'
import { FleetPage } from '../pages/Fleet'
import { IntegrationsPage } from '../pages/Integrations'
import { LoginPage } from '../pages/Login'
import { MonitoringPage } from '../pages/Monitoring'
import { OnboardingPage } from '../pages/Onboarding'
import { OrchestrationsPage } from '../pages/Orchestrations'
import { PlansPage } from '../pages/Plans'
import { SkillsPage } from '../pages/Skills'
import { WorkflowsPage } from '../pages/Workflows'
import { ProjectsPage } from '../pages/Projects'
import { QueuePage } from '../pages/Queue'
import { RepositoriesPage } from '../pages/Repositories'
import { RequirementsPage } from '../pages/Requirements'
import { SettingsPage } from '../pages/Settings'
import { TasksPage } from '../pages/Tasks'

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/onboarding" element={<OnboardingPage />} />
      <Route element={<ConsoleLayout />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/requirements" element={<RequirementsPage />} />
        <Route path="/context" element={<ContextPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/decisions" element={<DecisionsPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/skills" element={<SkillsPage />} />
        <Route path="/orchestrations" element={<OrchestrationsPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/repositories" element={<RepositoriesPage />} />
        <Route path="/fleet" element={<FleetPage />} />
        <Route path="/queue" element={<QueuePage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/costs" element={<CostsPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  )
}
