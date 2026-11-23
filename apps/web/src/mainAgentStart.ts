import { streamAuthoringTurn, type TurnEvent } from "./authoringStream";
import { apiPost } from "./api";
import { postAuthoringSession } from "./authoring";

type StartProjectOptions = {
  apiBase: string;
  idea: string;
  language: "zh-CN" | "en-US";
  modelReady: boolean;
  effortRequest?: Record<string, unknown>;
  onEvent?: (event: TurnEvent) => void;
  onProjectCreated: (projectId: string) => Promise<void>;
};

export async function startMainAgentProject(options: StartProjectOptions) {
  const { apiBase, idea, language, modelReady, onProjectCreated } = options;
  const title = Array.from(idea).slice(0, 60).join("");
  const { project_id: projectId } = await apiPost<{ project_id: string }>(apiBase, "/projects", {
    title, genre: "", language, target_length: null, narrative_pov: "",
  });

  try {
    const session = await postAuthoringSession(apiBase, projectId, undefined, "", {
      title, idea, auto_title: modelReady, source_document_ids: [], outline_proposal_ids: [], draft_ids: [],
    });
    if (modelReady) {
      await streamAuthoringTurn(apiBase, projectId, session.id, {
        expected_version: session.version, message: idea, max_steps: 6,
        ...options.effortRequest,
      }, options.onEvent ?? (() => {}));
    }
  } finally {
    // Preserve the local project and its saved idea even if the model result is uncertain.
    await onProjectCreated(projectId);
  }
}
