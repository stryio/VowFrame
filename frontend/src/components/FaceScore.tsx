import { createContext, useContext } from "react";
import type { FaceScores } from "../api";

export type FaceScoreModel = "arcface" | "lvface";
export const FaceScoreDisplayContext = createContext<{
  model: FaceScoreModel;
  setModel: (model: FaceScoreModel) => void;
}>({ model: "arcface", setModel: () => {} });

export const useFaceScoreDisplay = () => useContext(FaceScoreDisplayContext);

const HINT = "与本人上传的正面照比较的余弦相似度。ArcFace 和 LVFace 使用不同模型，分数刻度不能直接互比；化妆、修脸后的分数只作参考。未识别表示画面里没找到这个人的脸";

const value = (score: number | null) => (score === null ? "未识别" : score.toFixed(2));

/** "新娘 0.62 · 新郎 0.55", or null when the picture has not been measured. */
export function faceRoleScoreText(arcface: number | null, lvface: number | null, model: FaceScoreModel = "arcface") {
  const score = model === "arcface" ? arcface : lvface;
  return score === null ? null : `${model === "arcface" ? "ArcFace" : "LVFace"} ${score.toFixed(2)}`;
}

export const SCORE_MISSING_HINT = "没有找到这个人的脸，或评分出错，所以没有分数。重启后端时会自动再试一次";

/**
 * The chosen model's score as text. A ready picture with no score says why it is empty: still queued, or scored
 * without a result. Returns null only while the picture itself is not finished.
 */
export function faceScoreLabel(
  item: { status: string; face_score_pending: boolean },
  arcface: number | null,
  lvface: number | null,
  model: FaceScoreModel = "arcface",
) {
  const text = faceRoleScoreText(arcface, lvface, model);
  if (text !== null || item.status !== "ready") return text;
  return item.face_score_pending ? "评分中…" : "未能评分";
}

function modelText(name: string, scores: FaceScores) {
  return `${name} · 新娘 ${value(scores.bride)} · 新郎 ${value(scores.groom)}`;
}

export function faceScoreText(scores?: FaceScores | null, lvfaceScores?: FaceScores | null, model: FaceScoreModel = "arcface") {
  const selected = model === "arcface" ? scores : lvfaceScores;
  return selected ? modelText(model === "arcface" ? "ArcFace" : "LVFace", selected) : null;
}

export function FaceScore({ scores, lvfaceScores }: { scores?: FaceScores | null; lvfaceScores?: FaceScores | null }) {
  const { model } = useFaceScoreDisplay();
  const selected = model === "arcface" ? scores : lvfaceScores;
  if (!selected) return null;
  return (
    <span className="face-score" title={HINT}>
      <span>{modelText(model === "arcface" ? "ArcFace" : "LVFace", selected)}</span>
    </span>
  );
}
