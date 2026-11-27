import { useState } from "react";
import { api, type StyleSource, type StyleSourceVersion } from "../api";
import { usePolledResource } from "../hooks";
import { CompareView } from "./CompareView";
import { useToast } from "./feedback";
import { RegionalEditDialog } from "./RegionalEditDialog";

const STATUS_LABEL = { waiting: "排队中", running: "编辑中", failed: "编辑失败", interrupted: "编辑中断", ready: "可用" };
const pending = (version: StyleSourceVersion) => version.status === "waiting" || version.status === "running";
const label = (version: StyleSourceVersion) => version.id === "original" ? "V1 · 原图" : `V${version.version_number}`;

export function StyleSourceActions({ source, title, onChanged }: {
  source: StyleSource;
  title: string;
  onChanged: () => Promise<unknown> | void;
}) {
  const [editing, setEditing] = useState<StyleSource | null>(null);
  const [showVersions, setShowVersions] = useState(false);
  const [revision, setRevision] = useState(0);

  return <>
    <div className="style-source-actions">
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(source)} aria-label={`局部编辑 · ${title}`}>局部编辑</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowVersions(true)} aria-label={`版本 · ${title}`}>版本</button>
    </div>
    {showVersions && <StyleSourceVersions source={source} title={title} revision={revision}
      onEdit={setEditing} onChanged={onChanged} onClose={() => setShowVersions(false)} />}
    {editing && <RegionalEditDialog material={{ source: editing, title }} onClose={() => setEditing(null)} onChanged={() => {
      setShowVersions(true);
      setRevision((value) => value + 1);
    }} />}
  </>;
}

function StyleSourceVersions({ source, title, revision, onEdit, onChanged, onClose }: {
  source: StyleSource;
  title: string;
  revision: number;
  onEdit: (source: StyleSource) => void;
  onChanged: () => Promise<unknown> | void;
  onClose: () => void;
}) {
  const toast = useToast();
  const versions = usePolledResource(() => api.styleSourceVersions(source), [source.versions_url, revision], (rows) => rows.some(pending));
  const [picked, setPicked] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const rows = versions.data ?? [];
  const byId = new Map(rows.map((row) => [row.id, row]));
  const pair = rows.filter((row) => row.image_url && picked.includes(row.id));
  const busy = rows.some(pending);
  const select = async (version: StyleSourceVersion) => {
    setSelecting(true);
    try {
      const current = await api.selectStyleSource(source, version.id);
      versions.setData((previous) => previous?.map((row) => ({ ...row, is_current: row.id === current.current_version_id })) ?? null);
      await onChanged();
      toast.info(`已设为当前：${label(version)}`);
    } catch (err) {
      toast.error(err);
    } finally {
      setSelecting(false);
    }
  };

  if (comparing && pair.length === 2) {
    return <CompareView title={`版本对比 · ${title}`} aligned withReferences={false} onClose={() => setComparing(false)}
      items={pair.map((version) => ({ key: version.id, imageUrl: version.image_url!, title: label(version),
        subtitle: version.is_current ? "当前" : undefined,
        actions: version.is_current ? [] : [{ label: "设为当前", primary: true, disabled: selecting, onSelect: () => void select(version) }],
      }))} />;
  }

  return <div className="backdrop" onClick={onClose}>
    <div className="card modal versions-modal" role="dialog" aria-modal="true" aria-label={`历史版本 · ${title}`} onClick={(event) => event.stopPropagation()}>
      <div className="drawer-header" style={{ padding: 0, border: "none", gap: 12, flexWrap: "wrap" }}>
        <h2>历史版本 · {title}</h2>
        <span className="selection-spacer" />
        <button className="btn btn-sm btn-primary" disabled={pair.length !== 2} onClick={() => setComparing(true)}>对比所选</button>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>关闭</button>
      </div>
      {versions.error && <span className="error-text" role="alert">{versions.error.message}</span>}
      {!versions.data && !versions.error && <span className="muted">加载中…</span>}
      <div className="versions-grid">
        {rows.map((version) => {
          const imageUrl = version.image_url;
          const checked = picked.includes(version.id);
          const parent = version.source_version_id ? byId.get(version.source_version_id) : undefined;
          return <div key={version.id} className={`version-card ${version.is_current ? "current" : ""}`}>
            {imageUrl && <button type="button" className="photo-frame style-source-pick" aria-pressed={checked}
              aria-label={`选择对比 ${label(version)}`} onClick={() => setPicked((prev) => checked ? prev.filter((id) => id !== version.id) : [...prev, version.id].slice(-2))}>
              <img src={imageUrl} alt={label(version)} loading="lazy" />
              <span className={`checkbox ${checked ? "checked" : ""}`}>{checked ? "✓" : ""}</span>
              {version.is_current && <span className="status-chip selected-chip">当前</span>}
            </button>}
            <div className="version-meta">
              <span>{label(version)}</span>
              {parent && <span className="muted">来自 {label(parent)}</span>}
              {!imageUrl && <span role="status">{STATUS_LABEL[version.status]}</span>}
              {version.error_message && <span className="error-text">{version.error_message}</span>}
              {version.model && <span className="muted">{version.model}</span>}
              {version.created_at && <span className="muted">{new Date(version.created_at).toLocaleString("zh-CN")}</span>}
            </div>
            {imageUrl && <div className="version-actions">
              <a className="btn btn-sm" href={imageUrl} download>下载</a>
              <button className="btn btn-sm" disabled={busy} onClick={() => onEdit({ ...source, image_url: imageUrl, current_version_id: version.id })}>局部编辑</button>
              {!version.is_current && <button className="btn btn-primary btn-sm" disabled={selecting} onClick={() => void select(version)}>设为当前</button>}
            </div>}
          </div>;
        })}
      </div>
    </div>
  </div>;
}
