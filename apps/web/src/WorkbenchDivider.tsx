import { useRef, type PointerEvent } from "react";
import { uiText } from "./localization";
import { splitKeyboardShare } from "./mainAgentLayout";

type Props = {
  className: string;
  label: string;
  valueLabel: string;
  share: number;
  min: number;
  max: number;
  defaultShare: number;
  side: "top" | "bottom";
  onChange: (value: number, commit: boolean) => void;
};

export function WorkbenchDivider({ className, label, valueLabel, share, min, max, defaultShare, side, onChange }: Props) {
  const drag = useRef<{ id: number; y: number; height: number; start: number; last: number } | null>(null);
  const direction = side === "top" ? 1 : -1;
  const clamp = (value: number) => Math.max(min, Math.min(max, Math.round(value)));

  function move(event: PointerEvent<HTMLDivElement>) {
    const active = drag.current;
    if (!active || active.id !== event.pointerId) return;
    const next = clamp(active.start + direction * 100 * (event.clientY - active.y) / active.height);
    if (next === active.last) return;
    active.last = next;
    onChange(next, false);
  }

  function finish(event: PointerEvent<HTMLDivElement>) {
    const active = drag.current;
    if (!active || active.id !== event.pointerId) return;
    drag.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    onChange(active.last, true);
  }

  return <div className={className} role="separator" aria-label={label} aria-orientation="horizontal"
    aria-valuemin={min} aria-valuemax={max} aria-valuenow={share} aria-valuetext={`${valueLabel} ${share}%`}
    tabIndex={0} title={uiText.mainAgentDock.resizeHelp}
    onKeyDown={event => {
      const next = splitKeyboardShare(event.key, share, event.shiftKey, side, min, max);
      if (next === null) return;
      event.preventDefault();
      onChange(next, true);
    }}
    onDoubleClick={() => onChange(defaultShare, true)}
    onPointerDown={event => {
      const handle = event.currentTarget;
      const height = (handle.parentElement?.clientHeight ?? 0) - handle.offsetHeight;
      if (event.button !== 0 || !event.isPrimary || height <= 0) return;
      event.preventDefault();
      handle.focus({ preventScroll: true });
      handle.setPointerCapture(event.pointerId);
      drag.current = { id: event.pointerId, y: event.clientY, height, start: share, last: share };
    }}
    onPointerMove={move} onPointerUp={event => { move(event); finish(event); }}
    onPointerCancel={finish} onLostPointerCapture={finish}
  ><span aria-hidden="true" /></div>;
}
