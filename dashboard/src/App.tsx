import { BrowserRouter, Route, Routes } from "react-router";
import { ClaimPage } from "./ClaimPage";
import { ConfigurationPage } from "./ConfigurationPage";
import { EvaluationPage } from "./EvaluationPage";
import { ImprovementPage } from "./ImprovementPage";
import { Layout } from "./Layout";
import { NotFoundPage } from "./NotFoundPage";
import { QueuePage } from "./QueuePage";
import { RecipePage } from "./RecipePage";
import { ScoreboardPage } from "./ScoreboardPage";
import { Session } from "./Session";
import { SettingsPage } from "./SettingsPage";
import { VersionPage } from "./VersionPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<QueuePage />} />
        <Route path="claims/:claimId" element={<ClaimPage />} />
        <Route path="scoreboard" element={<ScoreboardPage />} />
        <Route path="scoreboard/:runId" element={<EvaluationPage />} />
        <Route path="configuration" element={<ConfigurationPage />} />
        <Route path="configuration/:version" element={<VersionPage />} />
        <Route path="improvement" element={<ImprovementPage />} />
        <Route path="improvement/recipes/:version" element={<RecipePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <Session>
        <AppRoutes />
      </Session>
    </BrowserRouter>
  );
}
