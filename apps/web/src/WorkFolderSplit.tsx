import { useState, type CSSProperties, type ReactNode } from "react";
import { WorkbenchDivider } from "./WorkbenchDivider";
import { workFolderText } from "./workFolderText";

const defaultShare = 40;
const min = 22;
const max = 60;
const preferenceKey = "storygraph.ui.work-folder-share.v1";

function readShare() {
  try {
    const value = Number(window.localStorage.getItem(preferenceKey));
    return Number.isInteger(value) && value >= min && value <= max ? value : defaultShare;
  } catch { return defaultShare; }
}

export function WorkFolderSplit({ open, panel, locale, children }: {
  open: boolean; panel: ReactNode; locale: string; children: ReactNode;
}) {
  const [share, setShare] = useState(readShare);
  const t = workFolderText(locale);
  return <div className="work-folder-split" data-open={open} style={{
    "--folder-share": `${share}fr`, "--desk-share": `${100 - share}fr`,
  } as CSSProperties}>
    <div className="work-folder-slot" id="work-folder-review" hidden={!open}>{panel}</div>
    {open && <WorkbenchDivider className="work-folder-divider" label={t.resize} valueLabel={t.reviewPane}
      side="top" share={share} min={min} max={max} defaultShare={defaultShare}
      onChange={(value, commit) => {
        setShare(value);
        if (commit) {
          try { window.localStorage.setItem(preferenceKey, String(value)); } catch { /* Optional preference. */ }
        }
      }} />}
    <div className="work-folder-desk">{children}</div>
  </div>;
}
