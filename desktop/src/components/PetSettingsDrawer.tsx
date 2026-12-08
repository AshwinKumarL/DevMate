import { useState } from "react";

/**
 * Local typed pet profile placeholder for M02 UI.
 * Persistence and cloud backup/restore will wire to BAL's M07/M08 APIs once finalized.
 */
export interface LocalPetProfile {
  name: string;
  personality: string;
  tone: "concise" | "friendly" | "technical";
}

export const DEFAULT_PET_PROFILE: LocalPetProfile = {
  name: "DevMate",
  personality: "Helpful, focused Windows developer companion",
  tone: "concise",
};

interface PetSettingsDrawerProps {
  profile: LocalPetProfile;
  open: boolean;
  onClose: () => void;
  onSave: (updated: LocalPetProfile) => void;
}

export function PetSettingsDrawer({
  profile,
  open,
  onClose,
  onSave,
}: PetSettingsDrawerProps) {
  const [name, setName] = useState(profile.name);
  const [personality, setPersonality] = useState(profile.personality);
  const [tone, setTone] = useState<LocalPetProfile["tone"]>(profile.tone);

  if (!open) return null;

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    onSave({
      name: name.trim() || DEFAULT_PET_PROFILE.name,
      personality: personality.trim() || DEFAULT_PET_PROFILE.personality,
      tone,
    });
    onClose();
  }

  return (
    <div
      role="dialog"
      aria-label="Pet Identity Settings"
      className="mb-4 rounded-lg border border-slate-700 bg-slate-900 p-4"
    >
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-slate-100">Pet Presentation &amp; Settings</h2>
        <button
          type="button"
          onClick={onClose}
          className="text-xs text-slate-400 hover:text-slate-200"
        >
          Close
        </button>
      </div>

      <p className="text-xs text-slate-400 mb-3">
        Local preview settings only. Persistence and portable sync will connect to BAL&apos;s M07 profile API.
      </p>

      <form onSubmit={handleSubmit} className="space-y-3">
        <div>
          <label htmlFor="pet-name" className="block text-xs text-slate-300 mb-1">
            Pet Name
          </label>
          <input
            id="pet-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
          />
        </div>

        <div>
          <label htmlFor="pet-personality" className="block text-xs text-slate-300 mb-1">
            Personality
          </label>
          <input
            id="pet-personality"
            value={personality}
            onChange={(e) => setPersonality(e.target.value)}
            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
          />
        </div>

        <div>
          <label htmlFor="pet-tone" className="block text-xs text-slate-300 mb-1">
            Response Tone
          </label>
          <select
            id="pet-tone"
            value={tone}
            onChange={(e) => setTone(e.target.value as LocalPetProfile["tone"])}
            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="concise">Concise</option>
            <option value="friendly">Friendly</option>
            <option value="technical">Technical</option>
          </select>
        </div>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs"
          >
            Cancel
          </button>
          <button
            type="submit"
            className="px-3 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-xs font-medium"
          >
            Save Preview
          </button>
        </div>
      </form>
    </div>
  );
}
