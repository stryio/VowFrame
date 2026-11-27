import { useCallback, useEffect, useMemo, useRef, useState, type ClipboardEvent, type DragEvent, type PointerEvent } from "react";
import { useSearchParams } from "react-router-dom";
import {
  api,
  type LibraryArea,
  type LibraryImageOptions,
  type LibraryItem,
  type LibraryKind,
  type LibraryStatus,
  type Style,
} from "../api";
import { EmptyState, useConfirm, useToast } from "../components/feedback";

// V7.208: new outfits and scenes are drafted by AI, reviewed here by one person, and only approved ones join the
// catalogue that every project picks from.
const STATUS_NAMES: Record<LibraryStatus, string> = { draft: "待审核", approved: "已入库", rejected: "未通过" };
const JOB_NAMES = { text: "写服装文字", layout: "写布局", image: "生成图片", area: "写拍摄说明" } as const;

export function LibraryPage() {
  const toast = useToast();
  const toastRef = useRef(toast);
  toastRef.current = toast;
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState<LibraryKind>(params.get("new") === "room" ? "room" : "outfit");
  const [status, setStatus] = useState<LibraryStatus>("draft");
  const [items, setItems] = useState<LibraryItem[] | null>(null);
  const [styles, setStyles] = useState<Style[]>([]);
  const [imageOptions, setImageOptions] = useState<LibraryImageOptions | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(params.get("new") !== null);

  const load = useCallback(async () => {
    try {
      setItems(await api.library());
    } catch (err) {
      toastRef.current.error(err);
    }
  }, []);

  useEffect(() => {
    load();
    api.styles().then(setStyles).catch((err) => toastRef.current.error(err));
    api.libraryImageOptions().then(setImageOptions).catch(() => setImageOptions(null));
  }, [load]);

  const replace = (item: LibraryItem) =>
    setItems((prev) => (prev ? [item, ...prev.filter((other) => other.id !== item.id)] : [item]));

  // Poll the item whose job is running (a paid picture takes a minute or two).
  const running = items?.filter((item) => item.job.status === "running").map((item) => item.id).join(",") ?? "";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(async () => {
      for (const id of running.split(",")) {
        try {
          replace(await api.libraryItem(id));
        } catch {
          /* next tick */
        }
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [running]);

  const liveStyles = styles.filter((style) => !style.retired);
  const roomStyles = liveStyles.filter((style) => style.rooms.length > 0);
  const shown = (items ?? []).filter((item) => item.kind === kind && item.status === status);
  const selected = items?.find((item) => item.id === selectedId && item.kind === kind) ?? null;
  const counts = (value: LibraryStatus) => (items ?? []).filter((item) => item.kind === kind && item.status === value).length;

  const created = (item: LibraryItem) => {
    replace(item);
    setStatus("draft");
    setSelectedId(item.id);
    setCreating(false);
    setParams({}, { replace: true });
  };

  return (
    <div className="page library-page">
      <div className="page-header">
        <div>
          <h1>服装与场景库</h1>
          <p className="muted">AI 先设计，你审核；通过的服装和场景会出现在所有项目的选项里。文件存在仓库的 backend/app/library/ 里。</p>
        </div>
      </div>

      <div className="library-toolbar">
        <div className="tabs">
          {(["outfit", "room"] as LibraryKind[]).map((value) => (
            <button key={value} className={`tab ${kind === value ? "active" : ""}`} onClick={() => { setKind(value); setSelectedId(null); }}>
              {value === "outfit" ? "服装" : "场景"}
            </button>
          ))}
        </div>
        <div className="tabs">
          {(["draft", "approved", "rejected"] as LibraryStatus[]).map((value) => (
            <button key={value} className={`tab ${status === value ? "active" : ""}`} onClick={() => { setStatus(value); setSelectedId(null); }}>
              {STATUS_NAMES[value]} {counts(value) > 0 && <span className="tab-count">{counts(value)}</span>}
            </button>
          ))}
        </div>
        <div className="spacer" />
        <button className="btn btn-primary" onClick={() => setCreating((open) => !open)}>
          {creating ? "收起" : kind === "outfit" ? "新建服装" : "新建场景"}
        </button>
      </div>

      {creating &&
        (kind === "outfit" ? (
          <NewOutfit
            styles={liveStyles}
            initialStyle={params.get("style")}
            initialRequest={params.get("request") ?? ""}
            briefId={params.get("brief")}
            onCreated={created}
          />
        ) : (
          <NewRoom
            styles={roomStyles}
            initialStyle={params.get("style")}
            initialRequest={params.get("request") ?? ""}
            briefId={params.get("brief")}
            onCreated={created}
          />
        ))}

      <div className="library-body">
        <div className="library-list">
          {items === null ? (
            <p className="muted">加载中…</p>
          ) : shown.length === 0 ? (
            <EmptyState title={`没有${STATUS_NAMES[status]}的${kind === "outfit" ? "服装" : "场景"}`} description="点「新建」让 AI 设计一个，或在拍摄方案的提议里点「去设计」。" />
          ) : (
            shown.map((item) => (
              <button key={item.id} className={`library-card ${item.id === selectedId ? "selected" : ""}`} onClick={() => setSelectedId(item.id)}>
                <div className="library-thumb">{item.image_url ? <img src={item.image_url} alt="" /> : <span className="muted">未出图</span>}</div>
                <div className="library-card-text">
                  <strong>{item.name || "未命名"}</strong>
                  <span className="muted">{item.style_ids.map((id) => styles.find((style) => style.id === id)?.name ?? id).join("、")}</span>
                  {item.job.status === "running" && <span className="badge">正在{item.job.kind ? JOB_NAMES[item.job.kind] : "处理"}</span>}
                  {item.job.status === "failed" && <span className="badge badge-error">失败</span>}
                </div>
              </button>
            ))
          )}
        </div>
        <div className="library-detail">
          {selected ? (
            <ItemDetail key={selected.id} item={selected} styles={kind === "outfit" ? liveStyles : roomStyles} allStyles={styles} imageOptions={imageOptions} onChange={replace} />
          ) : (
            <p className="muted library-hint">从左边选一项查看和审核。</p>
          )}
        </div>
      </div>
    </div>
  );
}

function StyleChips({ styles, value, onChange, single = false, disabled = false }: {
  styles: Style[];
  value: string[];
  onChange: (next: string[]) => void;
  single?: boolean;
  disabled?: boolean;
}) {
  return (
    <div className="brief-chips">
      {styles.map((style) => {
        const on = value.includes(style.id);
        return (
          <button
            key={style.id}
            type="button"
            disabled={disabled}
            className={`shot-pill ${on ? "active" : ""}`}
            onClick={() => onChange(single ? [style.id] : on ? value.filter((id) => id !== style.id) : [...value, style.id])}
          >
            {style.name}
          </button>
        );
      })}
    </div>
  );
}

function NewOutfit({ styles, initialStyle, initialRequest, briefId, onCreated }: {
  styles: Style[];
  initialStyle: string | null;
  initialRequest: string;
  briefId: string | null;
  onCreated: (item: LibraryItem) => void;
}) {
  const toast = useToast();
  const [styleIds, setStyleIds] = useState<string[]>(initialStyle ? [initialStyle] : []);
  const [request, setRequest] = useState(initialRequest);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      onCreated(await api.createLibraryOutfit({ style_ids: styleIds, request, source_brief_id: briefId }));
    } catch (err) {
      toast.error(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="card library-new">
      <h3>新建服装</h3>
      <label className="field">
        <span className="field-label">挂在哪些风格下</span>
        <StyleChips styles={styles} value={styleIds} onChange={setStyleIds} />
      </label>
      <label className="field">
        <span className="field-label">设计需求</span>
        <textarea className="textarea" rows={3} value={request} onChange={(event) => setRequest(event.target.value)} placeholder="例如：缎面法式方领、短泡泡袖、及地A字裙，要显年轻" />
      </label>
      <div className="library-actions">
        <span className="muted">只用文字模型写三句服装描述，不出图。</span>
        <button className="btn btn-primary" disabled={busy || styleIds.length === 0 || !request.trim()} onClick={submit}>
          {busy ? "AI 正在设计…" : "让 AI 设计"}
        </button>
      </div>
    </div>
  );
}

function NewRoom({ styles, initialStyle, initialRequest, briefId, onCreated }: {
  styles: Style[];
  initialStyle: string | null;
  initialRequest: string;
  briefId: string | null;
  onCreated: (item: LibraryItem) => void;
}) {
  const toast = useToast();
  const [styleId, setStyleId] = useState(initialStyle && styles.some((style) => style.id === initialStyle) ? initialStyle : "");
  const [mode, setMode] = useState<"scene" | "studio">("scene");
  const [request, setRequest] = useState(initialRequest);
  const [file, setFile] = useState<File | null>(null);
  // V7.279: an angle of an existing room instead of a new room; area null adds a new area.
  const [angle, setAngle] = useState(false);
  const [roomId, setRoomId] = useState("");
  const [areaNumber, setAreaNumber] = useState<number | null>(null);
  const angleRooms = (styles.find((style) => style.id === styleId)?.rooms ?? []).filter((room) => !room.placed);
  const baseRoom = angleRooms.find((room) => room.id === roomId) ?? null;
  // Areas 2 and 3 described only in words can get a picture; a room with fewer than 3 areas can get a new one.
  const wordAreas = baseRoom ? baseRoom.areas.map((area, index) => ({ ...area, number: index + 1 })).filter((area) => area.number > 1 && !area.image_url) : [];
  const canAddArea = baseRoom !== null && baseRoom.areas.length < 3;
  const angleReady = !angle || (baseRoom !== null && (areaNumber !== null ? wordAreas.some((area) => area.number === areaNumber) : canAddArea));
  const [busy, setBusy] = useState(false);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => {
    if (!styleId && initialStyle && styles.some((style) => style.id === initialStyle)) setStyleId(initialStyle);
  }, [styles, styleId, initialStyle]);

  const take = (files: FileList | File[] | null) => {
    const picture = Array.from(files ?? []).find((item) => item.type.startsWith("image/"));
    if (picture) setFile(picture);
  };
  const submit = async () => {
    if (!file) return;
    setBusy(true);
    try {
      onCreated(await api.createLibraryRoom({
        style_id: styleId, request, mode, reference: file, source_brief_id: briefId,
        ...(angle ? { base_room: roomId, base_area: areaNumber } : {}),
      }));
    } catch (err) {
      toast.error(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="card library-new">
      <h3>新建场景</h3>
      <div className="field">
        <span>新建什么</span>
        <div className="tabs">
          <button className={`tab ${!angle ? "active" : ""}`} onClick={() => setAngle(false)}>新场景</button>
          <button className={`tab ${angle ? "active" : ""}`} onClick={() => setAngle(true)}>给已有场景加角度</button>
        </div>
        {angle && <span className="muted">同一个地方换一个角落：以场景主图保证是同一个地方，参考图提供这个角落的陈设。一个场景最多 3 个区域。</span>}
      </div>
      <label className="field">
        <span className="field-label">属于哪个风格</span>
        {styles.length === 0 ? <span className="muted">没有带场景的风格</span> : <StyleChips styles={styles} value={styleId ? [styleId] : []} onChange={(next) => { setStyleId(next[0] ?? ""); setRoomId(""); setAreaNumber(null); }} single />}
      </label>
      {angle && styleId && (
        <div className="field">
          <span className="field-label">加在哪个场景</span>
          {angleRooms.length === 0 ? (
            <span className="muted">这个风格没有可以加角度的场景（按固定站位合成的场景暂不支持）</span>
          ) : (
            <div className="brief-chips">
              {angleRooms.map((room) => (
                <button
                  key={room.id}
                  type="button"
                  className={`shot-pill ${room.id === roomId ? "active" : ""}`}
                  onClick={() => {
                    setRoomId(room.id);
                    const firstWordArea = room.areas.findIndex((area, index) => index > 0 && !area.image_url);
                    setAreaNumber(room.areas.length < 3 || firstWordArea < 0 ? null : firstWordArea + 1);
                  }}
                >
                  {room.name}（{room.areas.length} 个区域）
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      {angle && baseRoom && (
        <div className="field">
          <span className="field-label">这个角度是</span>
          <div className="brief-chips">
            {canAddArea && (
              <button type="button" className={`shot-pill ${areaNumber === null ? "active" : ""}`} onClick={() => setAreaNumber(null)}>新区域</button>
            )}
            {wordAreas.map((area) => (
              <button key={area.number} type="button" className={`shot-pill ${areaNumber === area.number ? "active" : ""}`} onClick={() => setAreaNumber(area.number)}>
                给区域 {area.number}「{area.name}」配图
              </button>
            ))}
          </div>
          {!canAddArea && wordAreas.length === 0 && <span className="muted">这个场景的 3 个区域都已经有图了</span>}
          {baseRoom.areas[0].image_url && <img className="library-angle-main" src={baseRoom.areas[0].image_url} alt="场景主图" />}
        </div>
      )}
      <div className="field">
        <span>参考图类型</span>
        <div className="tabs">
          <button className={`tab ${mode === "scene" ? "active" : ""}`} onClick={() => setMode("scene")}>实景参考</button>
          <button className={`tab ${mode === "studio" ? "active" : ""}`} onClick={() => setMode("studio")}>影棚背景</button>
        </div>
        <span className="muted">
          {mode === "scene"
            ? "人物占画面不多时用：程序在本地自动识别人物并重度模糊，模糊后的图才会发出去。"
            : "人物占满画面的影棚照用：发原图，让模型去掉人物、补全背景。"}
        </span>
      </div>
      <div
        className="library-drop"
        tabIndex={0}
        onPaste={(event: ClipboardEvent) => take(event.clipboardData.files)}
        onDragOver={(event: DragEvent) => event.preventDefault()}
        onDrop={(event: DragEvent) => { event.preventDefault(); take(event.dataTransfer.files); }}
      >
        {preview ? <img src={preview} alt="" /> : <span className="muted">把一张参考图拖到这里，或点这里后 Ctrl+V 粘贴</span>}
        <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => take(event.target.files)} />
      </div>
      <label className="field">
        <span className="field-label">想要的效果（可选）</span>
        <textarea className="textarea" rows={2} value={request} onChange={(event) => setRequest(event.target.value)} placeholder="例如：保留拱窗和旋转楼梯，花艺换成白绿色" />
      </label>
      <div className="library-actions">
        <span className="muted">上传后先给你看模糊后的参考图和 AI 写的布局，不出图。</span>
        <button className="btn btn-primary" disabled={busy || !styleId || !file || !angleReady} onClick={submit}>
          {busy ? "正在识别人物、写布局…" : "上传参考图"}
        </button>
      </div>
    </div>
  );
}

function ItemDetail({ item, styles, allStyles, imageOptions, onChange }: {
  item: LibraryItem;
  styles: Style[];
  allStyles: Style[];
  imageOptions: LibraryImageOptions | null;
  onChange: (item: LibraryItem) => void;
}) {
  const toast = useToast();
  const { confirm, dialog } = useConfirm();
  const draft = item.status === "draft";
  const running = item.job.status === "running";
  const [name, setName] = useState(item.name);
  const [styleIds, setStyleIds] = useState(item.style_ids);
  const [outfit, setOutfit] = useState(item.outfit);
  const [layout, setLayout] = useState(item.room?.layout ?? "");
  const [area, setArea] = useState<LibraryArea | null>(item.room?.area ?? null);
  const [feedback, setFeedback] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  // Server changes (a rewrite, a finished job) replace the local copy; local edits are kept until saved.
  useEffect(() => {
    setName(item.name);
    setStyleIds(item.style_ids);
    setOutfit(item.outfit);
    setLayout(item.room?.layout ?? "");
    setArea(item.room?.area ?? null);
  }, [item.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const dirty =
    name !== item.name ||
    styleIds.join() !== item.style_ids.join() ||
    JSON.stringify(outfit) !== JSON.stringify(item.outfit) ||
    layout !== (item.room?.layout ?? "") ||
    JSON.stringify(area) !== JSON.stringify(item.room?.area ?? null);

  const run = async (label: string, action: () => Promise<LibraryItem>) => {
    setBusy(label);
    try {
      onChange(await action());
      return true;
    } catch (err) {
      toast.error(err);
      return false;
    } finally {
      setBusy(null);
    }
  };
  const save = () =>
    run("save", () =>
      api.updateLibraryItem(item.id, {
        name,
        style_ids: styleIds,
        ...(outfit ? { outfit } : {}),
        ...(item.room ? { room: { layout, ...(area ? { area } : {}) } } : {}),
      }),
    );
  const option = item.kind === "outfit" ? imageOptions?.outfit : imageOptions?.room;
  const generate = async () => {
    const ok = await confirm({
      title: item.kind === "outfit" ? "生成服装图" : "生成场景图",
      message: `将生成 1 张图片，模型 ${option ? `${option.model}（${option.provider}）` : "（未读到设置）"}，会计费；失败不会自动重试。`,
      confirmText: "生成 1 张",
    });
    if (ok) run("image", () => api.generateLibraryImage(item.id));
  };
  const approve = async () => {
    if (dirty && !(await save())) return;
    run("approve", () => api.approveLibraryItem(item.id, styleIds));
  };

  const styleNames = item.style_ids.map((id) => allStyles.find((style) => style.id === id)?.name ?? id).join("、");
  const canApprove = draft && !running && item.image_url && (item.kind === "outfit" || item.room?.area) && styleIds.length > 0;

  return (
    <div className="card library-item">
      {dialog}
      <div className="library-item-head">
        <span className={`badge ${item.status === "rejected" ? "badge-error" : ""}`}>{STATUS_NAMES[item.status]}</span>
        {draft ? <input className="input library-name" value={name} onChange={(event) => setName(event.target.value)} /> : <h3>{item.name}</h3>}
      </div>
      {item.request && <p className="muted">需求：{item.request}</p>}
      {item.note && <p className="library-note">{item.note}</p>}
      {item.status === "rejected" && <p className="library-reason">未通过的理由：{item.reject_reason}</p>}

      <div className="field">
        <span>{item.kind === "outfit" ? "挂在哪些风格下" : "风格"}</span>
        {draft && item.kind === "outfit" ? <StyleChips styles={styles} value={styleIds} onChange={setStyleIds} /> : <span>{styleNames}</span>}
      </div>

      {item.room?.base_room && <AngleInfo item={item} styles={allStyles} />}

      {item.kind === "room" && item.room && (
        <ReferenceEditor item={item} disabled={!draft || running || busy !== null} onBoxes={(boxes) => run("boxes", () => api.setLibraryBoxes(item.id, boxes))} />
      )}

      {item.outfit && outfit && (
        <div className="library-text">
          {(["bride", "groom", "headwear"] as const).map((field) => (
            <label key={field} className="field">
              <span>{field === "bride" ? "新娘" : field === "groom" ? "新郎" : "头纱与配饰"}</span>
              <textarea className="textarea" rows={field === "bride" ? 5 : 3} value={outfit[field]} disabled={!draft} onChange={(event) => setOutfit({ ...outfit, [field]: event.target.value })} />
            </label>
          ))}
        </div>
      )}
      {item.room && (
        <label className="field">
          <span>布局（交给图片模型）</span>
          <textarea className="textarea" rows={4} value={layout} disabled={!draft} onChange={(event) => setLayout(event.target.value)} />
        </label>
      )}

      {draft && (
        <div className="library-rewrite">
          <input className="input" value={feedback} onChange={(event) => setFeedback(event.target.value)} placeholder={item.kind === "outfit" ? "修改意见，例如：袖子再短一点，裙摆不要拖尾" : "修改意见，例如：楼梯要保留，花少一点"} />
          <button className="btn btn-ghost" disabled={busy !== null || running || !feedback.trim()} onClick={async () => { if (await run("write", () => api.rewriteLibraryItem(item.id, feedback))) setFeedback(""); }}>
            {busy === "write" ? "重写中…" : "按意见重写"}
          </button>
        </div>
      )}

      <div className="library-image">
        {item.image_url ? <img src={item.image_url} alt="" /> : <div className="library-image-empty muted">还没有{item.kind === "outfit" ? "服装图" : "场景图"}</div>}
        {running && <div className="library-image-running">正在{item.job.kind ? JOB_NAMES[item.job.kind] : "处理"}…</div>}
      </div>
      {item.job.status === "failed" && <p className="library-reason">上次{item.job.kind ? JOB_NAMES[item.job.kind] : "处理"}失败：{item.job.error}</p>}

      {item.room && (item.room.area || (draft && item.image_url)) && (
        <div className="library-area">
          <div className="library-area-head">
            <strong>拍摄说明（交给 AI 导演）</strong>
            {draft && item.image_url && (
              <button className="btn btn-ghost btn-sm" disabled={busy !== null || running} onClick={() => run("area", () => api.writeLibraryArea(item.id))}>
                {busy === "area" ? "看图中…" : item.room.area ? "看图重写" : "看图写说明"}
              </button>
            )}
          </div>
          {area &&
            (["name", "text", "light", "play"] as const).map((field) => (
              <label key={field} className="field">
                <span>{{ name: "位置名", text: "场景里有什么", light: "光线", play: "两人能做的互动" }[field]}</span>
                {field === "name" ? (
                  <input className="input" value={area.name} disabled={!draft} onChange={(event) => setArea({ ...area, name: event.target.value })} />
                ) : (
                  <textarea className="textarea" rows={field === "light" ? 2 : 4} value={area[field]} disabled={!draft} onChange={(event) => setArea({ ...area, [field]: event.target.value })} />
                )}
              </label>
            ))}
        </div>
      )}

      {draft && (
        <div className="library-actions library-review">
          <button className="btn btn-ghost" disabled={!dirty || busy !== null || running} onClick={save}>{busy === "save" ? "保存中…" : "保存改动"}</button>
          <button className="btn" disabled={busy !== null || running || dirty} title={dirty ? "先保存改动" : undefined} onClick={generate}>
            {item.image_url ? "按当前文字再生成 1 张" : `生成${item.kind === "outfit" ? "服装图" : "场景图"}（1 张）`}
          </button>
          <div className="spacer" />
          <input className="input library-reject-reason" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="不通过的理由（必填）" />
          <button className="btn btn-danger" disabled={busy !== null || running || !reason.trim()} onClick={() => run("reject", () => api.rejectLibraryItem(item.id, reason))}>不通过</button>
          <button className="btn btn-primary" disabled={!canApprove || busy !== null} title={!item.image_url ? "先生成图片" : item.kind === "room" && !item.room?.area ? "先写拍摄说明" : undefined} onClick={approve}>
            通过，入库
          </button>
        </div>
      )}
      {item.status === "rejected" && (
        <div className="library-actions">
          <button className="btn btn-ghost" disabled={busy !== null} onClick={() => run("reopen", () => api.reopenLibraryItem(item.id))}>重新打开修改</button>
        </div>
      )}

      {item.history.length > 0 && (
        <details className="library-history">
          <summary>记录（{item.history.length}）</summary>
          <ul>
            {item.history.map((entry, index) => (
              <li key={index}>
                <span className="muted">{new Date(entry.at).toLocaleString()}</span> {entry.action}
                {entry.note ? `：${entry.note}` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** V7.279: which room an angle belongs to, with the room's main picture to compare against. */
function AngleInfo({ item, styles }: { item: LibraryItem; styles: Style[] }) {
  const room = styles.find((style) => style.id === item.style_ids[0])?.rooms.find((other) => other.id === item.room?.base_room);
  const number = item.room?.base_area ?? null;
  const target = number === null ? "新区域" : `区域 ${number}「${room?.areas[number - 1]?.name ?? "?"}」配图`;
  return (
    <div className="field">
      <span>角度</span>
      <span>场景「{room?.name ?? item.room?.base_room}」的{target}；生成时先发这张主图，再发参考图。</span>
      {room?.areas[0].image_url && <img className="library-angle-main" src={room.areas[0].image_url} alt="场景主图" />}
    </div>
  );
}

/** The cleaned reference that is sent; drag on it to blur a person the detector missed. */
function ReferenceEditor({ item, disabled, onBoxes }: { item: LibraryItem; disabled: boolean; onBoxes: (boxes: number[][]) => void }) {
  const frame = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const boxes = item.room?.extra_boxes ?? [];
  if (!item.reference_url) return null;
  const point = (event: PointerEvent) => {
    const rect = frame.current!.getBoundingClientRect();
    return {
      x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
      y: Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
    };
  };
  const studio = item.room?.mode === "studio";
  const canDraw = !disabled && !studio;
  return (
    <div className="field">
      <span>{studio ? "参考图（原图发送，由模型去掉人物）" : "发出去的参考图（人物已自动模糊）"}</span>
      <div
        ref={frame}
        className={`library-reference ${canDraw ? "drawable" : ""}`}
        onPointerDown={(event) => {
          if (!canDraw) return;
          const p = point(event);
          (event.target as Element).setPointerCapture?.(event.pointerId);
          setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y });
        }}
        onPointerMove={(event) => drag && setDrag({ ...drag, x1: point(event).x, y1: point(event).y })}
        onPointerUp={() => {
          if (!drag) return;
          const box = [Math.min(drag.x0, drag.x1), Math.min(drag.y0, drag.y1), Math.max(drag.x0, drag.x1), Math.max(drag.y0, drag.y1)];
          setDrag(null);
          if (box[2] - box[0] > 0.01 && box[3] - box[1] > 0.01) onBoxes([...boxes, box]);
        }}
      >
        <img src={item.reference_url} alt="" draggable={false} />
        {boxes.map((box, index) => (
          <div key={index} className="library-box" style={{ left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${(box[2] - box[0]) * 100}%`, height: `${(box[3] - box[1]) * 100}%` }} />
        ))}
        {drag && (
          <div
            className="library-box drawing"
            style={{
              left: `${Math.min(drag.x0, drag.x1) * 100}%`,
              top: `${Math.min(drag.y0, drag.y1) * 100}%`,
              width: `${Math.abs(drag.x1 - drag.x0) * 100}%`,
              height: `${Math.abs(drag.y1 - drag.y0) * 100}%`,
            }}
          />
        )}
      </div>
      {canDraw && (
        <span className="muted">
          有没被模糊到的人，在图上拖出一个框补上。
          {boxes.length > 0 && (
            <button className="btn btn-ghost btn-sm" onClick={() => onBoxes([])}>清除手动框（{boxes.length}）</button>
          )}
        </span>
      )}
    </div>
  );
}
