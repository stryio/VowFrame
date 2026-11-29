import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, assetUrl, defaultGradeName, fixLabel, hasFaces, isBroken, isFaceSwapped, isGenerating, isUserCancelled, SHOT_LABEL, type GradeId, type ProofOptions, type RetouchSettings, type Role, type Slot, type SlotAction } from "../api";
import { AttemptNotice } from "../components/AttemptNotice";
import { CompareView } from "../components/CompareView";
import { ZoomableImage } from "../components/ZoomableImage";
import { FaceScore, faceScoreText, useFaceScoreDisplay } from "../components/FaceScore";
import { EmptyState, useConfirm, useToast } from "../components/feedback";
import { PhotoCollectionDialog, type PhotoCollectionRequest } from "../components/PhotoCollectionDialog";
import { ProofExportDialog, ZipExportDialog } from "../components/ProofExportDialog";
import { useCurrentProject } from "../components/Layout";
import {
  download,
  SlotMenu,
  SourceCompare,
  useFaceSwapStatus,
  useSlotActions,
  VersionsDialog,
  type MenuItem,
} from "../components/slotActions";

const MAX_COMPARE = 4;
// V7.270: the default grade belongs to the photo's style (api.defaultGradeName); a mixed selection says so.
const GRADE_LABEL_MIXED = "调色（按各风格默认）";

const ALL = "all";
/** 2026-11-16: the finished samples, shown in the album too so every proof number can be picked here. */
const SAMPLES = "samples";

// A slot can take a new paid attempt only when nothing is queued or running for it.
const isIdle = (slot: Slot) => !isGenerating(slot) && slot.latest_task?.status !== "held";

export function AlbumPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const { confirm, dialog: collectionConfirm } = useConfirm();
  const { project, refresh } = useCurrentProject();
  const [params, setParams] = useSearchParams();
  const [viewingId, setViewingId] = useState<string | null>(null);
  const [versionsFor, setVersionsFor] = useState<Slot | null>(null);
  const [retrying, setRetrying] = useState<string | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [exporting, setExporting] = useState(false);
  const [zipPicks, setZipPicks] = useState<Slot[] | "all" | null>(null);
  const [proofing, setProofing] = useState(false);
  // 2026-11-17: the export options dialog is open for these picked slots.
  const [proofPicks, setProofPicks] = useState<{ slots: Slot[]; collectionId?: string } | null>(null);
  const [pickedNumbers, setPickedNumbers] = useState("");
  const [sourceCompare, setSourceCompare] = useState<Slot | null>(null);
  const [comparing, setComparing] = useState(false);
  const [collectionRequest, setCollectionRequest] = useState<PhotoCollectionRequest | null>(null);
  const [savingCollection, setSavingCollection] = useState(false);
  const actions = useSlotActions(refresh);
  const faceSwap = useFaceSwapStatus();

  const photos = project?.photos;
  const previews = project?.previews;
  const samples = useMemo(() => (previews ?? []).filter((p) => p.current_version), [previews]);
  const sets = project?.photo_sets ?? [];
  const collections = project?.photo_collections ?? [];
  const activeCollection = collections.find((collection) => collection.id === params.get("collection"));
  const requested = params.get("style") ?? ALL;
  const active =
    requested === ALL ||
    (requested === SAMPLES && samples.length > 0) ||
    sets.some((s) => s.style_id === requested)
      ? requested
      : ALL;
  const visible = useMemo(() => {
    const everything = [...samples, ...(photos ?? [])];
    if (activeCollection) {
      const members = new Set(activeCollection.slot_ids);
      // Group by style in the tab order; inside a style, samples first, then photos by creation time.
      // Array.sort is stable, so `everything` order is kept within each style.
      const rank = new Map(sets.map((set, index) => [set.style_id, index]));
      const styleRank = (photo: Slot) => rank.get(photo.style_id) ?? sets.length;
      return everything.filter((photo) => members.has(photo.id)).sort((a, b) => styleRank(a) - styleRank(b));
    }
    if (active === SAMPLES) return samples;
    return active === ALL ? everything : everything.filter((p) => p.style_id === active);
  }, [samples, photos, sets, active, activeCollection]);

  // Drop selections that disappeared (deleted) or are filtered out.
  useEffect(() => {
    const ids = new Set(visible.map((p) => p.id));
    setSelected((prev) => {
      const next = new Set([...prev].filter((id) => ids.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [visible]);

  if (!project || !photos) return <div className="page muted">加载中…</div>;

  const hasAlbum = sets.length > 0 || samples.length > 0 || collections.length > 0;
  const showStyle = Boolean(activeCollection) || active === ALL || active === SAMPLES;
  const total = photos.length;
  const completedPhotos = photos.filter((p) => p.current_version);
  const done = completedPhotos.length;
  const completedIds = new Set([...samples, ...completedPhotos].map((p) => p.id));
  const viewable = visible.filter((p) => p.current_version);
  const chosen = visible.filter((p) => selected.has(p.id));
  const chosenIdle = chosen.filter((p) => p.current_version && isIdle(p));
  const chosenViewable = chosen.filter((p) => p.current_version);
  const swapUnavailable = faceSwap && !faceSwap.available ? (faceSwap.reason ?? "换脸修正不可用") : undefined;

  const selectTab = (style: string) => setParams(style === ALL ? {} : { style }, { replace: true });
  const selectCollection = (id: string) => setParams({ collection: id }, { replace: true });

  /** Changing the pose or shot size and deleting are for album photos only; samples are skipped with a note. */
  const photosOnly = (slots: Slot[], what: string) => {
    const kept = slots.filter((p) => p.kind === "photo");
    if (kept.length < slots.length) toast.info(`已跳过 ${slots.length - kept.length} 张样片，样片不能${what}`);
    return kept;
  };

  const toggle = (slot: Slot) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(slot.id)) next.delete(slot.id);
      else next.add(slot.id);
      return next;
    });

  const exitSelecting = () => {
    setSelecting(false);
    setSelected(new Set());
  };

  const changeCollection = async (save: () => Promise<void>) => {
    setSavingCollection(true);
    try {
      await save();
    } catch (err) {
      toast.error(err);
    } finally {
      setSavingCollection(false);
    }
  };

  const submitCollection = (name: string, collectionId: string) => {
    if (!collectionRequest) return;
    const request = collectionRequest;
    return changeCollection(async () => {
      if (request.type === "rename") {
        await api.renamePhotoCollection(project.id, request.collection.id, name);
        await refresh();
      } else {
        const targetId = collectionId || (await api.createPhotoCollection(project.id, name, request.slotIds)).id;
        if (collectionId) await api.patchPhotoCollectionMembers(project.id, collectionId, "add", request.slotIds);
        await refresh();
        exitSelecting();
        selectCollection(targetId);
        toast.info(`已将 ${request.slotIds.length} 张照片加入收藏夹`);
      }
      setCollectionRequest(null);
    });
  };

  const removeCollectionMembers = () => {
    if (!activeCollection) return;
    return changeCollection(async () => {
      await api.patchPhotoCollectionMembers(project.id, activeCollection.id, "remove", chosen.map((photo) => photo.id));
      await refresh();
      exitSelecting();
      toast.info(`已从「${activeCollection.name}」移出 ${chosen.length} 张，原照片仍在相册`);
    });
  };

  const deleteCollection = async () => {
    if (!activeCollection) return;
    if (!(await confirm({
      title: `删除收藏夹「${activeCollection.name}」？`,
      message: "只删除这项收藏，原照片和其他收藏夹不受影响。",
      confirmText: "删除收藏夹",
      danger: true,
    }))) return;
    return changeCollection(async () => {
      await api.deletePhotoCollection(project.id, activeCollection.id);
      await refresh();
      exitSelecting();
      selectTab(ALL);
    });
  };

  const retry = async (slot: Slot) => {
    if (!slot.latest_task) return;
    setRetrying(slot.id);
    try {
      await api.retryTask(slot.latest_task.id);
      await refresh();
    } catch (err) {
      toast.error(err);
    } finally {
      setRetrying(null);
    }
  };

  const retryCancelled = async (slot: Slot) => {
    if (!(await confirm({
      title: "重新生成这张",
      message: "按原来的设置重新发出请求，会再产生一次费用；之前中断的那次如果已经扣费，不会退回。",
      confirmText: "重新生成",
    }))) return;
    await retry(slot);
  };

  const exportZip = async (grade?: GradeId) => {
    if (!zipPicks) return;
    const slotIds = zipPicks === "all" ? undefined : zipPicks.map((slot) => slot.id);
    setZipPicks(null);
    setExporting(true);
    try {
      await api.exportZip(project.id, slotIds, grade);
    } catch (err) {
      toast.error(err);
    } finally {
      setExporting(false);
    }
  };

  const pickProofs = () => {
    setSelecting(true);
    toast.info("勾选本次要导出的照片，再点下方的「导出选片」");
  };

  const exportProofs = () => {
    if (chosenViewable.length === 0) {
      toast.info("请先勾选要给客人看的照片");
      return;
    }
    setProofPicks({ slots: chosenViewable, collectionId: activeCollection?.id });
  };

  const runProofExport = async (options: ProofOptions) => {
    if (!proofPicks) return;
    const { slots, collectionId } = proofPicks;
    setProofPicks(null);
    setProofing(true);
    try {
      const result = await api.exportProofs(project.id, slots.map((p) => p.id), options, collectionId);
      await refresh();
      const parts = [`本次选中 ${result.count} 张，新增或更新 ${result.written} 张`];
      if (result.removed.length > 0) parts.push(`已替换同编号的旧格式文件 ${result.removed.join("、")}`);
      toast.info(`选片已导出到 ${result.folder}（${parts.join("，")}）`);
      exitSelecting();
    } catch (err) {
      toast.error(err);
    } finally {
      setProofing(false);
    }
  };

  /** Selects the photos whose proof numbers the customer sent back, e.g. 「3、7、12」. */
  const selectByNumbers = () => {
    const numbers = [...new Set((pickedNumbers.match(/\d+/g) ?? []).map(Number))];
    if (numbers.length === 0) {
      toast.info("请输入客人发来的编号，例如：3 7 12");
      return;
    }
    const byNumber = new Map(
      [...samples, ...photos].filter((p) => p.proof_number != null).map((p) => [p.proof_number!, p]),
    );
    const unknown = numbers.filter((n) => !byNumber.has(n));
    if (unknown.length > 0) {
      toast.info(`找不到这些编号：${unknown.map((n) => String(n).padStart(2, "0")).join("、")}，请核对后再选`);
      return;
    }
    const picked = numbers.map((n) => byNumber.get(n)!);
    if (picked.some((p) => !visible.includes(p))) selectTab(ALL);
    setSelected(new Set(picked.map((p) => p.id)));
    setPickedNumbers("");
    toast.info(`已按编号选中 ${picked.length} 张`);
  };

  /** Detail shots have no faces, so face-only actions skip them instead of failing the whole batch. */
  const withoutDetailShots = (slots: Slot[]) => {
    const kept = slots.filter(hasFaces);
    if (kept.length < slots.length) toast.info(`已跳过 ${slots.length - kept.length} 张局部特写，画面里没有人脸`);
    return kept;
  };

  const runOnSelection = async (action: SlotAction) => {
    if (chosenIdle.length < chosen.length) {
      toast.info(`已跳过 ${chosen.length - chosenIdle.length} 张正在生成或尚未完成的作品`);
    }
    const slots =
      action === "identity_boost"
        ? withoutDetailShots(chosenIdle)
        : action === "change_pose"
          ? photosOnly(chosenIdle, "换动作")
          : action === "change_shot"
            ? photosOnly(chosenIdle, "换景别")
            : chosenIdle;
    if (slots.length > 0 && (await actions.run(slots, action))) exitSelecting();
  };

  const faceFixSelection = async () => {
    if (chosenIdle.length < chosen.length) {
      toast.info(`已跳过 ${chosen.length - chosenIdle.length} 张正在处理或尚未完成的作品`);
    }
    const slots = withoutDetailShots(chosenIdle);
    if (slots.length > 0 && (await actions.faceFix(slots))) exitSelecting();
  };

  const makeupFor = (slots: Slot[], role: Role) => {
    const person: "a" | "b" = (project!.person_a.role === role) ? "a" : "b";
    const level = role === "bride" ? project!.makeup_level : project!.groom_makeup_level;
    const settings: RetouchSettings = role === "bride" ? project!.bride_retouch_settings : project!.groom_retouch_settings;
    actions.makeup(slots, person, role, level, settings);
  };

  const makeupSelection = (role: Role) => {
    const idle = idleSelection();
    const photosOnlyIdle = photosOnly(idle, "化妆");
    const slots = withoutDetailShots(photosOnlyIdle);
    if (slots.length) {
      makeupFor(slots, role);
      exitSelecting();
    }
  };

  const faceSwapSelection = async () => {
    if (chosenIdle.length < chosen.length) {
      toast.info(`已跳过 ${chosen.length - chosenIdle.length} 张正在处理或尚未完成的作品`);
    }
    const slots = withoutDetailShots(chosenIdle);
    if (slots.length > 0 && (await actions.faceSwap(slots))) exitSelecting();
  };

  /** Hand fix and wash take finished, idle pictures only; the rest are skipped with a note. */
  const idleSelection = () => {
    if (chosenIdle.length < chosen.length) {
      toast.info(`已跳过 ${chosen.length - chosenIdle.length} 张正在处理或尚未完成的作品`);
    }
    return chosenIdle;
  };
  const chosenFailed = chosen.filter((p) => p.latest_task && ["failed", "interrupted"].includes(p.latest_task.status));

  const menuFor = (slot: Slot): MenuItem[] => {
    const idle = isIdle(slot) && Boolean(slot.current_version);
    return [
      { label: "重新生成", onSelect: () => actions.run([slot], "same", { editPrompt: true }), disabled: !idle || actions.busy },
      {
        label: "不像本人？加强长相重试",
        onSelect: () => actions.run([slot], "identity_boost"),
        disabled: !idle || !hasFaces(slot),
        title: hasFaces(slot) ? undefined : "局部特写没有人脸，无需加强长相",
      },
      {
        label: "换动作",
        onSelect: () => actions.run([slot], "change_pose"),
        disabled: !idle || slot.kind !== "photo",
        title: slot.kind === "photo" ? undefined : "样片不能换动作",
      },
      {
        label: "换景别…",
        onSelect: () => actions.run([slot], "change_shot"),
        disabled: !idle || slot.kind !== "photo",
        title: slot.kind === "photo" ? undefined : "样片不能换景别",
      },
      {
        label: "给新娘化妆…",
        divider: true,
        onSelect: () => makeupFor([slot], "bride"),
        disabled: !idle || !hasFaces(slot) || slot.kind !== "photo",
        title: "调整这张成片中新娘的妆容，可改妆容档位和精细参数",
      },
      {
        label: "给新郎修整皮肤…",
        onSelect: () => makeupFor([slot], "groom"),
        disabled: !idle || !hasFaces(slot) || slot.kind !== "photo",
        title: "调整这张成片中新郎的皮肤精修档位和参数",
      },
      {
        label: "AI 修脸",
        divider: true,
        onSelect: () => actions.faceFix([slot], project?.looks),
        disabled: !idle || !hasFaces(slot),
        title: !hasFaces(slot) ? "局部特写没有人脸，无需修脸" : "根据造型照局部修脸，每张脸按一次 1K 修图计费",
      },
      {
        label: "修手…",
        onSelect: () => actions.handFix(slot),
        disabled: !idle,
        title: "涂出要修的手，只把手放大修好贴回原图，其余保持不变；修一次，按模型计费",
      },
      { label: "局部编辑…", onSelect: () => actions.regionalEdit(slot), disabled: !idle,
        title: "圈出要改的位置，或涂抹蒙版，再描述修改要求；原图保留" },
      {
        label: "洗图（4K）",
        onSelect: () => actions.wash([slot]),
        disabled: !idle,
        title: "整张重绘得更干净清晰，按 4K 输出；洗一次，按模型计费。建议在修脸、修手之后最后再洗",
      },
      {
        label: `调色（${defaultGradeName(slot.style_id)}）`,
        onSelect: () => actions.grade([slot]),
        disabled: !idle,
        title: "只改颜色和影调；本地处理、不产生费用，原图保留",
      },
      {
        label: "换脸修正",
        onSelect: () => actions.faceSwap([slot]),
        disabled: !idle || !faceSwap?.available || !hasFaces(slot),
        title: !hasFaces(slot)
          ? "局部特写没有人脸，无需换脸"
          : (swapUnavailable ?? "用上传的原照替换两人的脸，本地处理、不产生费用"),
      },
      ...(isFaceSwapped(slot) ? [{ label: "对比原图", onSelect: () => setSourceCompare(slot) }] : []),
      { label: `历史版本（${slot.version_count}）`, divider: true, onSelect: () => setVersionsFor(slot), disabled: slot.version_count === 0 },
      {
        label: "下载",
        onSelect: () => slot.current_version && download(slot.current_version.asset_id),
        disabled: !slot.current_version,
      },
      {
        label: "删除",
        divider: true,
        onSelect: () => actions.remove([slot]),
        danger: true,
        disabled: isGenerating(slot) || slot.kind !== "photo",
        title: slot.kind === "photo" ? undefined : "样片不能在相册里删除",
      },
    ];
  };

  return (
    <div className={`page ${selecting ? "page-with-bar" : ""}`}>
      <div className="page-header">
        <div>
          <h1>婚纱相册</h1>
          <p>
            {sets.length > 0 ? `${sets.length} 组风格 · 已完成 ${done} / ${total} 张` : "还没有拍组"}
            {samples.length > 0 && ` · 样片 ${samples.length} 张`}
          </p>
        </div>
        {hasAlbum && (
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn" onClick={() => (selecting ? exitSelecting() : setSelecting(true))}>
              {selecting ? "退出多选" : "多选"}
            </button>
            <button className="btn" onClick={() => setZipPicks("all")} disabled={exporting || done === 0}>
              {exporting ? "正在打包…" : "下载全部"}
            </button>
            <button
              className="btn"
              onClick={pickProofs}
              disabled={proofing || selecting || viewable.length === 0}
              title="勾选要给客人看的照片，再选尺寸、编号和水印，放进设置里的选片文件夹，由百度网盘自动上传给客人选"
            >
              导出选片…
            </button>
            <button className="btn btn-primary" onClick={() => navigate(`/projects/${project.id}/workspace`)}>
              ＋ 拍新的一组
            </button>
          </div>
        )}
      </div>

      {!hasAlbum ? (
        <EmptyState
          icon="▦"
          title="相册还没有照片"
          description="在工作台试拍风格后，点击「用这个风格拍一组」，生成成功的照片会立即出现在这里。"
          action={
            <button className="btn btn-primary" onClick={() => navigate(`/projects/${project.id}/workspace`)}>
              前往工作台
            </button>
          }
        />
      ) : (
        <>
          <div className="tabs">
            <button className={`tab ${!activeCollection && active === ALL ? "active" : ""}`} onClick={() => selectTab(ALL)}>
              全部 <span className="tab-count">{total + samples.length}</span>
            </button>
            {samples.length > 0 && (
              <button className={`tab ${!activeCollection && active === SAMPLES ? "active" : ""}`} onClick={() => selectTab(SAMPLES)}>
                样片 <span className="tab-count">{samples.length}</span>
              </button>
            )}
            {sets.map((s) => (
              <button
                key={s.style_id}
                className={`tab ${!activeCollection && active === s.style_id ? "active" : ""}`}
                onClick={() => selectTab(s.style_id)}
              >
                {s.style_name}{" "}
                <span className="tab-count">
                  {s.completed_count < s.slot_count ? `${s.completed_count}/${s.slot_count}` : s.slot_count}
                </span>
              </button>
            ))}
            {collections.map((collection) => {
              const count = collection.slot_ids.length;
              const completed = collection.slot_ids.filter((id) => completedIds.has(id)).length;
              return (
                <button
                  key={collection.id}
                  className={`tab collection-tab ${activeCollection?.id === collection.id ? "active" : ""}`}
                  aria-pressed={activeCollection?.id === collection.id}
                  title={collection.name}
                  onClick={() => selectCollection(collection.id)}
                >
                  <span className="collection-tab-name">{collection.name}</span>
                  <span className="tab-count">{completed < count ? `${completed}/${count}` : count}</span>
                </button>
              );
            })}
            {activeCollection && (
              <SlotMenu
                label="管理收藏夹"
                disabled={savingCollection}
                items={[
                  { label: "重命名…", onSelect: () => setCollectionRequest({ type: "rename", collection: activeCollection }) },
                  { label: "删除收藏夹…", onSelect: deleteCollection, danger: true },
                ]}
              />
            )}
          </div>

          {activeCollection && visible.length === 0 && (
            <EmptyState title="收藏夹还没有照片" action={
              <button className="btn" onClick={() => selectTab(ALL)}>返回全部</button>
            } />
          )}
          <div className="album-grid">
            {visible.map((slot, index) => (
              <PhotoCard
                key={slot.id}
                slot={slot}
                number={index + 1}
                showStyle={showStyle}
                selecting={selecting}
                selected={selected.has(slot.id)}
                retrying={retrying === slot.id}
                menu={menuFor(slot)}
                onToggle={() => toggle(slot)}
                onView={() => setViewingId(slot.id)}
                onRetry={() => retry(slot)}
                onRetryCancelled={() => retryCancelled(slot)}
                onCompareSource={() => setSourceCompare(slot)}
              />
            ))}
          </div>
        </>
      )}

      {selecting && (
        <div className="selection-bar card">
          <span>已选择 {chosen.length} 张</span>
          <button className="btn btn-ghost btn-sm" onClick={() => setSelected(new Set(visible.map((p) => p.id)))}>
            全选
          </button>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => setSelected(new Set(visible.filter((p) => p.current_version).map((p) => p.id)))}
          >
            仅选已完成
          </button>
          <button className="btn btn-ghost btn-sm" onClick={() => setSelected(new Set())} disabled={chosen.length === 0}>
            取消全选
          </button>
          <form
            className="proof-pick"
            onSubmit={(e) => {
              e.preventDefault();
              selectByNumbers();
            }}
          >
            <input
              className="input"
              value={pickedNumbers}
              onChange={(e) => setPickedNumbers(e.target.value)}
              placeholder="客人选的编号，如 3 7 12"
              aria-label="按选片编号选择"
            />
            <button className="btn btn-ghost btn-sm" type="submit">
              按编号选
            </button>
          </form>
          <button className="btn btn-sm" disabled={chosen.length === 0 || savingCollection}
            onClick={() => setCollectionRequest({ type: "add", slotIds: chosen.map((photo) => photo.id) })}>
            加入收藏夹
          </button>
          {activeCollection && (
            <button className="btn btn-sm" disabled={chosen.length === 0 || savingCollection} onClick={removeCollectionMembers}>
              移出收藏夹
            </button>
          )}
          <span className="selection-spacer" />
          <SlotMenu
            label="重新生成"
            disabled={chosen.length === 0 || actions.busy}
            items={[
              { label: "按原设置重新生成", onSelect: () => runOnSelection("same"), disabled: chosenIdle.length === 0 },
              {
                label: `重试失败的${chosenFailed.length > 0 ? `（${chosenFailed.length}）` : ""}`,
                title: "按原来的设置重新生成生成失败或中断的作品",
                onSelect: async () => {
                  if (await actions.retryFailed(chosenFailed)) exitSelecting();
                },
                disabled: chosenFailed.length === 0,
              },
              { label: "不像本人？加强长相", onSelect: () => runOnSelection("identity_boost"), disabled: chosenIdle.length === 0 },
              { label: "换动作", onSelect: () => runOnSelection("change_pose"), disabled: chosenIdle.length === 0 },
              { label: "换景别…", onSelect: () => runOnSelection("change_shot"), disabled: chosenIdle.length === 0 },
            ]}
          />
          <SlotMenu
            label="修图"
            disabled={chosenIdle.length === 0 || actions.busy}
            items={[
              { label: "给新娘化妆…", title: "可以调整档位和精细参数", onSelect: () => makeupSelection("bride") },
              { label: "给新郎修整皮肤…", title: "可以调整档位和精细参数", onSelect: () => makeupSelection("groom") },
              { label: "AI 修脸", title: "每张脸按一次 1K 局部修图计费", onSelect: faceFixSelection },
              {
                label: "洗图（4K）",
                title: "整张重绘得更干净清晰，按 4K 输出；每张洗一次，按模型计费。建议在修脸、修手之后最后再洗",
                onSelect: async () => {
                  if (await actions.wash(idleSelection())) exitSelecting();
                },
              },
              {
                label: GRADE_LABEL_MIXED,
                title: "只改颜色和影调；本地处理、不产生费用，原图保留",
                onSelect: async () => {
                  if (await actions.grade(idleSelection())) exitSelecting();
                },
              },
              {
                label: "换脸修正",
                title: swapUnavailable ?? "本地处理、不产生费用",
                onSelect: faceSwapSelection,
                disabled: !faceSwap?.available,
              },
            ]}
          />
          <button
            className="btn btn-sm"
            onClick={() => setComparing(true)}
            disabled={chosenViewable.length < 2 || chosenViewable.length > MAX_COMPARE}
            title={`选择 2～${MAX_COMPARE} 张已完成的作品`}
          >
            对比所选
          </button>
          <button
            className="btn btn-sm"
            onClick={exportProofs}
            disabled={proofing || chosenViewable.length === 0}
            title="新增或更新本次勾选的照片，保留已导出的其他照片"
          >
            {proofing ? "正在导出…" : `导出选片${chosenViewable.length > 0 ? `（${chosenViewable.length}）` : ""}`}
          </button>
          <button
            className="btn btn-sm"
            onClick={() => setZipPicks(chosenViewable)}
            disabled={exporting || chosenViewable.length === 0}
          >
            下载所选
          </button>
          <button
            className="btn btn-sm btn-danger"
            onClick={async () => {
              const removable = photosOnly(chosen.filter((p) => !isGenerating(p)), "在相册里删除");
              if (removable.length > 0 && (await actions.remove(removable))) exitSelecting();
            }}
            disabled={chosen.length === 0 || actions.busy}
          >
            删除所选
          </button>
        </div>
      )}

      {collectionRequest && (
        <PhotoCollectionDialog request={collectionRequest} collections={collections} saving={savingCollection}
          onCancel={() => setCollectionRequest(null)} onSubmit={submitCollection} />
      )}
      {collectionConfirm}
      {viewingId && (
        <PhotoViewer
          photos={viewable}
          currentId={viewingId}
          onNavigate={setViewingId}
          onClose={() => setViewingId(null)}
          menuFor={menuFor}
        />
      )}
      {versionsFor && (
        <VersionsDialog slot={versionsFor} onClose={() => setVersionsFor(null)} onChanged={refresh} />
      )}
      {zipPicks && (
        <ZipExportDialog count={zipPicks === "all" ? done : zipPicks.length}
          onCancel={() => setZipPicks(null)} onConfirm={exportZip} />
      )}
      {proofPicks && (
        <ProofExportDialog
          count={proofPicks.slots.length}
          onCancel={() => setProofPicks(null)}
          onConfirm={runProofExport}
        />
      )}
      {sourceCompare && (
        <SourceCompare slot={sourceCompare} onClose={() => setSourceCompare(null)} onChanged={refresh} />
      )}
      {comparing && chosenViewable.length >= 2 && (
        <CompareView
          title={`对比 ${chosenViewable.length} 张作品`}
          aligned={false}
          onClose={() => setComparing(false)}
          items={chosenViewable.slice(0, MAX_COMPARE).map((slot) => ({
            key: slot.id,
            assetId: slot.current_version!.asset_id,
            scores: slot.current_version!.face_scores,
            lvfaceScores: slot.current_version!.lvface_scores,
            title: `${String(visible.indexOf(slot) + 1).padStart(2, "0")} ${slot.pose_name ?? slot.style_name}`,
            subtitle: [slot.shot_size ? SHOT_LABEL[slot.shot_size] : null, showStyle ? slot.style_name : null]
              .filter(Boolean)
              .join(" · "),
            actions: [
              { label: "下载", onSelect: () => download(slot.current_version!.asset_id) },
              {
                label: "历史版本",
                onSelect: () => {
                  setComparing(false);
                  setVersionsFor(slot);
                },
              },
              {
                label: "删除",
                disabled: isGenerating(slot) || actions.busy,
                onSelect: async () => {
                  // The confirm dialog renders under the compare overlay, so close it first.
                  setComparing(false);
                  await actions.remove([slot]);
                },
              },
            ],
          }))}
        />
      )}
      {actions.dialogs}
    </div>
  );
}

function PhotoCard({
  slot,
  number,
  showStyle,
  selecting,
  selected,
  retrying,
  menu,
  onToggle,
  onView,
  onRetry,
  onRetryCancelled,
  onCompareSource,
}: {
  slot: Slot;
  number: number;
  showStyle: boolean;
  selecting: boolean;
  selected: boolean;
  retrying: boolean;
  menu: MenuItem[];
  onToggle: () => void;
  onView: () => void;
  onRetry: () => void;
  onRetryCancelled: () => void;
  onCompareSource: () => void;
}) {
  const version = slot.current_version;
  const generating = isGenerating(slot);
  const broken = isBroken(slot);

  return (
    <div className={`card photo-card ${selected ? "photo-card-selected" : ""}`}>
      <div className="photo-frame" onClick={selecting ? onToggle : undefined}>
        {version ? (
          <img
            src={assetUrl(version.asset_id)}
            alt={slot.pose_name ?? ""}
            onClick={selecting ? undefined : onView}
            loading="lazy"
          />
        ) : generating ? (
          <div className="shimmer" />
        ) : null}

        {!version && (
          <div className="overlay">
            {generating ? (
              <>
                <div className="spinner" />
                <span>{slot.latest_task?.status === "running" ? "正在生成" : "排队中"}</span>
              </>
            ) : broken ? (
              <>
                <div className="error-text">{slot.latest_task?.error_message ?? "生成失败"}</div>
                {!selecting && (
                  <button className="btn btn-sm" onClick={onRetry} disabled={retrying}>
                    重试
                  </button>
                )}
              </>
            ) : slot.latest_task?.status === "held" ? (
              <span>已暂停，可在任务中心继续</span>
            ) : slot.latest_task?.status === "cancelled" ? (
              <>
                <span>已取消</span>
                {/* With no picture yet, the menu's regenerate is off; this is the way to make it again. */}
                {isUserCancelled(slot.latest_task) && !selecting && (
                  <button className="btn btn-sm" onClick={onRetryCancelled} disabled={retrying}>
                    重新生成
                  </button>
                )}
              </>
            ) : (
              <span>等待生成</span>
            )}
          </div>
        )}

        {selecting ? (
          <span className={`checkbox ${selected ? "checked" : ""}`}>{selected ? "✓" : ""}</span>
        ) : (
          <span className="status-chip">{String(number).padStart(2, "0")}</span>
        )}
        {version && slot.is_stale && <span className="status-chip stale-chip">旧照片生成</span>}
        {version && isFaceSwapped(slot) && !selecting && (
          <button className="status-chip swap-chip" onClick={onCompareSource} title={`与${fixLabel(slot)}前的原图对比`}>
            {fixLabel(slot)} · 对比
          </button>
        )}
      </div>
      <AttemptNotice slot={slot} busy={retrying} onRetry={onRetry} />
      <div className="photo-card-body">
        <div className="photo-card-text">
          <span className="photo-card-pose">{slot.pose_name ?? slot.outfit?.name ?? "—"}</span>
          <span className="muted">
            {[
              slot.proof_number != null && slot.proof_shown ? `选片 ${String(slot.proof_number).padStart(2, "0")}` : null,
              slot.kind === "preview" ? "样片" : null,
              slot.shot_size ? SHOT_LABEL[slot.shot_size] : null,
              showStyle ? slot.style_name : null,
              slot.version_count > 1 ? `V${version?.version_number}` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          {version?.model && <span className="muted">模型：{version.model}</span>}
          <FaceScore scores={version?.face_scores} lvfaceScores={version?.lvface_scores} />
          {version?.size_warning && <span className="error-text">尺寸不符：{version.size_warning}</span>}
        </div>
        {!selecting && <SlotMenu items={menu} />}
      </div>
    </div>
  );
}

function PhotoViewer({
  photos,
  currentId,
  onNavigate,
  onClose,
  menuFor,
}: {
  photos: Slot[];
  currentId: string;
  onNavigate: (id: string) => void;
  onClose: () => void;
  menuFor: (slot: Slot) => MenuItem[];
}) {
  const { model: faceScoreModel } = useFaceScoreDisplay();
  const index = photos.findIndex((p) => p.id === currentId);
  const slot = photos[index];
  const prev = index > 0 ? photos[index - 1] : null;
  const next = index < photos.length - 1 ? photos[index + 1] : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft" && prev) onNavigate(prev.id);
      if (e.key === "ArrowRight" && next) onNavigate(next.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [prev, next, onNavigate, onClose]);

  if (!slot?.current_version) return null;
  const version = slot.current_version;
  // In the viewer, actions close the lightbox so the confirm dialog is not hidden behind it.
  const items = menuFor(slot).map((item) => ({
    ...item,
    onSelect: () => {
      onClose();
      item.onSelect();
    },
  }));

  return (
    <div className="backdrop lightbox" onClick={onClose}>
      <button className="lightbox-close" onClick={onClose} aria-label="关闭">
        ×
      </button>
      {prev && (
        <button
          className="lightbox-nav lightbox-prev"
          onClick={(e) => {
            e.stopPropagation();
            onNavigate(prev.id);
          }}
          aria-label="上一张"
        >
          ‹
        </button>
      )}
      <div className="lightbox-inner" onClick={(e) => e.stopPropagation()}>
        <ZoomableImage key={version.id} src={assetUrl(version.asset_id)} alt={slot.pose_name ?? ""} />
        <div className="lightbox-bar">
          <span className="lightbox-caption">
            {[slot.style_name, slot.pose_name, `V${version.version_number}`, version.model,
              faceScoreText(version.face_scores, version.lvface_scores, faceScoreModel)]
              .filter(Boolean)
              .join(" · ")}
          </span>
          {items
            .filter((item) => !item.danger && item.label !== "下载")
            .map((item) => (
              <button key={item.label} className="btn btn-sm" onClick={item.onSelect} disabled={item.disabled}>
                {item.label.startsWith("不像本人") ? "加强长相重试" : item.label}
              </button>
            ))}
          <a className="btn btn-sm" href={assetUrl(version.asset_id)} download>
            下载
          </a>
        </div>
      </div>
      {next && (
        <button
          className="lightbox-nav lightbox-next"
          onClick={(e) => {
            e.stopPropagation();
            onNavigate(next.id);
          }}
          aria-label="下一张"
        >
          ›
        </button>
      )}
    </div>
  );
}
