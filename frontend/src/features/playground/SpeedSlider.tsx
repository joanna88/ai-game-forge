import { Field } from "../../components/ui";

interface Props {
  value: number;
  onChange: (delay: number) => void;
}

/** Pause after every move of a watched game. */
export function SpeedSlider({ value, onChange }: Props) {
  return (
    <Field label={`Pause after a move: ${(value / 1000).toFixed(1)} s`}>
      {(id) => (
        <input
          id={id}
          type="range"
          className="w-full accent-accent"
          min={0}
          max={2000}
          step={100}
          value={value}
          onChange={(event) => onChange(event.target.valueAsNumber)}
        />
      )}
    </Field>
  );
}

/** How long a move may be animated, so that it ends before the next one. */
export const animationTime = (delay: number) => Math.min(0.25, delay / 1500);
