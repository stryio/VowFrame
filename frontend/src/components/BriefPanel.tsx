import { useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";
import { api, assetUrl, type Brief, type BriefPlan, type BriefStyle, type LookOptions, type MakeupLevel, type Style } from "../api";
import { Link } from "react-router-dom";
import { useToast } from "./feedback";

// V7.206 (2026-11-22, user: 我们需要一个整体基调，统筹化妆造型，服饰/场景，摄影师，修图师……得先知道要什么画面): the creative
// director's shooting plan. The user pastes the customer's chat (text and pictures), the director writes a plan from
// the catalogue, the user edits or revises it, and confirming it sets the styles' outfits and the makeup levels.

const LEVELS: [MakeupLevel, string][] = [["light", "淡妆"], ["natural", "自然"], ["refined", "精致"]];
const SHOT_COUNTS = [4, 8, 12, 20] as const;
const MAX_IMAGES = 10;

const imageFiles = (items: Iterable<File>) => [...items].filter((file) => /^image\/(jpeg|png|webp)$/.test(file.type));

export function BriefPanel({ projectId, styles, options, onConfirmed }: {
  projectId: string;
  styles: Style[];
  options: LookOptions;
  /** The plan's style ids, after the user confirms it. */
  onConfirmed: (styleIds: string[]) => void;
}) {
  const toast = useToast();
  const [briefs, setBriefs] = useState<Brief[] | null>(null);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const [busy, setBusy] = useState(false);
  // A confirmed plan folds to one line, so the looks below stay in view.
  const [open, setOpen] = useState<boolean | null>(null);
  // The toast object is new on every render of its provider; keep the load effect keyed on the project only.
  const toastRef = useRef(toast);
  toastRef.current = toast;

  useEffect(() => {
    let cancelled = false;
    setBriefs(null);
    api.briefs(projectId).then((list) => {
      if (cancelled) return;
      setBriefs(list);
      setCurrentId((list.find((item) => item.confirmed_at) ?? list[0])?.id ?? null);
      setOpen(!list.some((item) => item.confirmed_at));
    }).catch((err) => !cancelled && toastRef.current.error(err));
    return () => { cancelled = true; };
  }, [projectId]);

  const replace = (brief: Brief) => {
    setBriefs((list) => {
      const rest = (list ?? []).filter((item) => item.id !== brief.id)
        .map((item) => (brief.confirmed_at && item.confirmed_at ? { ...item, confirmed_at: null } : item));
      return [brief, ...rest].sort((a, b) => b.created_at.localeCompare(a.created_at));
    });
    setCurrentId(brief.id);
  };

  const run = async (action: () => Promise<Brief>) => {
    setBusy(true);
    try {
      const brief = await action();
      replace(brief);
      return brief;
    } catch (err) {
      toast.error(err);
      return null;
    } finally {
      setBusy(false);
    }
  };

  if (!briefs) return <div className="card brief-card muted">拍摄方案加载中…</div>;

  const current = briefs.find((item) => item.id === currentId) ?? null;
  const showInput = writing || !current;
  if (open === false && current?.confirmed_at && !writing) {
    return (
      <section className="card brief-card brief-folded" aria-label="拍摄方案">
        <h3>拍摄方案</h3>
        <span className="badge">已确认</span>
        <span className="muted brief-folded-summary">{current.plan.summary}</span>
        <button className="btn btn-ghost btn-sm" onClick={() => setOpen(true)}>展开</button>
      </section>
    );
  }

  return (
    <section className="card brief-card" aria-label="拍摄方案">
      <div className="brief-head">
        <div>
          <h3>拍摄方案</h3>
          <p className="muted">
            把和客户的聊天记录粘贴进来（文字、截图、客户喜欢的样片都可以），AI 总监按工作室的风格目录定方案：拍哪些风格、穿哪套、在哪拍、妆容和张数。
            只用文字模型，不出图；确认后才开始做造型和试拍。
          </p>
        </div>
        {current && (
          <div className="brief-head-actions">
            {briefs.length > 1 && (
              <select className="input" aria-label="方案版本" value={current.id} onChange={(event) => { setCurrentId(event.target.value); setWriting(false); }}>
                {briefs.map((item, index) => (
                  <option key={item.id} value={item.id}>
                    第 {briefs.length - index} 版{item.confirmed_at ? "（已确认）" : ""} · {item.created_at.slice(5, 16).replace("T", " ")}
                  </option>
                ))}
              </select>
            )}
            {!writing && <button className="btn btn-ghost btn-sm" onClick={() => setWriting(true)}>重新写方案</button>}
            {current.confirmed_at && !writing && <button className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>收起</button>}
          </div>
        )}
      </div>

      {showInput && (
        <BriefInput
          busy={busy}
          onCancel={current ? () => setWriting(false) : undefined}
          onSubmit={async (text, images) => {
            const brief = await run(() => api.createBrief(projectId, { text, images }));
            if (brief) setWriting(false);
          }}
        />
      )}

      {!showInput && current && (
        <BriefView
          key={`${current.id}-${current.updated_at}`}
          brief={current}
          styles={styles}
          options={options}
          busy={busy}
          onSave={(plan) => run(() => api.updateBrief(current.id, plan))}
          onRevise={(feedback, text, images) =>
            run(() => api.createBrief(projectId, { text, images, feedback, previousBriefId: current.id }))}
          onConfirm={async () => {
            const brief = await run(() => api.confirmBrief(current.id));
            if (brief) {
              setOpen(false);
              onConfirmed(brief.plan.styles.map((item) => item.style_id));
              toast.info("方案已确认：各风格的服装和妆容浓淡已按方案设置");
            }
          }}
          onUnconfirm={() => run(() => api.unconfirmBrief(current.id))}
        />
      )}
    </section>
  );
}

// ---------- Customer material ----------

function useImagePicker() {
  const [images, setImages] = useState<File[]>([]);
  const [previews, setPreviews] = useState<string[]>([]);
  useEffect(() => {
    const urls = images.map((file) => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [images]);
  const add = (files: File[]) => setImages((list) => [...list, ...files].slice(0, MAX_IMAGES));
  const remove = (index: number) => setImages((list) => list.filter((_, i) => i !== index));
  const onPaste = (event: ClipboardEvent) => {
    const files = imageFiles([...event.clipboardData.items].map((item) => item.getAsFile()).filter((file): file is File => file !== null));
    if (files.length) {
      event.preventDefault();
      add(files);
    }
  };
  const onDrop = (event: DragEvent) => {
    const files = imageFiles(event.dataTransfer.files);
    if (files.length) {
      event.preventDefault();
      add(files);
    }
  };
  return { images, previews, add, remove, onPaste, onDrop, clear: () => setImages([]) };
}

function ImagePickerRow({ picker, label }: { picker: ReturnType<typeof useImagePicker>; label: string }) {
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div className="brief-images">
      {picker.previews.map((url, index) => (
        <div key={url} className="brief-thumb">
          <img src={url} alt={`客户图片 ${index + 1}`} />
          <span className="brief-thumb-num">{index + 1}</span>
          <button className="brief-thumb-remove" aria-label={`移除客户图片 ${index + 1}`} onClick={() => picker.remove(index)}>×</button>
        </div>
      ))}
      {picker.images.length < MAX_IMAGES && (
        <button className="brief-thumb brief-thumb-add" onClick={() => inputRef.current?.click()}>
          + {label}
        </button>
      )}
      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        multiple
        hidden
        onChange={(event) => {
          picker.add(imageFiles(event.target.files ?? []));
          event.target.value = "";
        }}
      />
    </div>
  );
}

function BriefInput({ busy, onSubmit, onCancel }: {
  busy: boolean;
  onSubmit: (text: string, images: File[]) => void;
  onCancel?: () => void;
}) {
  const [text, setText] = useState("");
  const picker = useImagePicker();
  const empty = !text.trim() && picker.images.length === 0;
  return (
    <div className="brief-input" onDragOver={(event) => event.preventDefault()} onDrop={picker.onDrop}>
      <textarea
        className="input textarea"
        rows={8}
        value={text}
        placeholder={"粘贴和客户的聊天记录，例如：\n客户：想要法式复古和中式各一组，不要帽子\n我：好的，总共拍多少张？\n客户：30 张左右\n\n截图和客户发来的样片可以直接 Ctrl+V 粘贴，或拖到这里。"}
        onChange={(event) => setText(event.target.value)}
        onPaste={picker.onPaste}
        disabled={busy}
      />
      <ImagePickerRow picker={picker} label="截图或样片" />
      <div className="brief-actions">
        <span className="muted">最多 {MAX_IMAGES} 张图。写方案大约需要一两分钟。</span>
        {onCancel && <button className="btn btn-ghost" disabled={busy} onClick={onCancel}>取消</button>}
        <button className="btn btn-primary" disabled={busy || empty} onClick={() => onSubmit(text, picker.images)}>
          {busy ? "AI 总监正在写方案…" : "生成拍摄方案"}
        </button>
      </div>
    </div>
  );
}

// ---------- The plan ----------

function BriefView({ brief, styles, options, busy, onSave, onRevise, onConfirm, onUnconfirm }: {
  brief: Brief;
  styles: Style[];
  options: LookOptions;
  busy: boolean;
  onSave: (plan: BriefPlan) => Promise<Brief | null>;
  onRevise: (feedback: string, text: string, images: File[]) => Promise<Brief | null>;
  onConfirm: () => void;
  onUnconfirm: () => void;
}) {
  const [plan, setPlan] = useState<BriefPlan>(brief.plan);
  const [revising, setRevising] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [moreText, setMoreText] = useState("");
  const picker = useImagePicker();
  const locked = Boolean(brief.confirmed_at);
  const dirty = JSON.stringify(plan) !== JSON.stringify(brief.plan);
  const styleName = (id: string) => styles.find((style) => style.id === id)?.name ?? id;
  const setStyle = (index: number, patch: Partial<BriefStyle>) =>
    setPlan((value) => ({ ...value, styles: value.styles.map((item, i) => (i === index ? { ...item, ...patch } : item)) }));
  const totalShots = plan.styles.reduce((sum, item) => sum + item.shot_count, 0);
  const proposals = plan.styles.filter((item) => item.new_design).length + plan.styles.filter((item) => item.new_room).length;

  return (
    <div className="brief-view">
      <details className="brief-material">
        <summary>客户材料{brief.image_asset_ids.length ? `（${brief.image_asset_ids.length} 张图）` : ""}{brief.feedback ? " · 本版按修改意见重写" : ""}</summary>
        {brief.text && <pre className="brief-text">{brief.text}</pre>}
        {brief.image_asset_ids.length > 0 && (
          <div className="brief-images">
            {brief.image_asset_ids.map((id, index) => (
              <a key={id} className="brief-thumb" href={assetUrl(id)} target="_blank" rel="noreferrer">
                <img src={assetUrl(id)} alt={`客户图片 ${index + 1}`} />
                <span className="brief-thumb-num">{index + 1}</span>
              </a>
            ))}
          </div>
        )}
        {brief.feedback && <p className="muted">修改意见：{brief.feedback}</p>}
      </details>

      <p className="brief-summary">{plan.summary}</p>

      <div className="brief-lists">
        <BriefList title="客户想要" items={plan.customer_wants} />
        <BriefList title="客户不要" items={plan.customer_avoids} />
      </div>
      {plan.open_questions.length > 0 && (
        <div className="brief-questions">
          <h4>建议先问客户</h4>
          <ul>{plan.open_questions.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
      )}

      <div className="brief-levels">
        <LevelRow label="新娘妆容" value={plan.bride_makeup_level} disabled={locked} onChange={(value) => setPlan({ ...plan, bride_makeup_level: value })} />
        <LevelRow label="新郎精修" value={plan.groom_makeup_level} disabled={locked} onChange={(value) => setPlan({ ...plan, groom_makeup_level: value })} />
      </div>

      <div className="brief-styles">
        {plan.styles.map((item, index) => {
          const style = styles.find((value) => value.id === item.style_id);
          const outfits = options.style_outfits[item.style_id] ?? [];
          const colors = options.styles[item.style_id]
            ? [options.styles[item.style_id].primary, ...options.styles[item.style_id].alternates]
            : options.makeup_colors.map((color) => color.id);
          return (
            <article key={item.style_id} className="brief-style">
              <header>
                <h4>{styleName(item.style_id)}</h4>
                <div className="shot-switch" role="group" aria-label={`${styleName(item.style_id)}张数`}>
                  {SHOT_COUNTS.map((count) => (
                    <button key={count} className={`shot-pill ${item.shot_count === count ? "active" : ""}`}
                      disabled={locked || item.shot_count === count} onClick={() => setStyle(index, { shot_count: count })}>
                      {count} 张
                    </button>
                  ))}
                </div>
              </header>
              <p className="muted">{item.reason}</p>

              <div className="brief-grid">
                {outfits.length > 0 && (
                  <label>
                    <span>服装</span>
                    <select className="input" value={item.outfit_id ?? ""} disabled={locked}
                      onChange={(event) => setStyle(index, { outfit_id: event.target.value || null })}>
                      {outfits.map((id) => (
                        <option key={id} value={id}>{options.outfits.find((outfit) => outfit.id === id)?.name ?? id}</option>
                      ))}
                    </select>
                    {item.outfit_reason && <small className="muted">{item.outfit_reason}</small>}
                  </label>
                )}
                <label>
                  <span>妆容色系</span>
                  <select className="input" value={item.makeup_color} disabled={locked}
                    onChange={(event) => setStyle(index, { makeup_color: event.target.value })}>
                    {colors.map((id) => (
                      <option key={id} value={id}>{options.makeup_colors.find((color) => color.id === id)?.name ?? id}</option>
                    ))}
                  </select>
                </label>
              </div>

              {style && style.rooms.length > 0 && (
                <div className="brief-rooms">
                  <span>场景</span>
                  <div className="brief-chips">
                    {style.rooms.map((room) => {
                      const on = item.room_ids.includes(room.id);
                      return (
                        <button key={room.id} className={`shot-pill ${on ? "active" : ""}`}
                          disabled={locked || (!on && item.room_ids.length >= 3)}
                          onClick={() => setStyle(index, { room_ids: on ? item.room_ids.filter((id) => id !== room.id) : [...item.room_ids, room.id] })}>
                          {room.name}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {(item.new_design || item.new_room) && (
                <div className="brief-proposals">
                  {item.new_design && <Proposal title="提议新做服装" text={item.new_design} locked={locked} onDrop={() => setStyle(index, { new_design: null })}
                    designUrl={libraryUrl("outfit", item.style_id, item.new_design, brief.id)} />}
                  {item.new_room && <Proposal title="提议新做场景" text={item.new_room} locked={locked} onDrop={() => setStyle(index, { new_room: null })}
                    designUrl={libraryUrl("room", item.style_id, item.new_room, brief.id)} />}
                </div>
              )}

              <TextRow label="本客户的调整" hint="交给化妆和 AI 导演" value={item.direction} locked={locked}
                onChange={(value) => setStyle(index, { direction: value })} />
              <TextRow label="点名要拍的画面" hint="交给 AI 导演" value={item.shot_notes} locked={locked}
                onChange={(value) => setStyle(index, { shot_notes: value })} />
            </article>
          );
        })}
      </div>

      <TextRow label="修图注意" hint="交给修图" value={plan.retouch_notes} locked={locked}
        onChange={(value) => setPlan({ ...plan, retouch_notes: value })} />

      <p className="muted brief-estimate">
        共 {plan.styles.length} 个风格、约 {totalShots} 张成片{proposals ? `；${proposals} 项新做提议需要先审核，审核前用目录里最接近的` : ""}。
        造型候选和样片的张数另算，开始生成前会再显示。
      </p>

      {revising && !locked && (
        <div className="brief-input" onDragOver={(event) => event.preventDefault()} onDrop={picker.onDrop}>
          <textarea className="input textarea" rows={3} value={feedback} disabled={busy}
            placeholder="写给 AI 总监的修改意见，例如：中式换成新中式，不要帽子，总张数 30"
            onChange={(event) => setFeedback(event.target.value)} />
          <textarea className="input textarea" rows={3} value={moreText} disabled={busy} onPaste={picker.onPaste}
            placeholder="客户的新消息（选填），截图可直接粘贴"
            onChange={(event) => setMoreText(event.target.value)} />
          <ImagePickerRow picker={picker} label="新截图" />
          <div className="brief-actions">
            <span className="muted">保留原来的聊天和图片，加上这里的内容重写一版。</span>
            <button className="btn btn-ghost" disabled={busy} onClick={() => setRevising(false)}>取消</button>
            <button className="btn btn-primary" disabled={busy || (!feedback.trim() && !moreText.trim() && picker.images.length === 0)}
              onClick={async () => {
                const result = await onRevise(feedback, moreText, picker.images);
                if (result) {
                  setRevising(false);
                  setFeedback("");
                  setMoreText("");
                  picker.clear();
                }
              }}>
              {busy ? "AI 总监正在重写…" : "按意见重写"}
            </button>
          </div>
        </div>
      )}

      <div className="brief-actions">
        {locked ? (
          <>
            <span className="badge">已确认</span>
            <span className="muted">要改方案先取消确认。</span>
            <button className="btn btn-ghost" disabled={busy} onClick={onUnconfirm}>取消确认</button>
          </>
        ) : (
          <>
            {!revising && <button className="btn btn-ghost" disabled={busy} onClick={() => setRevising(true)}>按意见修改</button>}
            {dirty && <button className="btn btn-ghost" disabled={busy} onClick={() => setPlan(brief.plan)}>撤销改动</button>}
            {dirty && <button className="btn btn-gold" disabled={busy} onClick={() => onSave(plan)}>保存改动</button>}
            <button className="btn btn-primary" disabled={busy || dirty} title={dirty ? "请先保存改动" : undefined} onClick={onConfirm}>
              确认方案
            </button>
          </>
        )}
      </div>
    </div>
  );
}

function BriefList({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <h4>{title}</h4>
      {items.length ? <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">聊天里没有提到</p>}
    </div>
  );
}

function LevelRow({ label, value, disabled, onChange }: { label: string; value: MakeupLevel; disabled: boolean; onChange: (value: MakeupLevel) => void }) {
  return (
    <div className="makeup-options">
      <span className="makeup-role">{label}</span>
      <div className="shot-switch" role="group" aria-label={label}>
        {LEVELS.map(([level, text]) => (
          <button key={level} className={`shot-pill ${value === level ? "active" : ""}`} disabled={disabled || value === level} onClick={() => onChange(level)}>
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

function TextRow({ label, hint, value, locked, onChange }: { label: string; hint: string; value: string; locked: boolean; onChange: (value: string) => void }) {
  return (
    <label className="brief-text-row">
      <span>{label}<small className="muted"> · {hint}</small></span>
      <textarea className="input textarea" rows={2} value={value} disabled={locked} maxLength={200}
        placeholder="无" onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}

// V7.208: a proposal is designed and reviewed in the library; once approved it can be picked here like any other.
const libraryUrl = (kind: "outfit" | "room", styleId: string, request: string, briefId: string) =>
  `/library?${new URLSearchParams({ new: kind, style: styleId, request, brief: briefId })}`;

function Proposal({ title, text, locked, onDrop, designUrl }: {
  title: string; text: string; locked: boolean; onDrop: () => void; designUrl: string;
}) {
  return (
    <div className="brief-proposal">
      <strong>{title}</strong>
      <span className="badge">待审核</span>
      <p>{text}</p>
      <div className="brief-proposal-actions">
        <Link className="btn btn-ghost btn-sm" to={designUrl}>去设计</Link>
        {!locked && <button className="btn btn-ghost btn-sm" onClick={onDrop}>不做</button>}
      </div>
    </div>
  );
}
