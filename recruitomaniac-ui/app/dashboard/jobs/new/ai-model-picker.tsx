import { FormMessage, fieldClass } from "../../../_components/ui";
import type { AiModel } from "../../../_lib/use-ai-models";

/**
 * A dropdown to pick which AI model writes the job description: a free one on
 * this computer (Ollama), or Google Gemini (paid).
 */
export function AiModelPicker({
  models,
  selectedId,
  onSelect,
  error,
}: {
  models: AiModel[] | null; // null while loading
  selectedId: string;
  onSelect: (id: string) => void;
  error: string;
}) {
  if (error) {
    return <FormMessage type="error">{error}</FormMessage>;
  }

  if (models === null) {
    return <p className="text-sm text-(--subtle)">Loading AI models...</p>;
  }

  if (models.length === 0) {
    return (
      <FormMessage type="error">
        No AI model is available. Start Ollama on the computer that runs the
        API, or add GEMINI_API_KEY to the API&apos;s .env. Then reload this page.
      </FormMessage>
    );
  }

  const localModels = models.filter((model) => model.local);
  const geminiModels = models.filter((model) => !model.local);
  const selected = models.find((model) => model.id === selectedId);

  return (
    <label className="block text-sm font-medium text-(--ink)">
      AI model
      <select
        value={selectedId}
        onChange={(event) => onSelect(event.target.value)}
        // block: on its own line, under "AI model", like the other fields.
        className={`${fieldClass} block sm:max-w-sm`}
      >
        {/* optgroup shows a heading above a group of options. */}
        {localModels.length > 0 && (
          <optgroup label="On this computer (free)">
            {localModels.map((model) => (
              <option key={model.id} value={model.id}>
                {model.name}
              </option>
            ))}
          </optgroup>
        )}
        {geminiModels.length > 0 && (
          <optgroup label="Google Gemini (paid)">
            {geminiModels.map((model) => (
              <option key={model.id} value={model.id}>
                {model.name}
              </option>
            ))}
          </optgroup>
        )}
      </select>
      <span className="mt-2 block font-normal text-(--subtle)">
        {selected?.local
          ? "Runs with Ollama on the computer that runs the API. It can take a few seconds longer, especially the first time."
          : "Runs on Google's servers. Each job description costs a fraction of a cent."}
      </span>
    </label>
  );
}
