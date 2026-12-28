/** Isolated documentation fixture. It never connects to a backend or an AI service. */
import ReactDOM from "react-dom/client";
import App from "../App";
import { api } from "../lib/api";
import type { SessionMeta, TranscriptEntry } from "../lib/types";
import workflow from "./workflow.json";
import "@fontsource-variable/geist/wght.css";
import "../styles.css";
import "../lib/canvasImageFilter";

const project = "Demo workspace";
const scene = JSON.stringify(workflow);
const demoTime = Date.now();
const sessions: SessionMeta[] = [
  ["workflow", "Quotation workflow"],
  ["requirements", "Review requirements"],
  ["question", "Ask about Odoo"],
].map(([id, title], index) => ({
  id,
  title,
  provider: "codex",
  created_at: demoTime,
  updated_at: demoTime - index * 86400000,
  started: true,
  conversation_id: null,
  hosting: "sh",
  version: "20.0",
  database: "specs_demo",
  mode: "auto",
}));
const conversations: Record<string, TranscriptEntry[]> = {
  workflow: [
    { role: "user", text: "Draw a quotation review workflow for our team." },
    { role: "tool", name: "mcp__specs__diagram_add_box", is_error: false },
    {
      role: "assistant",
      text: "Here is a draft workflow for the team to review.\n\n**Prepare quotation → Review details → Confirm order → Send invoice**\n\nThe whiteboard is editable. You can move a step, add a note or ask me to revise it.\n\nIllustrative example with sample data.",
    },
  ],
  requirements: [
    { role: "user", text: "Help me review these requirements before the workshop." },
    {
      role: "assistant",
      text: "Here is a working assessment to discuss with the team.\n\n| Requirement | Working assessment | Next step |\n|---|---|---|\n| Customer price lists | Standard | Agree the pricing rules |\n| Sales order approval | Needs review | Confirm who approves and when |\n| Custom document layout | Development | Attach the desired layout |\n\n**Keep the open questions with the requirement.** Once the team confirms them, we can prepare the RFP and GAP sheet.\n\nIllustrative example. Assessments need review for each project.",
    },
  ],
  question: [
    { role: "user", text: "What should I prepare before a sales discovery workshop?" },
    {
      role: "assistant",
      text: "Bring the current sales process, a sample quotation and the team's main exceptions.\n\n1. **Map the people.** Who prepares, reviews and confirms a quotation?\n2. **Collect the rules.** Pricing, approvals, payment terms and required documents.\n3. **Keep an example.** Use a sample order without customer records.\n4. **List open questions.** Separate the business decision from the proposed Odoo setup.\n\nI can help turn the discussion into an assessment or an editable specification.\n\nIllustrative conversation.",
    },
  ],
};
const unlisten = async () => () => {};
const database = {
  name: "specs_demo",
  label: "Sales demo",
  version: "20.0",
  modules: ["sale_management"],
  demoData: true,
  enterprise: false,
  protected: false,
  auto: false,
  extraAddons: [],
  createdAt: 1791792000000,
  lastUsed: 1791792000000,
  sizeBytes: 79300000,
  running: true,
};
const demoApi: Partial<typeof api> = {
  listProjects: async () => [
    { name: project, pinned: true, sessions },
    { name: "Internal workshop", sessions: [] },
  ],
  loadSession: async ({ sessionId }) => ({
    meta: sessions.find((s) => s.id === sessionId)!,
    scene,
    transcript: conversations[sessionId],
  }),
  loadScene: async () => scene,
  saveScene: async () => {},
  runningSessions: async () => [],
  listDatabases: async () => [database],
  databaseProjects: async () => ({ specs_demo: project }),
  getSettings: async () => ({
    provider: "codex",
    defaultVersion: "20.0",
    demoData: true,
    autoUpdateCheck: true,
  }),
  listModels: async () => [
    {
      id: "gpt-6.2-sol",
      label: "GPT-6.2 Sol",
      provider: "Codex",
      locked: false,
      supportedEfforts: ["low", "medium", "high", "xhigh", "max"],
    },
    { id: "sonnet", label: "Sonnet", provider: "Claude", locked: false },
    {
      id: "gemini-4-hydrogen-low",
      label: "Gemini Hydrogen (Low)",
      provider: "Antigravity",
      effort: "low",
      locked: false,
    },
  ],
  providerStatus: async () =>
    ["Claude", "Antigravity", "Codex"].map((name) => ({
      provider: name.toLowerCase() as "claude" | "antigravity" | "codex",
      name,
      installed: true,
      loggedIn: true,
    })),
  aiUsage: async () =>
    ["claude", "antigravity", "codex"].map((provider) => ({
      provider: provider as "claude" | "antigravity" | "codex",
      plan: null,
      session: null,
      weekly: null,
      available: false,
      error: null,
      updatedAt: null,
    })),
  setupStatus: async () => ({
    system: { requirements: [], ready: true },
    versions: ["20.0"],
    sources: [],
    broken: [],
    found: [],
    aiReady: true,
    tasks: {},
  }),
  githubStatus: async () => ({ installed: true, connected: true, enterprise: false, unreachable: false }),
  appVersion: async () => "0.3.0",
  checkUpdate: async () => null,
  checkEnvironment: async () => ({ checks: [] }),
  odooVersions: async () => ({ downloaded: [], downloadsFolder: "/demo/versions" }),
  odooPublishedVersions: async () => ({ available: ["20.0", "19.0"], latestSaas: null }),
  odooProgress: async () => null,
  sessionWaitsForDatabase: async () => null,
  sessionResults: async (sessionId) => ({
    drawings:
      sessionId === "workflow"
        ? [
            {
              sessionId,
              title: "Quotation workflow",
              updatedAt: demoTime,
              elements: workflow.elements.length,
            },
          ]
        : [],
    files: [],
  }),
  projectOverview: async () => ({
    drawings: [
      {
        sessionId: "workflow",
        title: "Quotation workflow",
        updatedAt: demoTime,
        elements: workflow.elements.length,
      },
    ],
    files: [],
  }),
  projectContext: async () => ({
    description: "",
    instructions: "",
    memory: "",
    databases: [],
    moduleFolders: [],
    files: [],
    modules: [],
  }),
  listSkills: async () => [],
  onChatEvent: unlisten,
  onSetupProgress: unlisten,
  onDiagramDocked: unlisten,
};
Object.assign(api, demoApi);
localStorage.setItem("sidebar.openClients", JSON.stringify([project]));
localStorage.setItem("effort", "low");
localStorage.setItem("canvasTheme", "dark");
ReactDOM.createRoot(document.getElementById("root")!).render(<App />);
