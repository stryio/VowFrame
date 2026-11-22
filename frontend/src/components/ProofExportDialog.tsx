import { useEffect, useState } from "react";
import { api, GRADE_OPTIONS, type GradeId, type ProofOptions } from "../api";

/** 2026-11-17 (user: 我希望导出可以选择原图导出，也可以选择带不带水印，编号): the choices of one proof export. The
 * last choice is remembered in this browser only; the watermark text itself is a server setting. */
const OPTIONS_KEY = "vowframe.proofOptions";
const DEFAULT_OPTIONS: ProofOptions = { original: false, watermark: false, number: true };

function loadOptions(): ProofOptions {
  try {
    const saved = JSON.parse(localStorage.getItem(OPTIONS_KEY) ?? "null");
    return saved && typeof saved === "object" ? { ...DEFAULT_OPTIONS, ...saved } : DEFAULT_OPTIONS;
  } catch {
    return DEFAULT_OPTIONS;
  }
}

function saveOptions(options: ProofOptions) {
  try {
    localStorage.setItem(OPTIONS_KEY, JSON.stringify(options));
  } catch {
    // Private windows may refuse storage; the dialog then starts from the defaults next time.
  }
}

function ExportGradeField({ grade, onChange }: { grade?: GradeId; onChange: (grade?: GradeId) => void }) {
  const selected = GRADE_OPTIONS.find((option) => option.id === grade);
  return (
    <label className="field">
      <span className="field-label">导出调色</span>
      <select className="input" value={selected?.id ?? ""} onChange={(event) => {
        const chosen = GRADE_OPTIONS.find((option) => option.id === event.target.value);
        onChange(chosen?.id);
      }}>
        <option value="">保留当前色调</option>
        {GRADE_OPTIONS.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
      </select>
      {selected && <span className="field-hint">{selected.note}</span>}
    </label>
  );
}

export function ZipExportDialog({ count, onCancel, onConfirm }: {
  count: number;
  onCancel: () => void;
  onConfirm: (grade?: GradeId) => void;
}) {
  const [grade, setGrade] = useState<GradeId>();
  return (
    <div className="backdrop" onClick={onCancel}>
      <div className="card modal" role="dialog" aria-modal="true" aria-labelledby="zip-export-title" onClick={(event) => event.stopPropagation()}>
        <h2 id="zip-export-title">下载照片（{count} 张）</h2>
        <ExportGradeField grade={grade} onChange={setGrade} />
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onCancel}>取消</button>
          <button className="btn btn-primary" onClick={() => onConfirm(grade)}>下载 ZIP</button>
        </div>
      </div>
    </div>
  );
}

export function ProofExportDialog({
  count,
  onCancel,
  onConfirm,
}: {
  count: number;
  onCancel: () => void;
  onConfirm: (options: ProofOptions) => void;
}) {
  const [options, setOptions] = useState<ProofOptions>(loadOptions);
  // undefined while loading, null when no watermark text is set.
  const [watermarkText, setWatermarkText] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    api
      .settings()
      .then((settings) => setWatermarkText(settings.proof_watermark))
      .catch(() => setWatermarkText(null));
  }, []);

  const watermarkAvailable = Boolean(watermarkText);
  const effective = { ...options, watermark: options.watermark && watermarkAvailable };

  const confirm = () => {
    saveOptions(options);
    onConfirm(effective);
  };

  return (
    <div className="backdrop" onClick={onCancel}>
      <div className="card modal" onClick={(e) => e.stopPropagation()}>
        <h2>导出选片（{count} 张）</h2>
        <div className="proof-options">
          <span className="proof-option-label">尺寸</span>
          <div className="radio-group">
            <label className={`radio-card ${!options.original ? "active" : ""}`}>
              <input type="radio" checked={!options.original} onChange={() => setOptions({ ...options, original: false })} />
              <strong>缩小</strong>
              <span className="field-hint">长边 1600 像素，手机看图够用，不能直接拿去印</span>
            </label>
            <label className={`radio-card ${options.original ? "active" : ""}`}>
              <input type="radio" checked={options.original} onChange={() => setOptions({ ...options, original: true })} />
              <strong>原尺寸</strong>
              <span className="field-hint">保留照片分辨率，文件更大，上传更慢</span>
            </label>
          </div>
          <label className="glasses-toggle">
            <input type="checkbox" checked={options.number} onChange={(e) => setOptions({ ...options, number: e.target.checked })} />
            图上印编号
            <span className="muted">左下角。不印时文件名仍是编号（01.jpg…），客人照样能按文件名报编号。</span>
          </label>
          <label className="glasses-toggle">
            <input
              type="checkbox"
              checked={effective.watermark}
              disabled={!watermarkAvailable}
              onChange={(e) => setOptions({ ...options, watermark: e.target.checked })}
            />
            加水印
            <span className="muted">
              {watermarkText === undefined
                ? "正在读取水印文字…"
                : watermarkAvailable
                  ? `在背景空处斜放「${watermarkText}」，每张最多三处。背景空间不足时少放或跳过。`
                  : "还没有设置水印文字，请先到「设置 → 选片文件夹」里填写。"}
            </span>
          </label>
        </div>
        <ExportGradeField grade={options.grade} onChange={(grade) => setOptions({ ...options, grade })} />
        <p>本次设置只用于勾选的照片，其他已导出的照片会保留。再次导出同一张照片时沿用原编号。</p>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onCancel}>
            取消
          </button>
          <button className="btn btn-primary" onClick={confirm} disabled={watermarkText === undefined} autoFocus>
            导出
          </button>
        </div>
      </div>
    </div>
  );
}
