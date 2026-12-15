import { useEffect, useState } from "react";
import { apiFetch } from "./api";

// A model the AI features can use, as returned by our API's GET /ai/models.
export type AiModel = {
  id: string; // what we send to pick it, e.g. "ollama/qwen3.5:latest"
  provider: "ollama" | "gemini";
  name: string; // e.g. "qwen3.5:latest"
  local: boolean; // true when it runs on the API's computer, for free
};

// The browser remembers the last model the recruiter picked under this name.
const STORAGE_KEY = "recruitomaniac.ai-model";

/**
 * Loads the AI models the API can use: the ones installed in Ollama on the
 * API's computer, and Gemini if the API has a key for it.
 *
 * `selectedId` starts as the model picked last time (if it's still there), or
 * else the API's default. `models` is null while it's still loading.
 */
export function useAiModels() {
  const [models, setModels] = useState<AiModel[] | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadModels() {
      try {
        const response = await apiFetch("/ai/models");
        if (!response.ok) {
          setError(`Couldn't load the AI models (error ${response.status}).`);
          return;
        }
        const body: { models: AiModel[]; default: string | null } =
          await response.json();

        const remembered = readRememberedModel();
        const isAvailable = body.models.some((model) => model.id === remembered);
        setModels(body.models);
        setSelectedId(isAvailable ? remembered! : (body.default ?? ""));
      } catch {
        setError("Could not reach the API. Is it running?");
      }
    }

    loadModels();
  }, []); // [] means: run once, when the form first appears

  function selectModel(id: string) {
    setSelectedId(id);
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // Some browsers block storage (e.g. private windows). Then it's not remembered.
    }
  }

  return { models, selectedId, selectModel, error };
}

function readRememberedModel(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}
