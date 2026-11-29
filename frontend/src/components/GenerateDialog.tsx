import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, assetUrl, SHOT_LABEL, SHOT_SIZES, type FaceFixTarget, type ImageProvider, type ImageProviderId, type Look, type Model, type Role, type ShotSize, type StoredShotSize } from "../api";

interface GenerateRequest {
  title: string;
  message: ReactNode;
  /** Fixed number of tasks, or a list of choices (first default = `defaultCount`). */
  taskCount: number | { options: number[]; defaultCount: number };
  confirmText?: string;
  initialPrompt?: string;
  chooseProvider?: boolean;
  /** Ask for a target shot size; `current` (if any) cannot be chosen. */
  shotChoice?: { current: StoredShotSize | null };
  /** An edit with its own service and model in Settings (hand fix "face_fix", AI face fix "face", wash "wash"):
   * list that service's models and preselect that model instead of the default model. */
  stage?: "face_fix" | "face" | "wash" | "makeup" | "look" | "preview" | "photo";
  /** A styling candidate already identifies its single person. */
  faceTargetChoice?: boolean;
  /** AI face fix of one picture: the looks the user may pick as the reference instead of the picture's own. */
  referenceLooks?: Look[];
}

const STAGE_SETTING = {
  face_fix: "「修手模型」",
  face: "「AI 修脸模型」",
  wash: "「洗图模型」",
  makeup: "「化妆模型」",
  look: "「造型模型」",
  preview: "「样片模型」",
  photo: "「成片模型」",
} as const;

const FACE_FIX_OPTIONS: { value: FaceFixTarget; label: string }[] = [
  { value: "bride", label: "只修新娘" },
  { value: "groom", label: "只修新郎" },
  { value: "both", label: "两人都修" },
];

export interface GenerateChoice {
  model: string;
  provider?: ImageProviderId;
  count: number;
  prompt?: string;
  shot?: ShotSize;
  faceTarget?: FaceFixTarget;
  /** Looks picked as the face-fix reference; a role left out keeps the picture's own reference. */
  references?: Partial<Record<Role, string>>;
}

/**
 * Confirmation for any action that creates paid generation tasks (PRD 15.6).
 * Shows the task count and lets the user override the default model for this run.
 */
export function useGenerateDialog() {
  const [pending, setPending] = useState<{
    request: GenerateRequest;
    resolve: (choice: GenerateChoice | null) => void;
  } | null>(null);

  const ask = useCallback(
    (request: GenerateRequest) =>
      new Promise<GenerateChoice | null>((resolve) => setPending({ request, resolve })),
    [],
  );

  const close = (choice: GenerateChoice | null) => {
    pending?.resolve(choice);
    setPending(null);
  };

  const dialog = pending ? (
    <GenerateDialog request={pending.request} onConfirm={close} onCancel={() => close(null)} />
  ) : null;

  return { ask, dialog };
}

function GenerateDialog({
  request,
  onConfirm,
  onCancel,
}: {
  request: GenerateRequest;
  onConfirm: (choice: GenerateChoice) => void;
  onCancel: () => void;
}) {
  const countChoice = typeof request.taskCount === "number" ? null : request.taskCount;
  const [count, setCount] = useState(
    typeof request.taskCount === "number" ? request.taskCount : request.taskCount.defaultCount,
  );
  const [shot, setShot] = useState<ShotSize | undefined>(
    request.shotChoice ? SHOT_SIZES.find((s) => s !== request.shotChoice!.current) : undefined,
  );
  const [prompt, setPrompt] = useState(request.initialPrompt ?? "");
  const showPrompt = request.initialPrompt !== undefined;
  const [faceTarget, setFaceTarget] = useState<FaceFixTarget>("both");
  const [references, setReferences] = useState<Partial<Record<Role, string>>>({});
  const [models, setModels] = useState<Model[] | null>(null);
  const [model, setModel] = useState("");
  const [providers, setProviders] = useState<ImageProvider[]>([]);
  const [provider, setProvider] = useState<ImageProviderId | "">("");
  const [preferredModel, setPreferredModel] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api
      .settings()
      .then((settings) => {
        const stage = request.stage;
        setProviders(settings.image_providers);
        setProvider((stage && settings[`${stage}_provider`]) || settings.image_provider);
        setPreferredModel((stage && settings[`${stage}_model`]) || settings.default_model);
      })
      .catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    if (!provider) return;
    let active = true;
    setModels(null);
    setFailed(false);
    api.models(provider).then((list) => {
      if (!active) return;
      setModels(list);
      setModel(list.some((item) => item.id === preferredModel) ? preferredModel : (list[0]?.id ?? ""));
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [provider, preferredModel]);

  const selected = models?.find((m) => m.id === model);
  const service = providers.find((item) => item.id === provider)?.name ?? provider;

  return (
    <div className="backdrop" onClick={onCancel}>
      <div
        className={`card modal${showPrompt ? " modal-wide" : ""}`}
        onClick={(e) => e.stopPropagation()}
      >
        <h2>{request.title}</h2>
        <p>{request.message}</p>

        {showPrompt && (
          <label className="field">
            <span className="field-label">生成提示词</span>
            <textarea
              className="input textarea"
              rows={14}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              required
            />
            {!prompt.trim() && <span className="field-hint field-hint-error">提示词不能为空</span>}
          </label>
        )}

        {countChoice && (
          <div className="field">
            <span className="field-label">生成数量</span>
            <div className="count-options">
              {countChoice.options.map((n) => (
                <button
                  key={n}
                  type="button"
                  className={`count-option ${count === n ? "active" : ""}`}
                  onClick={() => setCount(n)}
                >
                  {n}
                </button>
              ))}
            </div>
          </div>
        )}

        {request.shotChoice && (
          <div className="field">
            <span className="field-label">目标景别</span>
            <div className="count-options">
              {SHOT_SIZES.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`count-option shot-option ${shot === s ? "active" : ""}`}
                  disabled={s === request.shotChoice!.current}
                  title={s === request.shotChoice!.current ? "当前景别" : undefined}
                  onClick={() => setShot(s)}
                >
                  {SHOT_LABEL[s]}
                </button>
              ))}
            </div>
          </div>
        )}

        {request.stage === "face" && request.faceTargetChoice !== false && (
          <div className="field" role="group" aria-label="修脸对象">
            <span className="field-label">修脸对象</span>
            <div className="count-options face-target-options">
              {FACE_FIX_OPTIONS.map(({ value, label }) => (
                <button
                  key={value}
                  type="button"
                  className={`count-option shot-option ${faceTarget === value ? "active" : ""}`}
                  aria-pressed={faceTarget === value}
                  onClick={() => setFaceTarget(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {request.stage === "face" && request.referenceLooks && (["bride", "groom"] as Role[])
          .filter((role) => faceTarget === "both" || faceTarget === role)
          .map((role) => {
            const seen = new Set<string>();
            const looks = request.referenceLooks!.filter((look) => {
              if (look.role !== role || look.status !== "ready" || !look.asset_id || seen.has(look.asset_id)) return false;
              seen.add(look.asset_id);
              return true;
            });
            if (looks.length === 0) return null;
            const label = role === "bride" ? "新娘" : "新郎";
            return (
              <div className="field" role="group" aria-label={`${label}参考造型图`} key={role}>
                <span className="field-label">{label}参考造型图</span>
                <div className="reference-look-options">
                  <button
                    type="button"
                    className={`count-option shot-option ${references[role] ? "" : "active"}`}
                    aria-pressed={!references[role]}
                    onClick={() => setReferences((prev) => ({ ...prev, [role]: undefined }))}
                  >
                    原参考图
                  </button>
                  {looks.map((look) => (
                    <button
                      key={look.id}
                      type="button"
                      className={`reference-look ${references[role] === look.asset_id ? "active" : ""}`}
                      aria-pressed={references[role] === look.asset_id}
                      title={`${look.hairstyle_name}${look.makeup_color_name ? ` · ${look.makeup_color_name}` : ""}`}
                      onClick={() => setReferences((prev) => ({ ...prev, [role]: look.asset_id! }))}
                    >
                      <img src={assetUrl(look.asset_id!)} alt={`${label}造型 ${look.candidate_number}`} />
                    </button>
                  ))}
                </div>
                <span className="field-hint">默认沿用这张照片生成时用的造型图；选其他造型图会让脸往它的五官和妆面靠。</span>
              </div>
            );
          })}

        <label className="field">
          {request.chooseProvider && (
            <>
              <span className="field-label">图像接口</span>
              <select className="input" value={provider} onChange={(event) => setProvider(event.target.value as ImageProviderId)}>
                {providers.map((item) => <option key={item.id} value={item.id} disabled={!item.available}>{item.name}</option>)}
              </select>
            </>
          )}
          <span className="field-label">本次使用的模型{service ? `（${service}）` : ""}</span>
          {failed ? (
            <span className="error-text">无法读取模型列表，请确认后端已启动</span>
          ) : (
            <select
              className="input"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              disabled={!models}
            >
              {models?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          )}
          {selected && <span className="field-hint">{selected.description}</span>}
        </label>

        <p className="field-hint">
          共创建 {count} 个{request.stage && request.stage !== "photo" && request.stage !== "preview" ? "修图" : "生成"}任务，会产生相应费用。
          {request.stage ? STAGE_SETTING[request.stage] : "默认模型"}可在「设置」中修改。
        </p>

        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onCancel}>
            取消
          </button>
          <button
            className="btn btn-primary"
            onClick={() =>
              onConfirm({
                model,
                provider: request.chooseProvider ? provider as ImageProviderId : undefined,
                count,
                prompt: showPrompt ? prompt : undefined,
                shot,
                faceTarget: request.stage === "face" ? faceTarget : undefined,
                references: request.stage === "face" && request.referenceLooks ? references : undefined,
              })
            }
            disabled={!model || (request.shotChoice !== undefined && !shot) || (showPrompt && !prompt.trim())}
            autoFocus
          >
            {request.confirmText ?? "开始生成"}
          </button>
        </div>
      </div>
    </div>
  );
}
