import { useEffect, useState } from "react";
import {
  api,
  type FaceFixMethod,
  type BatchReferenceMode,
  type Health,
  type ImageProvider,
  type ImageProviderId,
  type Model,
  type GptQuality,
  type PortraitRatio,
  type Settings,
  type StageChoice,
  type StageKind,
} from "../api";
import { EmptyState, useToast } from "../components/feedback";
import { useFaceScoreDisplay } from "../components/FaceScore";

// V7.29: each person on their own.
const FACE_FIX_METHODS: [FaceFixMethod, string][] = [
  ["ai", "AI 修脸"],
  ["facefusion", "FaceFusion 换脸"],
  ["off", "不修"],
];
const methodName = (method: FaceFixMethod) => FACE_FIX_METHODS.find(([value]) => value === method)?.[1] ?? method;

type PromptLanguageKey = "photo_prompt_language" | "style_art_prompt_language" | "styling_prompt_language";
const PROMPT_LANGUAGE_FIELDS: { key: PromptLanguageKey; label: string; hint: string }[] = [
  { key: "photo_prompt_language", label: "样片与成片提示词语言", hint: "适用于新拍摄和重新生成的样片、成片。" },
  { key: "style_art_prompt_language", label: "服饰场景参考图提示词语言", hint: "适用于服饰素材、空场景和合成。可在拍摄方案里重新生成参考图。" },
  { key: "styling_prompt_language", label: "造型提示词语言", hint: "妆容、新郎修脸照、正面换发型和侧面造型使用同一种语言。" },
];

// 2026-11-13: every step that makes or edits pictures can use its own service and model; "" in a select follows the
// image service or the default model. The backend drops a model the newly chosen service does not offer.
const STAGES: { kind: StageKind; label: string; hint: string }[] = [
  // 2026-11-18: previews and photos too, so switching the image service does not move them.
  { kind: "preview", label: "样片模型", hint: "每个风格的样片（试拍）都用它；样片的重新生成、换姿势、换景别也用它。" },
  { kind: "photo", label: "成片模型", hint: "按导演方案拍组的成片都用它；成片的重新生成、换姿势、换景别也用它。" },
  { kind: "makeup", label: "妆容模型", hint: "新娘每个风格的妆容和新郎的修脸照都用它。" },
  { kind: "look", label: "造型模型", hint: "发型造型，以及拍摄时按需生成的侧面造型都用它。" },
  { kind: "style_art", label: "服饰场景素材模型", hint: "缺少服饰图或场景图时，用这个模型生成素材。" },
  { kind: "style_art_combine", label: "服饰场景合成模型", hint: "所有场景（含预设站位）都按此设置合成参考图。更换服务或模型后，已有参考图可在拍摄方案里手动重新生成。" },
  { kind: "face", label: "AI 修脸模型", hint: "生成后的自动 AI 修脸、照片菜单和风格与造型页的「AI 修脸」都用它。" },
  { kind: "face_fix", label: "修手模型", hint: "照片菜单里单独的「修手」用它。" },
  { kind: "wash", label: "洗图模型", hint: "照片菜单里的「洗图（4K）」用它，按 4K 输出；火山方舟 Seedream 最高 2K，不能用来洗图。" },
  { kind: "regional", label: "局部编辑默认模型", hint: "打开局部编辑时预选它，弹窗里仍可临时换；只列出能做局部编辑的模型。" },
];
const PROVIDER_IDS: ImageProviderId[] = ["88api", "pptoken", "ark"];
const GPT_QUALITIES: GptQuality[] = ["medium", "high", "xhigh", "max"];
const IMAGE_RESOLUTIONS = ["2K", "4K"] as const;

const stagesOf = (settings: Settings) =>
  Object.fromEntries(
    STAGES.map(({ kind }) => [
      kind,
      { model: settings[`${kind}_model` as `${StageKind}_model`], provider: settings[`${kind}_provider` as `${StageKind}_provider`] },
    ]),
  ) as Record<StageKind, StageChoice>;

export function SettingsPage() {
  const toast = useToast();
  const { model: faceScoreModel, setModel: setFaceScoreModel } = useFaceScoreDisplay();
  const [health, setHealth] = useState<Health | null>(null);
  const [models, setModels] = useState<Model[] | null>(null);
  const [defaultModel, setDefaultModel] = useState("");
  const [provider, setProvider] = useState<ImageProviderId>("88api");
  const [providers, setProviders] = useState<ImageProvider[]>([]);
  const [referenceMode, setReferenceMode] = useState<BatchReferenceMode>("prompt_only");
  const [styleArtMode, setStyleArtMode] = useState<"on" | "off">("on");
  const [portraitRatio, setPortraitRatio] = useState<PortraitRatio>("3:4");
  const [gptQuality, setGptQuality] = useState<GptQuality>("xhigh");
  const [imageResolutions, setImageResolutions] = useState<Record<"preview" | "photo", "2K" | "4K">>({ preview: "2K", photo: "2K" });
  const [promptLanguages, setPromptLanguages] = useState<Pick<Settings, PromptLanguageKey>>({
    photo_prompt_language: "zh", style_art_prompt_language: "zh", styling_prompt_language: "en",
  });
  const [autoFaceFix, setAutoFaceFix] = useState<Record<"bride" | "groom", FaceFixMethod>>({ bride: "ai", groom: "facefusion" });
  // Each step's own service and model (V7.27, 2026-11-13); null follows `provider` / the default model.
  const [stages, setStages] = useState<Partial<Record<StageKind, StageChoice>>>({});
  const [modelsByProvider, setModelsByProvider] = useState<Partial<Record<ImageProviderId, Model[]>>>({});
  // The models each service offers for regional edits, for the regional edit's own choice.
  const [regionalByProvider, setRegionalByProvider] = useState<Partial<Record<ImageProviderId, Model[]>>>({});
  const [directorModel, setDirectorModel] = useState("");
  const [directorProvider, setDirectorProvider] = useState<ImageProviderId>("88api");
  const [directorProviders, setDirectorProviders] = useState<ImageProvider[]>([]);
  const [savedDirector, setSavedDirector] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [proofDir, setProofDir] = useState("");
  const [savedProofDir, setSavedProofDir] = useState<string | null>(null);
  const [proofWatermark, setProofWatermark] = useState("");
  const [savedProofWatermark, setSavedProofWatermark] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.health(),
      api.models(),
      api.settings(),
      Promise.all(PROVIDER_IDS.map((id) => api.models(id))),
      Promise.all(PROVIDER_IDS.map((id) => api.regionalEditModels(id))),
    ])
      .then(([h, list, settings, lists, regionalLists]) => {
        setModelsByProvider(Object.fromEntries(PROVIDER_IDS.map((id, index) => [id, lists[index]])));
        setRegionalByProvider(Object.fromEntries(PROVIDER_IDS.map((id, index) => [id, regionalLists[index]])));
        setStages(stagesOf(settings));
        setHealth(h);
        setModels(list);
        setDefaultModel(settings.default_model);
        setProvider(settings.image_provider);
        setProviders(settings.image_providers);
        setReferenceMode(settings.batch_reference_mode);
        setStyleArtMode(settings.style_art_mode);
        setProofDir(settings.proof_dir ?? "");
        setSavedProofDir(settings.proof_dir);
        setProofWatermark(settings.proof_watermark ?? "");
        setSavedProofWatermark(settings.proof_watermark);
        setPortraitRatio(settings.portrait_ratio);
        setGptQuality(settings.gpt_quality);
        setImageResolutions({ preview: settings.preview_resolution, photo: settings.photo_resolution });
        setFaceScoreModel(settings.face_score_model);
        setPromptLanguages(settings);
        setAutoFaceFix({ bride: settings.auto_face_fix_bride, groom: settings.auto_face_fix_groom });
        setDirectorModel(settings.director_model ?? "");
        setDirectorProvider(settings.director_provider);
        setDirectorProviders(settings.director_providers);
        setSavedDirector(settings.director_model);
      })
      .catch(() => setFailed(true));
  }, []);

  const changeModel = async (id: string) => {
    const previous = defaultModel;
    setDefaultModel(id);
    setSaving(true);
    try {
      const saved = await api.updateSettings({ default_model: id });
      setDefaultModel(saved.default_model);
      setHealth((h) => (h ? { ...h, model: saved.default_model } : h));
      toast.info("默认模型已更新，新建的任务将使用它");
    } catch (err) {
      setDefaultModel(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  // V7.11: switching the service also lists its models; the backend keeps a default model it offers.
  const changeProvider = async (id: ImageProviderId) => {
    setSaving(true);
    try {
      const saved = await api.updateSettings({ image_provider: id });
      setProvider(saved.image_provider);
      setModels(await api.models());
      if (saved.default_model !== defaultModel) {
        toast.info(`已切换到 ${providers.find((item) => item.id === id)?.name}，默认模型改为它提供的 ${saved.default_model}`);
      } else {
        toast.info(`已切换到 ${providers.find((item) => item.id === id)?.name}，新建的任务将发给它`);
      }
      const next = stagesOf(saved);
      for (const { kind, label } of STAGES) {
        if (stages[kind]?.model && next[kind].model === null) {
          toast.info(`新服务不提供原来的${label}，改为跟随默认模型`);
        }
      }
      setDefaultModel(saved.default_model);
      setStages(next);
      setHealth((h) => (h ? { ...h, model: saved.default_model } : h));
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  // V7.27, 2026-11-13: the service or the model of one step.
  const changeStage = async (kind: StageKind, label: string, patch: Partial<Settings>) => {
    const providerKey = `${kind}_provider` as `${StageKind}_provider`;
    setSaving(true);
    try {
      const saved = await api.updateSettings(patch);
      const before = stages[kind]?.model;
      const next = stagesOf(saved);
      const after = next[kind].model;
      setStages(next);
      const isCombine = kind === "style_art_combine";
      const defaultProvider = (isCombine ? next.style_art.provider : null) ?? saved.image_provider;
      const service = providers.find((item) => item.id === (next[kind].provider ?? defaultProvider))?.name;
      const providerLabel = isCombine ? "素材服务" : "生图服务";
      const modelLabel = isCombine ? "合成模型的跟随设置" : "默认模型";
      if (providerKey in patch) {
        toast.info(
          `${label}改为${patch[providerKey] ? `使用 ${service}` : `跟随${providerLabel}（${service}）`}` +
            (before && after === null ? "，原模型在此服务不可用，已清除单独指定的模型" : ""),
        );
      } else {
        const name = allModels.find((m) => m?.id === after)?.name ?? after;
        toast.info(after ? `${label}改为 ${name}` : `已恢复${modelLabel}`);
      }
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changeReferenceMode = async (mode: BatchReferenceMode) => {
    const previous = referenceMode;
    setReferenceMode(mode);
    setSaving(true);
    try {
      const saved = await api.updateSettings({ batch_reference_mode: mode });
      setReferenceMode(saved.batch_reference_mode);
      toast.info("拍组参考方式已更新，之后新拍的组将使用它");
    } catch (err) {
      setReferenceMode(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const saveProofDir = async () => {
    setSaving(true);
    try {
      const saved = await api.updateSettings({ proof_dir: proofDir.trim() });
      setProofDir(saved.proof_dir ?? "");
      setSavedProofDir(saved.proof_dir);
      toast.info(saved.proof_dir ? `选片会导出到 ${saved.proof_dir}` : "已清除选片文件夹");
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const saveProofWatermark = async () => {
    setSaving(true);
    try {
      const saved = await api.updateSettings({ proof_watermark: proofWatermark.trim() });
      setProofWatermark(saved.proof_watermark ?? "");
      setSavedProofWatermark(saved.proof_watermark);
      toast.info(saved.proof_watermark ? `水印文字已保存：${saved.proof_watermark}` : "已清除水印文字");
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changeAutoFaceFix = async (role: "bride" | "groom", method: FaceFixMethod) => {
    const previous = autoFaceFix;
    setAutoFaceFix({ ...autoFaceFix, [role]: method });
    setSaving(true);
    try {
      const saved = await api.updateSettings({ [`auto_face_fix_${role}`]: method });
      setAutoFaceFix({ bride: saved.auto_face_fix_bride, groom: saved.auto_face_fix_groom });
      toast.info(
        `之后生成的照片：新娘${methodName(saved.auto_face_fix_bride)}，新郎${methodName(saved.auto_face_fix_groom)}`,
      );
    } catch (err) {
      setAutoFaceFix(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changeGptQuality = async (quality: GptQuality) => {
    const previous = gptQuality;
    setGptQuality(quality);
    setSaving(true);
    try {
      const saved = await api.updateSettings({ gpt_quality: quality });
      setGptQuality(saved.gpt_quality);
      toast.info(`GPT 画质已改为 ${saved.gpt_quality}，之后新建的任务将使用它`);
    } catch (err) {
      setGptQuality(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changeImageResolution = async (kind: "preview" | "photo", resolution: "2K" | "4K") => {
    const previous = imageResolutions[kind];
    setImageResolutions((current) => ({ ...current, [kind]: resolution }));
    setSaving(true);
    try {
      const saved = await api.updateSettings({ [`${kind}_resolution`]: resolution });
      setImageResolutions({ preview: saved.preview_resolution, photo: saved.photo_resolution });
      toast.info(`${kind === "preview" ? "样片" : "成片"}分辨率已设为 ${resolution}，只影响之后新建的任务`);
    } catch (err) {
      setImageResolutions((current) => ({ ...current, [kind]: previous }));
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changeFaceScoreModel = async (model: "arcface" | "lvface") => {
    const previous = faceScoreModel;
    setFaceScoreModel(model);
    setSaving(true);
    try {
      const saved = await api.updateSettings({ face_score_model: model });
      setFaceScoreModel(saved.face_score_model);
      toast.info(`相似度分数现在显示 ${saved.face_score_model === "arcface" ? "ArcFace" : "LVFace"}`);
    } catch (err) {
      setFaceScoreModel(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changePromptLanguage = async (key: PromptLanguageKey, language: Settings[PromptLanguageKey]) => {
    setSaving(true);
    try {
      const saved = await api.updateSettings({ [key]: language });
      setPromptLanguages(saved);
      toast.info("提示词语言已保存");
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const changePortraitRatio = async (ratio: PortraitRatio) => {
    const previous = portraitRatio;
    setPortraitRatio(ratio);
    setSaving(true);
    try {
      const saved = await api.updateSettings({ portrait_ratio: ratio });
      setPortraitRatio(saved.portrait_ratio);
      toast.info("画幅比例已更新，之后新生成的照片将使用它");
    } catch (err) {
      setPortraitRatio(previous);
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  // Each service remembers its own model, so switching also brings that model back.
  const changeDirectorProvider = async (id: ImageProviderId) => {
    setSaving(true);
    try {
      const saved = await api.updateSettings({ director_provider: id });
      setDirectorProvider(saved.director_provider);
      setSavedDirector(saved.director_model);
      setDirectorModel(saved.director_model ?? "");
      toast.info(`AI 导演已切换到 ${directorProviders.find((item) => item.id === id)?.name}`);
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const saveDirector = async () => {
    const value = directorModel.trim();
    setSaving(true);
    try {
      const saved = await api.updateSettings({ director_model: value || null });
      setSavedDirector(saved.director_model);
      setDirectorModel(saved.director_model ?? "");
      toast.info(saved.director_model ? `AI 导演将使用 ${saved.director_model}` : "已清除 AI 导演模型");
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  const selected = models?.find((m) => m.id === defaultModel);
  const allModels = Object.values(modelsByProvider).flat();
  const providerName = (id: ImageProviderId) => providers.find((item) => item.id === id)?.name ?? id;
  const defaultFor = (list: Model[]) => list.find((model) => model.id === defaultModel) ?? list[0];
  const artSourceProvider = stages.style_art?.provider ?? provider;
  const artSourceModels = modelsByProvider[artSourceProvider] ?? [];
  const artSourceModel = artSourceModels.find((model) => model.id === stages.style_art?.model) ?? defaultFor(artSourceModels);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>设置</h1>
          <p>默认模型修改后立即生效，只影响之后新建的任务。</p>
        </div>
      </div>

      <div
        className="card"
        style={{
          padding: 24,
          display: "flex",
          flexDirection: "column",
          gap: 8,
        }}
      >
        <h3>本地服务</h3>
        {failed ? (
          <span className="error-text">无法连接本地服务，请确认后端已启动</span>
        ) : !health ? (
          <span className="muted">检测中…</span>
        ) : health.generator === "mock" ? (
          <>
            <span className="muted">运行中 · 生图方式：模拟生成（不调用模型，原样返回参考照片）</span>
            <div className="notice">
              要使用真实模型，请按 backend/README.md 创建 backend/config.local.json 并填写 API Key，然后重启后端。
            </div>
          </>
        ) : (
          <span className="muted">运行中 · 生图服务：{health.generator}</span>
        )}
      </div>

      {health && (
        <div
          className="card"
          style={{
            padding: 24,
            display: "flex",
            flexDirection: "column",
            gap: 8,
          }}
        >
          <h3>修脸（AI 修脸 / FaceFusion 换脸）</h3>
          <p className="field-hint">
            用两人的造型照修正照片里的脸，构图、服装和光线不变；原图保留在历史版本中，可随时「对比原图」或恢复原图。
          </p>
          <div className="field">
            <span className="field-label">生成后自动修脸</span>
            {(["bride", "groom"] as const).map((role) => (
              <div key={role} className="face-fix-row">
                <span className="face-fix-role">{role === "bride" ? "新娘" : "新郎"}</span>
                <div className="shot-switch" role="group" aria-label={`${role === "bride" ? "新娘" : "新郎"}生成后自动修脸`}>
                  {FACE_FIX_METHODS.map(([value, label]) => (
                    <button
                      key={value}
                      className={`shot-pill ${autoFaceFix[role] === value ? "active" : ""}`}
                      disabled={saving || autoFaceFix[role] === value}
                      onClick={() => changeAutoFaceFix(role, value)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            ))}
            <span className="field-hint">
              每张照片由 AI 导演匹配一次人脸。选择 AI 修脸的新人各做一次 1K 局部修图，按「AI 修脸」的模型计费。之后由 FaceFusion 处理选择换脸的新人，这一步在本地运行。默认新娘用 AI 修脸，新郎用 FaceFusion。
            </span>
          </div>
          <span className="field-label">FaceFusion 换脸</span>
          {health.face_swap.available ? (
            <>
              <span className="muted">
                可用 ·{" "}
                {health.face_swap.mode === "mock"
                  ? "模拟换脸（原样复制图片，用于测试）"
                  : "FaceFusion · 正脸 hyperswap_1c_256 · 侧脸 hyperswap_1b_256 · 像素提升 512 · 遮罩 box + occlusion · 强度：相册 0.5，样片 1.0"}
              </span>
            </>
          ) : (
            <>
              <span className="error-text">不可用：{health.face_swap.reason}</span>
              <span className="field-hint">
                在 backend/config.local.json 中填写 "facefusion_dir"（FaceFusion 安装目录），然后重启后端。
              </span>
            </>
          )}
        </div>
      )}

      {models && (
        <div
          className="card"
          style={{
            padding: 24,
            display: "flex",
            flexDirection: "column",
            gap: 14,
          }}
        >
          <h3>模型</h3>
          <label className="field" style={{ maxWidth: 420 }}>
            <span className="field-label">生图服务</span>
            <select
              className="input"
              value={provider}
              disabled={saving}
              onChange={(e) => changeProvider(e.target.value as ImageProviderId)}
            >
              {providers.map((item) => (
                <option key={item.id} value={item.id} disabled={!item.available}>
                  {item.name}
                  {item.available ? "" : "（未配置）"}
                </option>
              ))}
            </select>
            {providers
              .filter((item) => !item.available && item.reason)
              .map((item) => (
                <span key={item.id} className="field-hint">
                  {item.name}：{item.reason}
                </span>
              ))}
            <span className="field-hint">
              下面设为「跟随生图服务」的步骤都发给这个服务；单独选了服务的步骤不受影响。AI 导演写分镜仍用 88API。切换前已经在排队的任务，若用的模型只有另一个服务提供，仍发给那个服务。
            </span>
          </label>
          <label className="field" style={{ maxWidth: 420 }}>
            <span className="field-label">默认模型</span>
            <select
              className="input"
              value={defaultModel}
              disabled={saving}
              onChange={(e) => changeModel(e.target.value)}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
            {selected && <span className="field-hint">{selected.description}</span>}
          </label>
          <label className="field" style={{ maxWidth: 420 }}>
            <span className="field-label">GPT 画质</span>
            <select
              className="input"
              value={gptQuality}
              disabled={saving}
              onChange={(e) => changeGptQuality(e.target.value as GptQuality)}
            >
              {GPT_QUALITIES.map((quality) => (
                <option key={quality} value={quality}>
                  {quality}
                  {quality === "xhigh" ? "（默认）" : ""}
                </option>
              ))}
            </select>
            <span className="field-hint">
              所有 GPT 模型的生成都用这一档，两个服务相同；Gemini 和 Seedream 没有档位，不受影响，局部标记编辑固定用 medium。新建的任务会记下当时的档位，已在排队的任务不受之后的修改影响。88API 文档只给 az 系列列了 xhigh 以上的档位，选 max 时发往 88API 的 GPT 请求可能被拒绝。
            </span>
          </label>
          {(["preview", "photo"] as const).map((kind) => (
            <label key={`${kind}-resolution`} className="field" style={{ maxWidth: 420 }}>
              <span className="field-label">{kind === "preview" ? "样片分辨率" : "成片分辨率"}</span>
              <select
                className="input"
                value={imageResolutions[kind]}
                disabled={saving}
                onChange={(event) => changeImageResolution(kind, event.target.value as "2K" | "4K")}
              >
                {IMAGE_RESOLUTIONS.map((resolution) => <option key={resolution} value={resolution}>{resolution}</option>)}
              </select>
              <span className="field-hint">
                只影响之后新建的{kind === "preview" ? "样片" : "成片"}任务；已排队任务不变。火山方舟 Seedream 最高支持 2K，选择 4K 时请为此阶段使用其他生图服务。
              </span>
            </label>
          ))}
          <label className="field" style={{ maxWidth: 420 }}>
            <span className="field-label">相似度分数模型</span>
            <select
              className="input"
              value={faceScoreModel}
              disabled={saving}
              onChange={(event) => changeFaceScoreModel(event.target.value as "arcface" | "lvface")}
            >
              <option value="arcface">ArcFace</option>
              <option value="lvface">LVFace</option>
            </select>
            <span className="field-hint">所有页面只显示所选模型的分数；两套分数仍都会保存，切换不需要重新计算，也不改变自动选造型逻辑。</span>
          </label>
          {PROMPT_LANGUAGE_FIELDS.map(({ key, label, hint }) => (
            <label key={key} className="field" style={{ maxWidth: 420 }}>
              <span className="field-label">{label}</span>
              <select
                className="input"
                value={promptLanguages[key]}
                disabled={saving}
                onChange={(event) => changePromptLanguage(key, event.target.value as Settings[PromptLanguageKey])}
              >
                <option value="zh">中文</option>
                <option value="en">English（英文）</option>
              </select>
              <span className="field-hint">{hint}</span>
            </label>
          ))}
          {STAGES.map(({ kind, label, hint }) => {
            const choice = stages[kind] ?? { model: null, provider: null };
            const isCombine = kind === "style_art_combine";
            const inheritedProvider = isCombine ? artSourceProvider : provider;
            const service = choice.provider ?? inheritedProvider;
            const list = (kind === "regional" ? regionalByProvider : modelsByProvider)[service] ?? [];
            const inheritedModel = isCombine ? list.find((model) => model.id === artSourceModel?.id) : undefined;
            const chosen = allModels.find((m) => m?.id === choice.model);
            return (
              <div key={kind} className="field" style={{ maxWidth: 420 }}>
                <span className="field-label">{label}</span>
                <div className="edit-choice">
                  <select
                    className="input"
                    aria-label={`${label}的生图服务`}
                    value={choice.provider ?? ""}
                    disabled={saving}
                    onChange={(e) =>
                      changeStage(kind, label, { [`${kind}_provider`]: (e.target.value || null) as ImageProviderId | null })
                    }
                  >
                    <option value="">跟随{isCombine ? "素材服务" : "生图服务"}（{providerName(inheritedProvider)}）</option>
                    {providers.map((item) => (
                      <option key={item.id} value={item.id} disabled={!item.available} title={item.reason ?? undefined}>
                        {item.name}
                        {item.available ? "" : "（不可用）"}
                      </option>
                    ))}
                  </select>
                  <select
                    className="input"
                    aria-label={`${label}的模型`}
                    value={choice.model ?? ""}
                    disabled={saving}
                    onChange={(e) => changeStage(kind, label, { [`${kind}_model`]: e.target.value || null })}
                  >
                    <option value="">
                      {inheritedModel ? `跟随素材模型（${inheritedModel.name}）` : `跟随默认模型（${defaultFor(list)?.name ?? defaultModel}）`}
                    </option>
                    {list.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>
                </div>
                <span className="field-hint">
                  {chosen ? `${chosen.description}。` : ""}
                  {hint}
                </span>
              </div>
            );
          })}
          <span className="field-hint">生成样片或拍组时，也可以在确认弹窗里为这一次临时换用其他模型。</span>
        </div>
      )}

      {models && (
        <div
          className="card"
          style={{
            padding: 24,
            display: "flex",
            flexDirection: "column",
            gap: 14,
          }}
        >
          <h3>AI 导演</h3>
          <p className="field-hint">
            拍组和换动作、换景别时，由这个文字模型设计每张照片的镜头：机位、构图、光线和动作瞬间。只发送风格和场景文字，不发送照片。
          </p>
          <div className="field">
            <span className="field-label">文字模型服务（使用单独的密钥，和生图服务互不影响）</span>
            <div className="shot-switch" role="group" aria-label="AI 导演的文字模型服务">
              {directorProviders.map((item) => (
                <button
                  key={item.id}
                  className={`shot-pill ${directorProvider === item.id ? "active" : ""}`}
                  disabled={saving || directorProvider === item.id || !item.available}
                  title={item.reason ?? undefined}
                  onClick={() => changeDirectorProvider(item.id)}
                >
                  {item.name}
                </button>
              ))}
            </div>
            {directorProviders
              .filter((item) => item.reason)
              .map((item) => (
                <span key={item.id} className="field-hint">
                  {item.reason}
                </span>
              ))}
          </div>
          <div style={{ display: "flex", gap: 8, maxWidth: 520 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder={directorProvider === "pptoken" ? "PPTOKEN 上的文字模型名称，例如 gpt-6.1-sol" : "88API 上的文字模型名称，例如 gpt-6.1-sol"}
              value={directorModel}
              disabled={saving}
              onChange={(e) => setDirectorModel(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && saveDirector()}
            />
            <button
              className="btn btn-primary"
              onClick={saveDirector}
              disabled={saving || directorModel.trim() === (savedDirector ?? "")}
            >
              保存
            </button>
          </div>
          {health?.generator === "mock" ? (
            <span className="field-hint">当前是模拟生图模式，使用模拟导演，不调用文字模型。</span>
          ) : (
            !savedDirector && <span className="error-text">尚未设置：拍组前请先填写 AI 导演模型。</span>
          )}
        </div>
      )}

      {models && (
        <div
          className="card"
          style={{
            padding: 24,
            display: "flex",
            flexDirection: "column",
            gap: 14,
          }}
        >
          <h3>拍组参考方式</h3>
          <div className="radio-group">
            <label className={`radio-card ${referenceMode === "prompt_only" ? "active" : ""}`}>
              <input
                type="radio"
                name="reference-mode"
                checked={referenceMode === "prompt_only"}
                disabled={saving}
                onChange={() => changeReferenceMode("prompt_only")}
              />
              <span className="field-label">只用两人照片（推荐）</span>
              <span className="field-hint">
                风格靠文字描述。样片里的人脸本身是模型的近似，不传给模型，成片更容易像本人；AI
                导演可以为每张选不同的场景，整组更有变化；但同一组内服装、场景细节可能略有差异。
              </span>
            </label>
            <label className={`radio-card ${referenceMode === "with_preview" ? "active" : ""}`}>
              <input
                type="radio"
                name="reference-mode"
                checked={referenceMode === "with_preview"}
                disabled={saving}
                onChange={() => changeReferenceMode("with_preview")}
              />
              <span className="field-label">两人照片 + 样片</span>
              <span className="field-hint">
                把样片作为第三张参考图，风格更统一，所有照片都在样片的场景里拍；但模型可能参考样片里的脸而偏离本人长相，也可能照搬样片构图。
              </span>
            </label>
          </div>
          <span className="field-hint">
            只影响之后新拍的组；已经创建的任务保持不变。哪种更好，建议用同一风格各拍一组对比。
            {styleArtMode === "on" && "开启「服饰场景参考图」时不再发送样片，服饰和场景由参考图统一。"}
          </span>
        </div>
      )}

      {models && (
        <div
          className="card"
          style={{
            padding: 24,
            display: "flex",
            flexDirection: "column",
            gap: 14,
          }}
        >
          <h3>画幅比例</h3>
          <div className="radio-group">
            {(
              [
                ["3:4", "竖版 3:4 · 横版 4:3（推荐）", "相册内页、冲印和摆台最常用。"],
                ["2:3", "竖版 2:3 · 横版 3:2", "和相机原片一致的经典比例，竖版更修长。"],
                ["9:16", "竖版 9:16 · 横版 16:9", "适合手机壁纸、朋友圈和短视频封面，冲印时裁切较多。"],
              ] as const
            ).map(([ratio, label, hint]) => (
              <label key={ratio} className={`radio-card ${portraitRatio === ratio ? "active" : ""}`}>
                <input
                  type="radio"
                  name="portrait-ratio"
                  checked={portraitRatio === ratio}
                  disabled={saving}
                  onChange={() => changePortraitRatio(ratio)}
                />
                <span className="field-label">{label}</span>
                <span className="field-hint">{hint}</span>
              </label>
            ))}
          </div>
          <span className="field-hint">
            样片固定为竖版。拍组时 AI
            导演会为每张决定横竖：以竖版为主，交代环境的远景用横版；也可以在方案预览中逐张切换。只影响之后新生成的照片。
          </span>
        </div>
      )}

      {models && (
        <div className="card" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 14 }}>
          <h3>选片文件夹</h3>
          <span className="field-hint">
            相册里点「导出选片」，勾选要给客人看的照片（有瑕疵的不勾），再选尺寸（缩小到长边 1600 像素或原图）、是否在左下角印编号、是否加水印。相册选片按「项目名 / 风格名 / 编号」存放，收藏夹选片按「项目名 / 收藏夹名 / 编号」存放。编号在整个项目里唯一。填百度网盘客户端自动上传的文件夹，客人在网盘里看图后发编号给你，再到相册「多选 → 按编号选」。
          </span>
          <form
            style={{ display: "flex", gap: 8 }}
            onSubmit={(e) => {
              e.preventDefault();
              saveProofDir();
            }}
          >
            <input
              className="input"
              style={{ flex: 1 }}
              value={proofDir}
              onChange={(e) => setProofDir(e.target.value)}
              placeholder="例如 D:\百度网盘\选片"
              aria-label="选片文件夹"
            />
            <button className="btn btn-primary" type="submit" disabled={saving || proofDir.trim() === (savedProofDir ?? "")}>
              保存
            </button>
          </form>
          <span className="field-hint">
            请先在电脑上建好文件夹，可以直接粘贴 Windows 路径。每次导出只添加或更新本次勾选的照片，其他文件会保留。要从选片文件夹撤下某张照片，请在文件夹里单独移除。
          </span>
          <form
            style={{ display: "flex", gap: 8 }}
            onSubmit={(e) => {
              e.preventDefault();
              saveProofWatermark();
            }}
          >
            <input
              className="input"
              style={{ flex: 1 }}
              value={proofWatermark}
              maxLength={30}
              onChange={(e) => setProofWatermark(e.target.value)}
              placeholder="水印文字，例如 喜帧摄影 · 仅供选片"
              aria-label="水印文字"
            />
            <button className="btn btn-primary" type="submit" disabled={saving || proofWatermark.trim() === (savedProofWatermark ?? "")}>
              保存
            </button>
          </form>
          <span className="field-hint">导出时勾选「加水印」，这行文字会以半透明斜字印在背景空处。最多 30 个字。</span>
        </div>
      )}

      <EmptyState icon="⚙" title="更多设置即将开放" description="并发数量、单价与提示词管理。" />
    </div>
  );
}
