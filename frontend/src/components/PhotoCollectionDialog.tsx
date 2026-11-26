import { useId, useState } from "react";
import type { PhotoCollection } from "../api";

export type PhotoCollectionRequest =
  | { type: "add"; slotIds: string[] }
  | { type: "rename"; collection: PhotoCollection };

export function PhotoCollectionDialog({ request, collections, saving, onCancel, onSubmit }: {
  request: PhotoCollectionRequest;
  collections: PhotoCollection[];
  saving: boolean;
  onCancel: () => void;
  onSubmit: (name: string, collectionId: string) => void;
}) {
  const titleId = useId();
  const [collectionId, setCollectionId] = useState("");
  const [name, setName] = useState(request.type === "rename" ? request.collection.name : "");
  const adding = request.type === "add";
  const needsName = !adding || !collectionId;
  const valid = !saving && (!needsName || Boolean(name.trim()));
  const cancel = () => { if (!saving) onCancel(); };

  return (
    <div className="backdrop" onClick={cancel}>
      <form
        className="card modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(event) => event.stopPropagation()}
        onKeyDown={(event) => { if (event.key === "Escape") cancel(); }}
        onSubmit={(event) => {
          event.preventDefault();
          if (valid) onSubmit(name.trim(), collectionId);
        }}
      >
        <h2 id={titleId}>{adding ? `加入收藏夹（${request.slotIds.length} 张）` : "重命名收藏夹"}</h2>
        {adding && collections.length > 0 && (
          <label className="field">
            <span className="field-label">目标收藏夹</span>
            <select className="input" value={collectionId} onChange={(event) => setCollectionId(event.target.value)} disabled={saving}>
              <option value="">新建收藏夹</option>
              {collections.map((collection) => <option key={collection.id} value={collection.id}>{collection.name}</option>)}
            </select>
          </label>
        )}
        {needsName && (
          <label className="field">
            <span className="field-label">收藏夹名称</span>
            <input className="input" value={name} maxLength={60} required autoFocus disabled={saving}
              onChange={(event) => setName(event.target.value)} />
          </label>
        )}
        <div className="modal-actions">
          <button className="btn btn-ghost" type="button" onClick={cancel} disabled={saving}>取消</button>
          <button className="btn btn-primary" type="submit" disabled={!valid}>
            {saving ? "正在保存…" : adding ? (needsName ? "新建并加入" : "加入") : "保存"}
          </button>
        </div>
      </form>
    </div>
  );
}
