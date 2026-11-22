import { useEffect, useState } from "react";
import {
  api,
  ApiError,
  assetUrl,
  MAX_ACTION_LENGTH,
  ORIENTATION_LABEL,
  ORIENTATIONS,
  SHOT_LABEL,
  SHOT_SIZES,
  type Model,
  type Facing,
  type Moment,
  type MomentDraft,
  type ShootPurpose,
  type ShotSize,
  type Slot,
} from "../api";
import { StyleArtPanel } from "./StyleArtPanel";

const PHOTO_COUNTS = [4, 8, 12, 20];

const PURPOSES: { id: ShootPurpose; label: string; hint: string }[] = [
  { id: "album", label: "婚纱照", hint: "按这个风格的拍摄方向设计，动作、景别和视线都有变化。" },
  {
    id: "welcome",
    label: "迎宾照",
    hint: "立在婚礼门口展架上的照片：两人看镜头、笑着迎客，竖版，以全身为主，头顶留一点背景。服饰、场景和色调不变。",
  },
];

type Phase = "setup" | "writing" | "review" | "shooting";

/** V7.134: one action per non-empty line, in order. */
function parseActions(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Why these actions cannot be sent yet, or null; the backend checks the same. */
function actionsProblem(actions: string[], count: number): string | null {
  const long = actions.findIndex((action) => action.length > MAX_ACTION_LENGTH);
  if (long >= 0) return `第 ${long + 1} 个动作超过 ${MAX_ACTION_LENGTH} 个字，请写短一些。`;
  if (actions.length > count) return `写了 ${actions.length} 个动作，比生成数量 ${count} 张多，请删掉一些或把数量调大。`;
  return null;
}

/**
 * After sample approval, the AI director writes N moments (cheap text call), the user
 * reviews / swaps / edits them, and only then are the paid image tasks created.
 */
export function ShootPlanner({
  projectId,
  preview,
  shotCount,
  onClose,
  onShot,
}: {
  projectId: string;
  preview: Slot;
  shotCount: number;
  onClose: () => void;
  onShot: () => void;
}) {
  const [phase, setPhase] = useState<Phase>("setup");
  const [count, setCount] = useState(8);
  const [requestedLandscapeCount, setRequestedLandscapeCount] = useState(0);
  const [purpose, setPurpose] = useState<ShootPurpose>("album");
  const [actionsText, setActionsText] = useState("");
  // V7.187: 强制正脸, off by default; the director's own gaze rules give more variety.
  const [frontFaces, setFrontFaces] = useState(false);
  const [models, setModels] = useState<Model[] | null>(null);
  const [model, setModel] = useState("");
  const [draft, setDraft] = useState<MomentDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Index of the moment currently being rewritten (one at a time keeps it simple).
  const [rewriting, setRewriting] = useState<number | null>(null);

  useEffect(() => {
    // 2026-11-18: the photos' own service and model in Settings (成片模型), else the image service and default model.
    api
      .settings()
      .then(async (settings) => {
        const list = await api.models(settings.photo_provider || settings.image_provider);
        const preferred = settings.photo_model || settings.default_model;
        setModels(list);
        setModel(list.some((m) => m.id === preferred) ? preferred : (list[0]?.id ?? ""));
      })
      .catch(() => setError("无法读取模型列表，请确认后端已启动"));
  }, []);

  const message = (err: unknown) => (err instanceof ApiError ? err.message : "操作失败，请稍后重试");
  const actions = parseActions(actionsText);
  const actionsError = actionsProblem(actions, count);

  const write = async () => {
    setError(null);
    setPhase("writing");
    try {
      setDraft(await api.createDraft(
        projectId, preview.id, count, purpose, actions, purpose === "album" && frontFaces,
        purpose === "album" ? requestedLandscapeCount : 0,
      ));
      setPhase("review");
    } catch (err) {
      setError(message(err));
      setPhase("setup");
    }
  };

  const rewrite = async (index: number, change: { shot_size?: ShotSize; action?: string } = {}) => {
    if (!draft) return false;
    setError(null);
    setRewriting(index);
    try {
      setDraft(await api.rewriteMoment(draft.id, index, change));
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    } finally {
      setRewriting(null);
    }
  };

  const save = async (index: number, patch: Partial<Moment>) => {
    if (!draft) return false;
    setError(null);
    try {
      setDraft(await api.updateMoment(draft.id, index, patch));
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    }
  };

  const shoot = async () => {
    if (!draft) return;
    setError(null);
    setPhase("shooting");
    try {
      await api.createPhotoBatch(projectId, draft.id, model);
      onShot();
    } catch (err) {
      setError(message(err));
      setPhase("review");
    }
  };

  const selectedModel = models?.find((m) => m.id === model);
  const shots = draft ? SHOT_SIZES.map((s) => [s, draft.moments.filter((m) => m.shot_size === s).length] as const) : [];
  const landscapeCount = draft ? draft.moments.filter((m) => m.orientation === "landscape").length : 0;

  return (
    <div className="backdrop" onClick={phase === "writing" || phase === "shooting" ? undefined : onClose}>
      <div className="card modal planner" onClick={(e) => e.stopPropagation()}>
        <div className="planner-header">
          <div>
            <h2>用「{preview.style_name}」拍一组</h2>
            <p>
              {phase === "review"
                ? "AI 导演写好了这一组的拍摄瞬间。你可以换动作、改景别或画幅，也可以修改描述文字。确认方案后才开始生成图片。"
                : "先由 AI 导演按这个风格的场景设计每一张的动作和景别（只花很少的文字费用），你确认后再生成图片。"}
              {shotCount > 0 && phase !== "review" && ` 这个风格已经拍了 ${shotCount} 张，新的一组会避开已拍过的动作。`}
            </p>
          </div>
          {phase !== "writing" && phase !== "shooting" && (
            <button className="btn btn-ghost btn-sm" onClick={onClose}>
              关闭
            </button>
          )}
        </div>

        {error && <div className="notice notice-error">{error}</div>}

        {(phase === "setup" || phase === "writing") && (
          <>
            <div className="notice planner-sample">
              {preview.current_version && <img src={assetUrl(preview.current_version.asset_id)} alt={`${preview.style_name}：本组使用的样片`} />}
              <p>
                请确认这张样片的人物、服饰和整体效果。本组沿用它创建时的服饰与妆发选择。
                想更换服饰或妆发，请先关闭，回到工作台修改并重新试拍。
              </p>
            </div>
            <div className="field">
              <span className="field-label">这一组用的服饰场景参考图</span>
              <span className="field-hint">
                照片会照着这些图画衣服和场景（图里没有人），画错的地方照片也会跟着错。请先检查，不对就重新生成；还没生成的会在拍到这个区域时自动生成，也可以现在先生成看看。
              </span>
              <StyleArtPanel enabled slotId={preview.id} />
            </div>
            <div className="field">
              <span className="field-label">拍摄类型</span>
              <div className="count-options">
                {PURPOSES.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className={`count-option ${purpose === p.id ? "active" : ""}`}
                    onClick={() => setPurpose(p.id)}
                    disabled={phase === "writing"}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <span className="field-hint">{PURPOSES.find((p) => p.id === purpose)?.hint}</span>
            </div>
            {purpose === "album" && (
              <label className="glasses-toggle">
                <input type="checkbox" checked={frontFaces} disabled={phase === "writing"} onChange={(e) => setFrontFaces(e.target.checked)} />
                强制正脸
                <span className="muted">
                  看得清脸的照片两人都看镜头、不转头看对方，变化来自坐站高低、前后位置和动作；背影、剪影这类氛围照不受影响。适合只有正面照、想要更像本人的时候；不勾时导演会安排更多看对方、看捧花的瞬间。
                </span>
              </label>
            )}
            <div className="field">
              <span className="field-label">生成数量</span>
              <div className="count-options">
                {PHOTO_COUNTS.map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={`count-option ${count === n ? "active" : ""}`}
                    onClick={() => {
                      setCount(n);
                      setRequestedLandscapeCount((current) => Math.min(current, n));
                    }}
                    disabled={phase === "writing"}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
            {purpose === "album" && (
              <label className="field">
                <span className="field-label">横版张数</span>
                <select
                  className="input"
                  value={requestedLandscapeCount}
                  disabled={phase === "writing"}
                  onChange={(event) => setRequestedLandscapeCount(Number(event.target.value))}
                >
                  <option value={0}>0 张（全竖版）</option>
                  {Array.from({ length: count }, (_, index) => index + 1).map((n) => (
                    <option key={n} value={n}>{n} 张</option>
                  ))}
                </select>
                <span className="field-hint">本组：竖版 {count - requestedLandscapeCount} 张，横版 {requestedLandscapeCount} 张。AI 导演会挑适合横版的镜头，你也可以在确认方案时逐张调整。</span>
              </label>
            )}
            <label className="field">
              <span className="field-label">指定动作（可选）</span>
              <textarea
                className="input textarea"
                rows={4}
                value={actionsText}
                onChange={(e) => setActionsText(e.target.value)}
                disabled={phase === "writing"}
                placeholder={"每行写一个动作，例如：\n新郎公主抱新娘\n两人坐在台阶上，新娘靠在新郎肩上"}
              />
              {actionsError ? (
                <span className="field-hint field-hint-error">{actionsError}</span>
              ) : (
                <span className="field-hint">
                  {actions.length === 0
                    ? "AI 导演会按你写的动作各拍一张：动作照你写的，机位、构图和光线由导演补全。不写就全部由导演按风格设计。"
                    : actions.length === count
                      ? `${count} 张全部按你写的动作拍，机位、构图和光线由导演补全。`
                      : `前 ${actions.length} 张按你写的动作拍，其余 ${count - actions.length} 张由 AI 导演按风格设计。`}
                </span>
              )}
            </label>
            <ModelField models={models} model={model} onChange={setModel} disabled={phase === "writing"} hint={selectedModel?.description} />
            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={onClose} disabled={phase === "writing"}>
                取消
              </button>
              <button className="btn btn-primary" onClick={write} disabled={phase === "writing" || !model || actionsError !== null}>
                {phase === "writing" ? (
                  <>
                    <span className="spinner spinner-sm spinner-light" /> AI 导演正在设计 {count} 个瞬间…
                  </>
                ) : (
                  "让 AI 导演设计这一组"
                )}
              </button>
            </div>
          </>
        )}

        {(phase === "review" || phase === "shooting") && draft && (
          <>
            <div className="planner-summary">
              {draft.purpose === "welcome" && <span className="tag">迎宾照</span>}
              {shots
                .filter(([, n]) => n > 0)
                .map(([s, n]) => (
                  <span key={s} className="tag">
                    {SHOT_LABEL[s]} {n}
                  </span>
                ))}
              <span className="tag">
                竖版 {draft.moments.length - landscapeCount} · 横版 {landscapeCount}
              </span>
              {draft.director_model && <span className="muted">由 {draft.director_model} 设计</span>}
            </div>

            <div className="moment-list">
              {draft.moments.map((m, i) => (
                <MomentRow
                  key={`${draft.id}-${i}-${m.title}`}
                  index={i}
                  moment={m}
                  busy={rewriting === i}
                  locked={rewriting !== null || phase === "shooting"}
                  onRewrite={(shot) => rewrite(i, shot ? { shot_size: shot } : {})}
                  onRewriteAction={(action) => rewrite(i, { action })}
                  onSave={(patch) => save(i, patch)}
                />
              ))}
            </div>

            <ModelField models={models} model={model} onChange={setModel} disabled={phase === "shooting"} hint={selectedModel?.description} />

            <div className="modal-actions planner-actions">
              <span className="field-hint">
                将创建 {draft.moments.length} 个图片生成任务，会产生相应费用。
              </span>
              <button className="btn btn-ghost" onClick={onClose} disabled={phase === "shooting"}>
                取消
              </button>
              <button
                className="btn btn-primary"
                onClick={shoot}
                disabled={phase === "shooting" || rewriting !== null || !model}
              >
                {phase === "shooting" ? "正在提交…" : `开始拍摄 ${draft.moments.length} 张`}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function ModelField({
  models,
  model,
  onChange,
  disabled,
  hint,
}: {
  models: Model[] | null;
  model: string;
  onChange: (id: string) => void;
  disabled: boolean;
  hint?: string;
}) {
  return (
    <label className="field">
      <span className="field-label">图片模型</span>
      <select className="input" value={model} onChange={(e) => onChange(e.target.value)} disabled={!models || disabled}>
        {models?.map((m) => (
          <option key={m.id} value={m.id}>
            {m.name}
          </option>
        ))}
      </select>
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

function MomentRow({
  index,
  moment,
  busy,
  locked,
  onRewrite,
  onRewriteAction,
  onSave,
}: {
  index: number;
  moment: Moment;
  busy: boolean;
  locked: boolean;
  onRewrite: (shot?: ShotSize) => void;
  onRewriteAction: (action: string) => Promise<boolean>;
  onSave: (patch: Partial<Moment>) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(moment.title);
  const [text, setText] = useState(moment.text);
  // V7.134: rewriting this shot from the user's own action.
  const [acting, setActing] = useState(false);
  const [action, setAction] = useState(moment.requested_action ?? "");

  const commit = async () => {
    const ok = await onSave({ title: title.trim(), text: text.trim() });
    if (ok) setEditing(false);
  };

  const rewriteFromAction = async () => {
    const ok = await onRewriteAction(action.trim());
    if (ok) setActing(false);
  };

  return (
    <div className={`moment ${busy ? "moment-busy" : ""}`}>
      <div className="moment-index">{String(index + 1).padStart(2, "0")}</div>
      <div className="moment-body">
        {acting ? (
          <>
            <div className="moment-title">
              <h3>{moment.title}</h3>
              {busy && <span className="spinner spinner-sm" />}
            </div>
            <textarea
              className="input textarea"
              value={action}
              maxLength={MAX_ACTION_LENGTH}
              rows={2}
              autoFocus
              placeholder="写下这一张想要的动作，例如：新郎单膝跪地，把捧花递给新娘"
              onChange={(e) => setAction(e.target.value)}
              disabled={locked}
            />
            <span className="field-hint">
              AI 导演只重写这一张：动作照你写的，景别（{SHOT_LABEL[moment.shot_size]}）和画幅（{ORIENTATION_LABEL[moment.orientation]}）不变，机位、构图和光线由导演补全。
            </span>
            <div className="moment-actions">
              <button className="btn btn-sm btn-primary" onClick={rewriteFromAction} disabled={locked || !action.trim()}>
                {busy ? "AI 导演正在重写…" : "按这个动作重写"}
              </button>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => {
                  setAction(moment.requested_action ?? "");
                  setActing(false);
                }}
                disabled={locked}
              >
                取消
              </button>
            </div>
          </>
        ) : editing ? (
          <>
            <input className="input" value={title} maxLength={12} onChange={(e) => setTitle(e.target.value)} />
            <textarea className="input textarea" value={text} maxLength={480} rows={8} onChange={(e) => setText(e.target.value)} />
            <div className="moment-actions">
              <button className="btn btn-sm btn-primary" onClick={commit} disabled={!title.trim() || !text.trim()}>
                保存
              </button>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => {
                  setTitle(moment.title);
                  setText(moment.text);
                  setEditing(false);
                }}
              >
                取消
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="moment-title">
              <h3>{moment.title}</h3>
              {busy && <span className="spinner spinner-sm" />}
            </div>
            {moment.requested_action && <p className="moment-request">按你的动作：{moment.requested_action}</p>}
            <p className="moment-text">{moment.text}</p>
            <div className="moment-actions">
              <div className="shot-switch" role="group" aria-label="景别">
                {SHOT_SIZES.map((s) => (
                  <button
                    key={s}
                    className={`shot-pill ${moment.shot_size === s ? "active" : ""}`}
                    disabled={locked || moment.shot_size === s}
                    title={moment.shot_size === s ? "当前景别" : `保持动作，改成${SHOT_LABEL[s]}`}
                    onClick={() => onRewrite(s)}
                  >
                    {SHOT_LABEL[s]}
                  </button>
                ))}
              </div>
              <div className="shot-switch" role="group" aria-label="画幅">
                {ORIENTATIONS.map((o) => (
                  <button
                    key={o}
                    className={`shot-pill ${moment.orientation === o ? "active" : ""}`}
                    disabled={locked || moment.orientation === o}
                    title={moment.orientation === o ? "当前画幅" : `改成${ORIENTATION_LABEL[o]}，描述文字不变`}
                    onClick={() => onSave({ orientation: o })}
                  >
                    {ORIENTATION_LABEL[o]}
                  </button>
                ))}
              </div>
              <FacingSelector label="新娘" value={moment.bride_facing} disabled={locked} onChange={(bride_facing) => onSave({ bride_facing })} />
              <FacingSelector label="新郎" value={moment.groom_facing} disabled={locked} onChange={(groom_facing) => onSave({ groom_facing })} />
              <span className="selection-spacer" />
              <button className="btn btn-sm btn-ghost" onClick={() => onRewrite()} disabled={locked}>
                换一个
              </button>
              <button className="btn btn-sm btn-ghost" onClick={() => setActing(true)} disabled={locked}>
                按我的动作重写
              </button>
              <button className="btn btn-sm btn-ghost" onClick={() => setEditing(true)} disabled={locked}>
                修改
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function FacingSelector({ label, value, disabled, onChange }: {
  label: string;
  value: Facing;
  disabled: boolean;
  onChange: (facing: Facing) => void;
}) {
  const options: [Facing, string][] = [["front", "正面"], ["left", "左"], ["right", "右"], ["left_full", "左·正侧"], ["right_full", "右·正侧"]];
  return (
    <div className="shot-switch" role="group" aria-label={`${label}面部朝向`} title="只决定传哪张参考照，不改动镜头描述">
      <span className="facing-label">{label}：</span>
      {options.map(([facing, text]) => (
        <button key={facing} className={`shot-pill ${value === facing ? "active" : ""}`} disabled={disabled || value === facing}
          title="只决定传哪张参考照，不改动镜头描述" onClick={() => onChange(facing)}>{text}</button>
      ))}
    </div>
  );
}
