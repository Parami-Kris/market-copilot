import { MicIcon, StopIcon } from "./Icons";

export type OrbState = "idle" | "listening" | "transcribing" | "thinking" | "answering" | "speaking";

interface Props {
  state: OrbState;
  level: number; // 0..1 mic input level while listening
  size?: "lg" | "sm";
  disabled?: boolean;
  onClick: () => void;
  label: string;
}

/**
 * The app's voice control and its status light in one: breathes at rest,
 * swells with your voice while listening, swirls while thinking and ripples
 * while it speaks. Tapping it while it speaks interrupts (barge-in).
 */
export default function VoiceOrb({ state, level, size = "sm", disabled, onClick, label }: Props) {
  const showStop = state === "listening" || state === "speaking";
  return (
    <button
      type="button"
      className={`orb orb--${size} orb--${state}`}
      style={{ ["--level" as string]: level.toFixed(3) }}
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
    >
      <span className="orb__halo" aria-hidden="true" />
      <span className="orb__ring orb__ring--1" aria-hidden="true" />
      <span className="orb__ring orb__ring--2" aria-hidden="true" />
      <span className="orb__core" aria-hidden="true" />
      <span className="orb__icon">{showStop ? <StopIcon size={size === "lg" ? 22 : 16} /> : <MicIcon size={size === "lg" ? 30 : 20} />}</span>
    </button>
  );
}
