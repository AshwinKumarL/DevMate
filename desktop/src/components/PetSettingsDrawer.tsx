import { useState } from "react";
import { TerminalButton, TerminalPanel } from "./terminal/TerminalPrimitives";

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
    <TerminalPanel className="pet-settings" title="Pet identity / local preview">
      <div role="dialog" aria-label="Pet Identity Settings">
      <p className="pet-detail">
        Local preview settings only. Persistence and portable sync will connect to BAL&apos;s M07 profile API.
      </p>

      <form onSubmit={handleSubmit} className="pet-settings">
        <label htmlFor="pet-name" className="terminal-field">
            Pet Name
          <input
            id="pet-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />

        </label>
        <label htmlFor="pet-personality" className="terminal-field">
            Personality
          <input
            id="pet-personality"
            value={personality}
            onChange={(e) => setPersonality(e.target.value)}
          />

        </label>
        <label htmlFor="pet-tone" className="terminal-field">
            Response Tone
          <select
            id="pet-tone"
            value={tone}
            onChange={(e) => setTone(e.target.value as LocalPetProfile["tone"])}
          >
            <option value="concise">Concise</option>
            <option value="friendly">Friendly</option>
            <option value="technical">Technical</option>
          </select>
        </label>

        <div className="pet-settings-actions">
          <TerminalButton type="button" variant="secondary" onClick={onClose}>
            Cancel
          </TerminalButton>
          <TerminalButton type="submit">
            Save Preview
          </TerminalButton>
        </div>
      </form>
      </div>
    </TerminalPanel>
  );
}
