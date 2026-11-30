"""Database-driven scheduling with explicit recovery and durable version commits."""

import asyncio
import io
import json
import logging
import math
import shutil
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageOps

from .color_grade import grade_file
from .color_restore import COLOR_RESTORE_MODES, restore_colors
from .config import Config
from .db import Database, new_id, utc_now
from .director import Director, DirectorFailed
from .facings import direction
from .face_fix import (MAX_FACE_CANDIDATES, MIN_EDIT_FACE_SIDE, face_candidate_images, face_edit_region,
                       face_fix_snapshot, fix_prompt, fix_roles, follow_up_swap_roles, local_face_fix_prompt,
                       marked_face_fix_prompt, save_face_markup)
from .face_parse import FaceParseError, FaceParser
from .generator import GeneratorError, ImageGenerator, OutcomeKind
from .face_swap import (FaceSources, FaceSwapError, FaceSwapper, ScoreItem, create_face_swapper,
                        face_swap_applied_snapshot, face_swap_snapshot, single_person_score, FACE_SWAP_WEIGHT)
from .api88 import size_problem
from .models import DEFAULT_MODEL, get_model, provider_for
from .photo_prep import detect_photo_faces, exposure_corrected
from .prompts import (DETAIL_SHOT, POSE_BY_ID, STYLE_ART_ASPECT_RATIO, STYLE_ART_COMBINE_ASPECT_RATIO, style_art_combine_prompt,
                      style_art_version,
                      STYLING_ASPECT_RATIO, compose_look_prompt, uses_light_reference, is_faceless_shot, style_art_product_prompt,
                      style_art_scene_prompt, style_art_spatial_brief, placed_art_combine_prompt)
from .storage import asset_path, jpeg_copy, save_image, save_room_area_image, save_style_art_image
from .rooms import area_image, get_room, room_image_version, room_placed
from .style_art import (PLACED_ART_ASPECT_RATIO, STYLE_ART_4K_MIN_PIXELS, STYLE_ART_SHOT_LONG_EDGE, art_area, art_sources,
                        art_files_present, art_pending, canonical_props, current_style_art, failed_style_art,
                        marked_style_art_scene, master_source, outfit_product_image, project_art_asset, shared_product,
                        source_key, style_art_master_resolution)
from .styling import (side_by_side, auto_select, auto_select_makeup, backfill_shared_looks, find_side_look, side_look_key,
                      makeup_style_of, sync_makeup_looks, task_face_swap_reference_ids, uploaded_asset_id)
from .retouch import candidate_retouch_settings
from .regional_edit import (MARKUP_MODELS, RegionalEdit, annotated_reference, crop_edit_inputs, crop_edit_prompt, paste_crop_result,
                             merge_crop_edit, png_result, prepare_crop_edit, regional_edit_prompt)

logger = logging.getLogger(__name__)
# The second picture of a makeup or retouch edit since V7.277 (scripts/build_makeup_light_reference.py).
LIGHT_REFERENCE = Path(__file__).parent / 'assets' / 'makeup_light_reference.png'
# Pictures per face-scoring run.
SCORE_CHUNK = 20
# Request limits lower than max_concurrency for some (service, model prefix) pairs; each model still counts on its own.
LANE_LIMITS = {('pptoken', 'gpt-image'): 2}
# How much less alike (ArcFace cosine similarity) an AI face fix may make a person before the original is kept (V7.5):
# small differences are measurement noise, not a worse face.
FACE_FIX_TOLERANCE = 0.02


class TaskStopped(Exception):
    """The user stopped the task while its request was out (V7.12): its result is not saved."""


class TaskManager:
    def __init__(self, config: Config, db: Database, generator: ImageGenerator, swapper: FaceSwapper | None = None,
                 stylist: ImageGenerator | None = None, *, director: Director | None = None):
        self.config = config
        self.db = db
        self.generator = generator
        self.director = director
        # Edits uploaded photos into looks (V5.0); the same image model unless a test injects another.
        self.stylist = stylist or generator
        self.swapper = swapper or create_face_swapper(config)
        self._face_parser = FaceParser()
        # One edit per side look: shots of a set run in parallel and wait for the first one to make it.
        self._styling_locks: dict[tuple, asyncio.Lock] = {}
        # Looks waiting for their likeness score against the uploaded photo.
        self._look_score_queue: list[str] = []
        # Makeup candidates (V7.8) waiting for theirs.
        self._makeup_score_queue: list[str] = []
        self._wake = asyncio.Event()
        self._stopping = False
        self._jobs: set[asyncio.Task] = set()
        self._face_jobs: set[asyncio.Task] = set()
        # Versions waiting for a face-similarity score; scored in the face lane when no swap is waiting.
        self._score_queue: list[str] = []
        self._dispatcher: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        # V7.272+: every (service, model) pair has its own number of running requests and its own rate-limit pause.
        self._job_lanes: dict[asyncio.Task, tuple[str, str]] = {}
        self._backoff: dict[tuple[str, str], float] = {}
        self._rate_limit_counts: dict[tuple[str, str], int] = {}

    def recover(self):
        with self.db.connect(write=True) as conn:
            conn.execute(
                "UPDATE generation_tasks SET status='waiting',error_code=NULL,error_message=NULL,started_at=NULL,finished_at=NULL "
                "WHERE status='running' AND regenerate_mode='face_swap'",
            )
            conn.execute(
                "UPDATE generation_tasks SET status='interrupted', error_code='interrupted_by_restart', "
                "error_message=?, finished_at=? WHERE status='running' AND (regenerate_mode IS NULL OR regenerate_mode<>'face_swap')",
                ('后端重启时这次请求还在进行，结果无法确认，可能已经扣费。重新生成可能产生额外费用', utc_now()),
            )
            conn.execute("UPDATE generation_tasks SET status='held' WHERE status='waiting' AND (regenerate_mode IS NULL OR regenerate_mode<>'face_swap')")
            conn.execute("UPDATE generation_tasks SET status='held' WHERE status='waiting' AND batch_id IN "
                         '(SELECT id FROM generation_batches WHERE paused_at IS NOT NULL)')
            # Look candidates: one still being edited may have been charged; queued ones never started.
            for table, noun in (('looks', '造型'), ('makeups', '妆容')):
                conn.execute(f"UPDATE {table} SET status='interrupted',error_code='interrupted_by_restart',error_message=?,finished_at=? "
                             "WHERE status='running'", (f'后端重启时这张{noun}还在生成，结果无法确认，可能已经扣费。重试可能产生额外费用', utc_now()))
                conn.execute(f"UPDATE {table} SET status='failed',error_code='not_started',error_message=?,finished_at=? "
                             "WHERE status='waiting'", (f'后端重启时这张{noun}还在排队，没有开始生成，可以直接重试', utc_now()))
            conn.execute("UPDATE style_arts SET status='interrupted',error_code='interrupted_by_restart',error_message=?,finished_at=? "
                         "WHERE status='running'", ('后端重启时这张服饰场景图还在生成，结果无法确认，可能已经扣费', utc_now()))
            conn.execute("UPDATE style_source_versions SET status='interrupted',error_message=?,finished_at=? WHERE status='running'",
                         ('后端重启时编辑仍在进行，可能已扣费。原版本未改变', utc_now()))
            conn.execute("UPDATE style_source_versions SET status='failed',error_message=?,finished_at=? WHERE status='waiting'",
                         ('后端重启时编辑尚未开始，可以重新提交', utc_now()))
        self.config.temp_dir.mkdir(parents=True, exist_ok=True)
        for path in self.config.temp_dir.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()

    async def start(self):
        self._loop = asyncio.get_running_loop()
        with self.db.connect(write=True) as conn:
            backfill_shared_looks(conn)
            # Rebuild pending state with the recovered queues; unavailable scoring must not keep clients polling.
            for table in ('photo_versions', 'looks', 'makeups'):
                conn.execute(f'UPDATE {table} SET face_score_pending=0 WHERE face_score_pending=1')
            if self.swapper.status['available']:
                # Pictures made before scoring existed, or whose scoring was cut short by a restart.
                self._score_queue = [row['id'] for row in conn.execute(
                    'SELECT version.id FROM photo_versions version '
                    'JOIN generation_tasks task ON task.id=version.generation_task_id '
                    "WHERE (version.face_scores IS NULL OR version.face_scores_basis IS NULL OR version.face_scores_basis<>'upload') "
                    'AND (task.moment_shot_size IS NULL OR task.moment_shot_size<>?) '
                    'ORDER BY version.created_at DESC', (DETAIL_SHOT,))]
                # A missing score of either model counts: the UI shows the chosen model's score only, so a picture
                # with only the other one looked unscored and was never queued again.
                self._look_score_queue = [row['id'] for row in conn.execute(
                    "SELECT id FROM looks WHERE status='ready' AND (face_score IS NULL OR lvface_face_score IS NULL) "
                    'AND discarded_at IS NULL ORDER BY created_at DESC')]
                self._makeup_score_queue = [row['id'] for row in conn.execute(
                    "SELECT id FROM makeups WHERE status='ready' AND (face_score IS NULL OR lvface_face_score IS NULL) "
                    'AND discarded_at IS NULL ORDER BY created_at DESC')]
                for table, ids in (('photo_versions', self._score_queue), ('looks', self._look_score_queue),
                                   ('makeups', self._makeup_score_queue)):
                    conn.executemany(f'UPDATE {table} SET face_score_pending=1 WHERE id=?', [(item_id,) for item_id in ids])
        self._dispatcher = asyncio.create_task(self._dispatch(), name='vowframe-scheduler')

    def _queue_face_score(self, conn, table: str, item_id: str):
        """Publish pending scoring atomically with the image becoming ready."""
        if not self.swapper.status['available']:
            return
        queue = {'photo_versions': self._score_queue, 'looks': self._look_score_queue,
                 'makeups': self._makeup_score_queue}[table]
        if item_id in queue:
            return  # already waiting (e.g. a swap's source queued with it)
        conn.execute(f'UPDATE {table} SET face_score_pending=1 WHERE id=?', (item_id,))
        queue.append(item_id)
        self._wake.set()

    def _finish_face_scoring(self, table: str, ids: list[str]):
        """A missing face or a failed measurement is finished too; a null score is not a queue state."""
        with self.db.connect(write=True) as conn:
            conn.executemany(f'UPDATE {table} SET face_score_pending=0 WHERE id=?', [(item_id,) for item_id in ids])

    def notify(self):
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    async def stop(self):
        self._stopping = True
        self._wake.set()
        if self._dispatcher:
            await self._dispatcher
        # Submitted requests are allowed to finish; never cancel a provider thread.
        if self._jobs or self._face_jobs:
            await asyncio.gather(*self._jobs, *self._face_jobs)

    def _claim_candidate(self, table: str, blocked=frozenset()):
        """Mark the oldest waiting candidate or source edit with room in its service/model lane as running."""
        with self.db.connect(write=True) as conn:
            for waiting in conn.execute(f"SELECT * FROM {table} WHERE status='waiting' ORDER BY created_at,rowid").fetchall():
                row = dict(waiting)
                if self._lane_key(table, row) in blocked:
                    continue
                changed = conn.execute(f"UPDATE {table} SET status='running' WHERE id=? AND status='waiting'", (row['id'],)).rowcount
                if changed:
                    return row
            return None

    def _claim(self, lane: str = 'generation', blocked=frozenset()):
        """The oldest waiting task of a lane whose service and model have room, now marked running."""
        with self.db.connect(write=True) as conn:
            if lane == 'face_swap':
                condition = "regenerate_mode='face_swap'"
            else:
                condition = "(regenerate_mode IS NULL OR regenerate_mode<>'face_swap')"
            waiting = conn.execute(
                f"SELECT * FROM generation_tasks WHERE status='waiting' AND {condition} "
                'AND batch_id IN (SELECT id FROM generation_batches WHERE paused_at IS NULL) '
                'ORDER BY created_at,rowid'
            ).fetchall()
            for row in waiting:
                task = dict(row)
                if lane != 'face_swap' and self._lane_key('generation_tasks', task) in blocked:
                    continue
                started = utc_now()
                changed = conn.execute(
                    "UPDATE generation_tasks SET status='running', started_at=?, finished_at=NULL "
                    "WHERE id=? AND status='waiting'", (started, task['id']),
                ).rowcount
                if changed:
                    return task
            return None

    def _lane_key(self, table: str, row: dict) -> tuple[str, str]:
        """(service, model) a waiting row is sent to. Each pair has its own request limit (max_concurrency).

        A task that runs several steps (a side look, then the style art, then the shot) is counted by the model of its
        own step, the one it was made with."""
        if table in ('looks', 'makeups'):
            service, default_model = self.db.get_edit_choice('look' if table == 'looks' else 'makeup')
            edit = json.loads(row['regional_edit_snapshot']) if row.get('regional_edit_snapshot') else {}
            return edit.get('provider') or row.get('provider') or service, row.get('model') or default_model
        if table == 'style_source_versions':
            return row['provider'], row['model']
        if row.get('regenerate_mode') == 'grade':
            return 'local', 'grade'  # a colour grade by lookup table calls no service
        snapshot = self._snapshot(row)
        model = snapshot.get('model') or self.db.get_default_model() or DEFAULT_MODEL
        known = get_model(model)
        service = snapshot.get('provider') or (provider_for(known, self.db.get_image_provider()) if known else self.db.get_image_provider())
        return service, model

    def _blocked_lanes(self) -> set[tuple[str, str]]:
        """Pairs that take no new request now: all their places are taken, or the service asked us to wait."""
        now = time.monotonic()
        counts: dict[tuple[str, str], int] = {}
        for lane in self._job_lanes.values():
            counts[lane] = counts.get(lane, 0) + 1
        blocked = {lane for lane, count in counts.items() if count >= self._lane_limit(lane)}
        return blocked | {lane for lane, until in self._backoff.items() if until > now}

    def _lane_limit(self, lane: tuple[str, str]) -> int:
        service, model = lane
        limits = [limit for (s, prefix), limit in LANE_LIMITS.items() if s == service and model.startswith(prefix)]
        return min([self.config.max_concurrency, *limits])

    def _back_off(self, lane: tuple[str, str], retry_after: float | None):
        """A rate limit pauses only the (service, model) pair that was limited."""
        count = self._rate_limit_counts[lane] = self._rate_limit_counts.get(lane, 0) + 1
        delay = retry_after
        if delay is None or not math.isfinite(delay) or delay < 0:
            delay = min(60.0, 2.0 ** min(count, 6))
        self._backoff[lane] = max(self._backoff.get(lane, 0.0), time.monotonic() + max(0.05, delay))

    def _spawn(self, coroutine, name: str, jobs: set, lane: tuple[str, str] | None = None):
        job = asyncio.create_task(coroutine, name=name)
        jobs.add(job)
        if lane is not None:
            self._job_lanes[job] = lane
        job.add_done_callback(lambda completed: self._job_done(completed, jobs))

    async def _dispatch(self):
        while not self._stopping:
            self._wake.clear()
            now = time.monotonic()
            delay = max((until - now for until in self._backoff.values()), default=0.0)
            try:
                while not self._stopping:
                    blocked = self._blocked_lanes()
                    # Candidates go first: the user is waiting on them before anything else can be shot; makeups
                    # before looks, since a bride's hair candidates are made on her selected makeup (V7.8).
                    makeup = self._claim_candidate('makeups', blocked)
                    if makeup is not None:
                        self._spawn(self._execute_makeup(makeup), f"makeup-{makeup['id']}", self._jobs, self._lane_key('makeups', makeup))
                        continue
                    look = self._claim_candidate('looks', blocked)
                    if look is not None:
                        self._spawn(self._execute_look(look), f"look-{look['id']}", self._jobs, self._lane_key('looks', look))
                        continue
                    source_edit = self._claim_candidate('style_source_versions', blocked)
                    if source_edit is not None:
                        self._spawn(self._execute_source_edit(source_edit), f"source-edit-{source_edit['id']}", self._jobs,
                                    self._lane_key('style_source_versions', source_edit))
                        continue
                    task = self._claim('generation', blocked)
                    if task is None:
                        break
                    self._spawn(self._execute(task), f"generate-{task['id']}", self._jobs, self._lane_key('generation_tasks', task))
                while len(self._face_jobs) < 1 and not self._stopping:
                    task = self._claim('face_swap')
                    if task is None:
                        break
                    self._spawn(self._execute_face_swap(task), f"face-swap-{task['id']}", self._face_jobs)
                if not self._face_jobs and self._makeup_score_queue and not self._stopping:
                    chunk, self._makeup_score_queue = self._makeup_score_queue[:SCORE_CHUNK], self._makeup_score_queue[SCORE_CHUNK:]
                    job = asyncio.create_task(self._execute_makeup_scoring(chunk), name='makeup-score')
                    self._face_jobs.add(job)
                    job.add_done_callback(lambda completed: self._job_done(completed, self._face_jobs))
                if not self._face_jobs and self._look_score_queue and not self._stopping:
                    chunk, self._look_score_queue = self._look_score_queue[:SCORE_CHUNK], self._look_score_queue[SCORE_CHUNK:]
                    job = asyncio.create_task(self._execute_look_scoring(chunk), name='look-score')
                    self._face_jobs.add(job)
                    job.add_done_callback(lambda completed: self._job_done(completed, self._face_jobs))
                if not self._face_jobs and self._score_queue and not self._stopping:
                    # One FaceFusion start per chunk; small chunks keep a waiting swap from queueing behind a long backlog.
                    chunk, self._score_queue = self._score_queue[:SCORE_CHUNK], self._score_queue[SCORE_CHUNK:]
                    job = asyncio.create_task(self._execute_scoring(chunk), name='face-score')
                    self._face_jobs.add(job)
                    job.add_done_callback(lambda completed: self._job_done(completed, self._face_jobs))
            except Exception:
                logger.exception('Task dispatch failed')
            # Notifications drive normal scheduling; polling also finds externally persisted work.
            timeout = min(max(delay, 0.01), 1.0) if delay > 0 else 1.0
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=timeout)
            except TimeoutError:
                pass

    def _job_done(self, job: asyncio.Task, jobs: set[asyncio.Task]):
        jobs.discard(job)
        self._job_lanes.pop(job, None)
        if not job.cancelled() and job.exception() is not None:
            logger.error('Task persistence failed', exc_info=job.exception())
        self._wake.set()

    async def _execute_source_edit(self, version: dict):
        version_id = version['id']
        try:
            source = Path(version['source_path'])
            annotation = asset_path(self.config, version['annotation_path'])
            content = await self._crop_edit(version['prompt'], source, annotation, version['model'], version['provider'])
            path = await asyncio.to_thread(save_style_art_image, self.config, version_id, 'source', content)
        except GeneratorError as exc:
            if exc.kind == OutcomeKind.RATE_LIMITED:
                self._back_off((version['provider'], version['model']), exc.retry_after)
            message = exc.message
        except Exception:
            logger.exception('Style source edit failed version=%s', version_id)
            message = '局部编辑失败，原版本未改变'
        else:
            with self.db.connect(write=True) as conn:
                conn.execute("UPDATE style_source_versions SET status='ready',image_path=?,finished_at=? WHERE id=?",
                             (path, utc_now(), version_id))
            return
        with self.db.connect(write=True) as conn:
            conn.execute("UPDATE style_source_versions SET status='failed',error_message=?,finished_at=? WHERE id=?",
                         (message, utc_now(), version_id))

    async def _execute(self, task: dict):
        if task['regenerate_mode'] in ('face_fix', 'hand_fix', 'wash', 'regional_edit', 'makeup'):
            await self._execute_face_fix(task)
            return
        if task['regenerate_mode'] == 'grade':
            await self._execute_grade(task)
            return
        snapshot = self._snapshot(task)
        model = snapshot.get('model') or self.db.get_default_model() or DEFAULT_MODEL
        references = json.loads(task['reference_image_ids'])
        if snapshot.get('styling') and not self._styling_done(references, snapshot):
            # A V4.0 task that never got its styled photos: that automatic per-style styling is retired (V5.0).
            self._fail(task, 'styling_retired', '旧版造型流程已停用，请先选好造型，再重新生成样片')
            return
        generation_prompt = task['prompt']
        if snapshot.get('photo_prompt_language') == 'en':
            try:
                if not snapshot.get('english_prompt'):
                    snapshot['english_prompt'] = await self._translate_image_prompt(generation_prompt)
                    task = {**task, 'model_config_snapshot': json.dumps(snapshot, ensure_ascii=False)}
                    with self.db.connect(write=True) as conn:
                        updated = conn.execute("UPDATE generation_tasks SET model_config_snapshot=? WHERE id=? AND status='running'",
                                               (task['model_config_snapshot'], task['id']))
                        if not updated.rowcount:
                            return
                generation_prompt = snapshot['english_prompt']
            except DirectorFailed as error:
                self._fail(task, 'prompt_translation_failed', f'生图提示词翻译失败。{error.reason}')
                return
        if snapshot.get('looks'):
            try:
                references = await self._side_looks(task, references, snapshot, model)
                references = await self._attach_style_art(task, references, snapshot, model)
                task = {**task, 'reference_image_ids': json.dumps(references)}
            except GeneratorError as error:
                self._handle_generator_error(task, error)
                return
            except FileNotFoundError:
                logger.exception('Looks unavailable for task %s', task['id'])
                self._fail(task, 'reference_missing', '参考照片文件缺失或无法读取，请重新上传后重试')
                return
            except OSError:
                logger.exception('Side look storage failed for task %s', task['id'])
                self._fail(task, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}', hold=True)
                return
            except Exception:
                logger.exception('Unexpected side look or style art failure for task %s', task['id'])
                self._fail(task, 'generation_failed', '侧面造型照或服饰场景图生成失败，请稍后重试')
                return
        try:
            with self.db.connect() as conn:
                images = []
                for asset_id in references:
                    row = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
                    if row is None:
                        raise FileNotFoundError(f'Reference asset missing: {asset_id}')
                    path = asset_path(self.config, row['file_path'])
                    if not path.is_file():
                        raise FileNotFoundError(path)
                    images.append(path)
        except Exception:
            logger.exception('Reference images unavailable for task %s', task['id'])
            self._fail(task, 'reference_missing', '参考照片文件缺失或无法读取，请重新上传后重试')
            return

        if snapshot.get('paired_looks') and len(images) >= 2:
            # V7.41: the two looks go as one picture, the bride on the left (the prompt was written for it).
            # V7.43: two or more side looks go as one more picture, in reference order (prompts.pair_looks).
            slots = snapshot.get('reference_slots') or []
            sides = [index for index, slot in enumerate(slots) if slot is not None and slot[1] != 'front'] \
                if snapshot.get('paired_sides') else []
            try:
                self.config.temp_dir.mkdir(parents=True, exist_ok=True)
                merged = [await asyncio.to_thread(side_by_side, images[:2], self.config.temp_dir / f"{task['id']}-looks.jpg")]
                if len(sides) >= 2:
                    merged.append(await asyncio.to_thread(side_by_side, [images[index] for index in sides],
                                                          self.config.temp_dir / f"{task['id']}-sides.jpg"))
                    sides_set = set(sides)
                    images = [*merged, *(image for index, image in enumerate(images[2:], 2) if index not in sides_set)]
                else:
                    images = [*merged, *images[2:]]
            except OSError:
                logger.exception('Paired looks picture failed for task %s', task['id'])
                self._fail(task, 'reference_missing', '参考照片文件缺失或无法读取，请重新上传后重试')
                return

        # Stopped while its side looks were made (V7.12): never send the paid shot request.
        with self.db.connect() as conn:
            if conn.execute('SELECT status FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()['status'] != 'running':
                logger.info('Task %s stopped before its request', task['id'])
                return
        try:
            aspect_ratio = snapshot.get('aspect_ratio') or self.config.aspect_ratio
            started = time.monotonic()
            logger.info('Generation request started model=%s task_id=%s', model, task['id'])
            try:
                # 2026-11-16: the GPT tier recorded when the task was made; older tasks use the Settings one.
                tier = {'quality': snapshot['gpt_quality']} if snapshot.get('gpt_quality') else {}
                # 2026-11-18: the service recorded when the task was made (the preview's or photo's in Settings).
                if snapshot.get('provider'):
                    tier['provider'] = snapshot['provider']
                if snapshot.get('resolution'):
                    tier['resolution'] = snapshot['resolution']
                content = await asyncio.to_thread(self.generator.generate_image, images, generation_prompt, model,
                                                  aspect_ratio, **tier)
            finally:
                if snapshot.get('paired_looks'):
                    (self.config.temp_dir / f"{task['id']}-looks.jpg").unlink(missing_ok=True)
                    (self.config.temp_dir / f"{task['id']}-sides.jpg").unlink(missing_ok=True)
            size_warning = self._size_warning(content, model, aspect_ratio, f"task_id={task['id']}",
                                              snapshot.get('resolution'))
            logger.info('Generation request succeeded model=%s task_id=%s elapsed_seconds=%.3f',
                        model, task['id'], time.monotonic() - started)
        except GeneratorError as error:
            self._handle_generator_error(task, error)
            return
        except Exception:
            logger.exception('Unexpected generator failure for task %s', task['id'])
            self._fail(task, 'generation_failed', '图片生成失败，请稍后重试')
            return

        try:
            asset_id = new_id()
            relative_path = await asyncio.to_thread(save_image, self.config, task['project_id'], asset_id, content)
            self._commit_result(task, asset_id, relative_path, size_warning=size_warning)
            self._rate_limit_counts.pop(self._lane_key('generation_tasks', task), None)
        except TaskStopped:
            logger.info('Result discarded for stopped task %s', task['id'])
        except OSError:
            logger.exception('Image storage failed for task %s', task['id'])
            self._fail(task, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}', hold=True)
        except Exception:
            logger.exception('Result persistence failed for task %s', task['id'])
            self._fail(task, 'save_failed', '生成结果保存失败，请检查本地数据后重试', hold=True)

    @staticmethod
    def _snapshot(task: dict) -> dict:
        try:
            snapshot = json.loads(task['model_config_snapshot'])
        except (TypeError, ValueError):
            return {}
        return snapshot if isinstance(snapshot, dict) else {}

    async def _translate_image_prompt(self, prompt: str, target_language: str = 'en') -> str:
        if self.director is None:
            raise DirectorFailed('请先配置 AI 导演的文字服务')
        options = {'target_language': target_language} if target_language != 'en' else {}
        return await asyncio.to_thread(self.director.translate_image_prompt, prompt, **options)

    async def _localized_edit_prompt(self, prompt: str, language: str, label: str, *, source_language: str = 'zh') -> str:
        if language in ('default', source_language):
            return prompt
        try:
            return await self._translate_image_prompt(prompt, language)
        except DirectorFailed as error:
            raise GeneratorError(OutcomeKind.REJECTED, f'{label}提示词翻译失败。{error.reason}',
                                 error_code='prompt_translation_failed') from error

    def _styling_done(self, references: list, snapshot: dict) -> bool:
        """Whether a V4.0 task already holds styled photos for all its people's photos."""
        with self.db.connect() as conn:
            for asset_id, slot in zip(references, snapshot.get('reference_slots') or []):
                if slot is None:
                    continue
                row = conn.execute('SELECT asset_type FROM image_assets WHERE id=?', (asset_id,)).fetchone()
                if row is None or row['asset_type'] != 'styled':
                    return False
        return True

    async def _side_looks(self, task: dict, references: list, snapshot: dict, model: str) -> list:
        """Replace each side photo among the references by its side look, editing the ones not made yet.

        The fronts are the task's looks from the start. The task then records the side looks it used, so
        replaying it reuses them.
        """
        looks = snapshot['looks']
        result = list(references)
        for index, (asset_id, slot) in enumerate(zip(references, snapshot.get('reference_slots') or [])):
            if slot is None or slot[1] == 'front':
                continue
            with self.db.connect() as conn:
                asset = conn.execute('SELECT asset_type FROM image_assets WHERE id=?', (asset_id,)).fetchone()
            if asset is None:
                raise FileNotFoundError(f'Reference asset missing: {asset_id}')
            if asset['asset_type'] != 'styled':
                # 2026-11-13: a side look is a look: the look step's model, not the shot's.
                result[index] = await self._side_look(task, looks[slot[0]], slot[1], asset_id,
                                                      self.db.get_edit_choice('look')[1],
                                                      snapshot.get('styling_prompt_language', 'default'))
        if result != references:
            with self.db.connect(write=True) as conn:
                conn.execute('UPDATE generation_tasks SET reference_image_ids=? WHERE id=?', (json.dumps(result), task['id']))
        return result

    async def _side_look(self, task: dict, parent_id: str, facing: str, source_id: str, model: str, language: str) -> str:
        """The side look made from this side photo and front look; edited now when there is none yet.
        facing: the slot's side facing (V7.48: a full side too); the row keeps its direction."""
        angle = direction(facing)
        with self.db.connect() as conn:
            key = side_look_key(conn, parent_id, angle, source_id)  # shared by every look row on one image (V7.31)
        lock = self._styling_locks.setdefault(key, asyncio.Lock())
        async with lock:
            with self.db.connect() as conn:
                existing = find_side_look(conn, parent_id, angle, source_id)
                if existing and self._asset_file(conn, existing) is not None:
                    return existing
                parent = conn.execute('SELECT * FROM looks WHERE id=?', (parent_id,)).fetchone()
                if parent is None or parent['image_asset_id'] is None:
                    raise FileNotFoundError(f'Look missing for task {task["id"]}')
                # V7.46: the side photo alone; the front look's styling comes from the same words, not its picture.
                paths = [self._asset_file(conn, source_id)]
            if existing:
                # The side look's file is gone (e.g. the data folder was cleaned up): retire it and edit again.
                logger.warning('Side look file missing, styling again task_id=%s asset_id=%s', task['id'], existing)
                with self.db.connect(write=True) as conn:
                    conn.execute("UPDATE looks SET discarded_at=? WHERE image_asset_id=? AND discarded_at IS NULL",
                                 (utc_now(), existing))
            if None in paths:
                raise FileNotFoundError(f'Photo to style missing for task {task["id"]}')
            prompt = compose_look_prompt(parent['role'], parent['hairstyle_id'], parent['makeup_level'],
                                         style_id=makeup_style_of(parent), facing=facing, jewelry_id=parent['jewelry_id'],
                                         retouch_settings=candidate_retouch_settings(parent) if parent['retouch_settings'] is not None else None,
                                         model_id=model, remove_glasses=bool(parent['remove_glasses']),
                                         keep_makeup=bool(parent['makeup_skipped']), color_id=parent['makeup_color'])
            content = await self._edit_side_look(paths, prompt, model, f"task_id={task['id']} angle={angle}", language)
            asset_id, side_id = new_id(), new_id()
            relative_path = await asyncio.to_thread(save_image, self.config, task['project_id'], asset_id, content)
            now = utc_now()
            with self.db.connect(write=True) as conn:
                conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at,source_asset_id) '
                             "VALUES (?,?,?,'styled',?,?)", (asset_id, task['project_id'], relative_path, now, source_id))
                conn.execute(
                    'INSERT INTO looks (id,project_id,person,role,style_id,angle,parent_look_id,hairstyle_id,hair_length,makeup_color,'
                    'makeup_level,source_asset_id,styling_version,status,model,prompt,image_asset_id,created_at,finished_at,makeup_style_id,retouch_settings,'
                    'remove_glasses,makeup_skipped,hair_skipped,prompt_language) '
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'ready',?,?,?,?,?,?,?,?,?,?,?)",
                    (side_id, task['project_id'], parent['person'], parent['role'], parent['style_id'], angle, parent_id, parent['hairstyle_id'],
                     parent['hair_length'], parent['makeup_color'], parent['makeup_level'], source_id, parent['styling_version'],
                     model, prompt, asset_id, now, now, parent['makeup_style_id'], parent['retouch_settings'], parent['remove_glasses'],
                     parent['makeup_skipped'], parent['hair_skipped'], language))
                self._queue_face_score(conn, 'looks', side_id)
            return asset_id

    async def _attach_style_art(self, task: dict, references: list, snapshot: dict, model: str) -> list:
        """Add the style art to a task made before it was ready (V7.33), making the art now if no task did yet.
        The task then records it, so replaying the task reuses it."""
        if not art_pending(references, snapshot):
            return references
        wanted = snapshot['style_art']
        art = await self.ensure_style_art(wanted['style'], wanted['outfit'],
                                          room=wanted.get('room'), area=wanted.get('area'),
                                          props=wanted.get('props', ''), requested_at=task['created_at'],
                                          use_master=bool(wanted.get('master_resolution')),
                                          sources=(wanted.get('scene_source_version_id'), wanted.get('product_source_version_id')),
                                          prompt_language=snapshot.get('style_art_prompt_language',
                                                                       snapshot.get('photo_prompt_language', 'zh')))
        # V7.238 (user: 只按画幅裁 能不不裁；不裁): the fused art goes to the shot whole (3:2), not cut to the
        # shot's aspect ratio.
        with self.db.connect(write=True) as conn:
            asset_id = project_art_asset(conn, task['project_id'], art, utc_now())
            result = [*references, asset_id]
            conn.execute('UPDATE generation_tasks SET reference_image_ids=? WHERE id=?', (json.dumps(result), task['id']))
        return result

    async def ensure_style_art(self, style_id: str, outfit_id: str, *, room: str | None = None,
                               area: int | None = None, props=(), fresh: bool = False,
                               prompt_language: str, requested_at: str | None = None, use_master: bool = True,
                               sources=(None, None)) -> dict:
        """Combine the outfit picture and empty scene, generating missing inputs if needed.

        Waiting shots share one result, and retries reuse inputs saved before the failure.
        A room uses its main picture (V7.279: an angle area its own picture) and shares the outfit picture with other
        rooms even on a fresh combine.
        """
        sources = art_sources(style_id, room, area, sources)
        area = art_area(style_id, room, area)  # V7.50: one art per room, of its main picture; V7.279: or per angle
        placed = room_placed(style_id, room)
        props = '' if placed else canonical_props(props)
        master_resolution = style_art_master_resolution(style_id, outfit_id, room) if use_master else None
        what = f'{style_id} {room}' if room is not None else style_id
        lock = self._styling_locks.setdefault(('style_art', style_id, outfit_id, room, area, props, master_resolution, sources), asyncio.Lock())
        requested_at = requested_at or utc_now()
        async with lock:
            with self.db.connect(write=True) as conn:
                art = None if fresh else current_style_art(conn, style_id, outfit_id, room, area, props,
                                                           use_master=use_master, sources=sources)
                if art is not None and art_files_present(self.config, art):
                    return dict(art)
                if art is not None:
                    logger.warning('Style art files missing, making it again style_id=%s art_id=%s', style_id, art['id'])
                    conn.execute('UPDATE style_arts SET discarded_at=? WHERE id=?', (utc_now(), art['id']))
                # Steps a failed attempt finished are reused, unless the user asked for a new art.
                earlier = None if fresh else failed_style_art(conn, style_id, outfit_id, room, area, props,
                                                              use_master=use_master, sources=sources)
                if placed and earlier and earlier['finished_at'] and earlier['finished_at'] >= requested_at:
                    # Shots already queued for a failed combine share that failure. Explicit retries have a new timestamp.
                    raise GeneratorError(OutcomeKind.REJECTED, earlier['error_message'], error_code=earlier['error_code'])
                art_id = new_id()
                kept = {column: earlier[column] if earlier and earlier[column] and asset_path(self.config, earlier[column]).is_file() else None
                        for column in ('product_path', 'scene_path')}
                if room is not None and not master_resolution and sources[1] is None:
                    kept['product_path'] = shared_product(conn, self.config, outfit_id)
                for kind, version_id in zip(('scene', 'product'), sources, strict=True):
                    if version_id is None:
                        continue
                    key = source_key(style_id, outfit_id, room, kind, use_master)
                    version = conn.execute("SELECT image_path FROM style_source_versions WHERE id=? AND source_key=? AND status='ready'",
                                           (version_id, key)).fetchone()
                    if version is None or not asset_path(self.config, version['image_path']).is_file():
                        raise GeneratorError(OutcomeKind.REJECTED, '已记录的素材版本文件缺失，请检查素材版本',
                                             error_code='style_source_missing')
                    kept[f'{kind}_path'] = version['image_path']
                source_choice = self.db.get_edit_choice('style_art')
                combine_choice = self.db.get_edit_choice('style_art_combine')
                aspect = PLACED_ART_ASPECT_RATIO if placed else STYLE_ART_COMBINE_ASPECT_RATIO
                conn.execute("INSERT INTO style_arts (id,style_id,outfit_id,art_version,status,model,product_path,scene_path,created_at,"
                             "room_id,area,scene_version,aspect_ratio,props,master_resolution,scene_source_version_id,product_source_version_id) "
                             "VALUES (?,?,?,?,'running',?,?,?,?,?,?,?,?,?,?,?,?)",
                             (art_id, style_id, outfit_id, style_art_version(outfit_id), combine_choice[1], kept['product_path'], kept['scene_path'], utc_now(),
                              room, area, room_image_version(style_id, room) if room is not None else None, aspect, props,
                              master_resolution, *sources))
            try:
                paths = {}
                if room is not None and not kept['scene_path']:
                    # The room's main picture (or the angle's own) is the empty scene: copied into the art's folder.
                    scene = area_image(style_id, room, area)
                    content = await asyncio.to_thread(scene.read_bytes)
                    kept['scene_path'] = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'scene', content)
                    with self.db.connect(write=True) as conn:
                        conn.execute('UPDATE style_arts SET scene_path=? WHERE id=?', (kept['scene_path'], art_id))
                if not kept['product_path']:
                    # The first art of an outfit makes its outfit picture; arts of the outfit's other rooms made at the
                    # same time wait for it and take it, rather than each making clothes of their own.
                    async with self._styling_locks.setdefault(('style_art_product', outfit_id, master_resolution), asyncio.Lock()):
                        if room is not None and not master_resolution:
                            with self.db.connect() as conn:
                                kept['product_path'] = shared_product(conn, self.config, outfit_id)
                        if not kept['product_path']:
                            content = await self._outfit_picture(outfit_id, source_choice, what, prompt_language,
                                                                 use_master=bool(master_resolution))
                            kept['product_path'] = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'product', content)
                        with self.db.connect(write=True) as conn:
                            conn.execute('UPDATE style_arts SET product_path=? WHERE id=?', (kept['product_path'], art_id))
                paths['product_path'] = kept['product_path']
                if kept['scene_path']:
                    paths['scene_path'] = kept['scene_path']
                else:
                    content = await self._style_art_request([], style_art_scene_prompt(style_id), source_choice, f'{what} scene',
                                                            prompt_language=prompt_language)
                    paths['scene_path'] = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'scene', content)
                    with self.db.connect(write=True) as conn:
                        conn.execute('UPDATE style_arts SET scene_path=? WHERE id=?', (paths['scene_path'], art_id))
                if placed:
                    combined = await self._combine_placed_art(outfit_id, paths, combine_choice, what, style_id, room,
                                                              resolution=master_resolution or '2K')
                else:
                    combined = await self._combine_legacy_art(art_id, style_id, room, outfit_id, props, paths, combine_choice,
                                                              what, aspect, prompt_language, area=area)
                shot_reference_path = None
                if master_resolution:
                    reference = await asyncio.to_thread(self._master_shot_reference, combined)
                    shot_reference_path = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'art_2k', reference)
                image_path = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'art',
                                                     combined if master_resolution else await asyncio.to_thread(jpeg_copy, combined))
            except GeneratorError as error:
                self._style_art_failed(art_id, error.error_code, error.message)
                if placed and error.kind in (OutcomeKind.NOT_SENT, OutcomeKind.RATE_LIMITED):
                    raise GeneratorError(OutcomeKind.REJECTED, error.message, error_code=error.error_code) from error
                raise
            except BaseException:
                self._style_art_failed(art_id, 'generation_failed', '服饰场景图生成失败，请稍后重试')
                raise
            with self.db.connect(write=True) as conn:
                conn.execute("UPDATE style_arts SET status='ready',image_path=?,shot_reference_path=?,finished_at=? WHERE id=?",
                             (image_path, shot_reference_path, utc_now(), art_id))
                if fresh:
                    conn.execute('UPDATE style_arts SET discarded_at=? WHERE style_id=? AND outfit_id=? AND room_id IS ? AND area IS ? '
                                 'AND props=? AND master_resolution IS ? AND scene_source_version_id IS ? '
                                 'AND product_source_version_id IS ? AND id<>? AND discarded_at IS NULL',
                                 (utc_now(), style_id, outfit_id, room, area, props, master_resolution, *sources, art_id))
                return dict(conn.execute('SELECT * FROM style_arts WHERE id=?', (art_id,)).fetchone())

    async def _combine_legacy_art(self, art_id, style_id, room, outfit_id, props, paths, combine_choice, what, aspect,
                                  prompt_language, *, area: int | None = None):
        scene_scale = 0.6
        inputs = []
        for column, name, scale in (('product_path', 'product_ref', None), ('scene_path', 'scene_ref', scene_scale)):
            content = await asyncio.to_thread(asset_path(self.config, paths[column]).read_bytes)
            copy = await asyncio.to_thread(jpeg_copy, content, scale=scale)
            inputs.append(asset_path(self.config, await asyncio.to_thread(save_style_art_image, self.config, art_id, name, copy)))
        try:
            if self.director is None:
                raise DirectorFailed('请先配置 AI 导演的文字服务')
            points = await asyncio.to_thread(self.director.plan_style_art, inputs[1], inputs[0],
                                             style_art_spatial_brief(style_id, room, area))
        except DirectorFailed as error:
            raise GeneratorError(OutcomeKind.REJECTED, f'服饰场景选位失败。{error.reason}',
                                 error_code='style_art_placement_failed') from error
        marked = await asyncio.to_thread(marked_style_art_scene, inputs[1], points)
        marked_path = await asyncio.to_thread(save_style_art_image, self.config, art_id, 'placement_ref', marked)
        inputs.append(asset_path(self.config, marked_path))
        # V7.52: the art has one shape, whatever the scene's (V7.49 gave it the scene's, 16:9 for a room); 4:3 since V7.141.
        combine_prompt = style_art_combine_prompt(style_id, model_id=combine_choice[1], room=room, props=props, outfit_id=outfit_id,
                                                  area=area)
        return await self._style_art_request(inputs, combine_prompt, combine_choice, f'{what} combine',
                                             aspect, prompt_language=prompt_language)

    async def _combine_placed_art(self, outfit_id: str, paths: dict, combine_choice: tuple[str, str], what: str,
                                  style_id: str, room: str, *, resolution: str) -> bytes:
        """Send both pictures as they are, using the room's staging to place the outfits."""
        product = asset_path(self.config, paths['product_path'])
        scene = asset_path(self.config, paths['scene_path'])
        staging = get_room(style_id, room).areas[0].staging
        return await self._style_art_request(
            [scene, product], placed_art_combine_prompt(staging, outfit_id), combine_choice, f'{what} placed',
            PLACED_ART_ASPECT_RATIO, prompt_language='default', resolution=resolution,
        )

    @staticmethod
    def _master_shot_reference(content: bytes) -> bytes:
        with Image.open(io.BytesIO(content)) as picture:
            if picture.width * picture.height < STYLE_ART_4K_MIN_PIXELS:
                raise GeneratorError(OutcomeKind.REJECTED, f'服饰场景合成未返回 4K 图片（{picture.width}×{picture.height}）',
                                     error_code='style_art_master_too_small')
            scale = STYLE_ART_SHOT_LONG_EDGE / max(picture.size)
        return jpeg_copy(content, quality=95, scale=scale)

    async def _outfit_picture(self, outfit_id: str, choice: tuple[str, str], what: str, prompt_language: str,
                              *, use_master: bool = False) -> bytes:
        checked = outfit_product_image(outfit_id)
        if use_master:
            if checked is None:
                raise FileNotFoundError(outfit_id)
            checked = master_source(checked)
        if checked is not None:
            return await asyncio.to_thread(checked.read_bytes)
        return await self._style_art_request([], style_art_product_prompt(outfit_id), choice, f'{what} product',
                                             prompt_language=prompt_language)

    async def _style_art_request(self, images: list, prompt: str, choice: tuple[str, str], what: str,
                                 aspect_ratio: str = STYLE_ART_ASPECT_RATIO, *, prompt_language: str,
                                 resolution: str | None = None, quality: str | None = None) -> bytes:
        prompt = await self._localized_edit_prompt(prompt, prompt_language, '服饰场景图')
        provider, model = choice
        started = time.monotonic()
        logger.info('Style art request started model=%s %s aspect=%s provider=%s', model, what, aspect_ratio, provider)
        options = {'resolution': resolution, 'quality': quality} if resolution else {}
        content = await asyncio.to_thread(self.stylist.generate_image, images, prompt, model, aspect_ratio,
                                          provider=provider, **options)
        logger.info('Style art request succeeded model=%s %s elapsed_seconds=%.3f', model, what, time.monotonic() - started)
        return content

    def _style_art_failed(self, art_id: str, code: str, message: str):
        with self.db.connect(write=True) as conn:
            conn.execute("UPDATE style_arts SET status='failed',error_code=?,error_message=?,finished_at=? WHERE id=?",
                         (code, message, utc_now(), art_id))

    def request_style_art(self, style_id: str, outfit_id: str, room: str | None = None, area: int | None = None,
                          props=(), *, sources=(None, None)):
        """Make the style's art (of a room area, V7.34) again in the background (the user asked for it); a failure
        stays on its row."""
        prompt_language = self.db.get_prompt_language('style_art_prompt_language')

        async def run():
            try:
                await self.ensure_style_art(style_id, outfit_id, room=room, area=area, props=props, fresh=True,
                                            prompt_language=prompt_language, sources=sources)
            except Exception:
                logger.warning('Style art failed style_id=%s', style_id, exc_info=True)
        future = asyncio.run_coroutine_threadsafe(run(), self._loop)
        return future

    def _size_warning(self, content: bytes, model: str, aspect_ratio: str, what: str,
                      resolution: str | None = None) -> str | None:
        """The service returned another size than requested; the picture is kept, and the problem is logged."""
        if self.config.generator == 'mock':
            return None
        problem = size_problem(content, model, aspect_ratio, resolution or self.config.resolution)
        if problem is not None:
            logger.warning('Image size mismatch model=%s %s: %s', model, what, problem)
        return problem

    async def _look_edit(self, look: dict, images: list, prompt: str, model: str, step: str, kind: str = 'look') -> bytes:
        """An edit of a look, or of a makeup (kind 'makeup'), sent to that step's service in Settings (2026-11-13)."""
        prompt = await self._localized_edit_prompt(prompt, look['prompt_language'], '造型',
                                                   source_language='en' if step == 'hair' else 'zh')
        started = time.monotonic()
        logger.info('Look request started model=%s look_id=%s step=%s', model, look['id'], step)
        provider = look.get('provider') or self.db.get_edit_provider(kind)
        content = await asyncio.to_thread(self.stylist.generate_image, images, prompt, model, STYLING_ASPECT_RATIO,
                                          **({'provider': provider} if provider else {}))
        self._size_warning(content, model, STYLING_ASPECT_RATIO, f"look_id={look['id']} step={step}")
        logger.info('Look request succeeded model=%s look_id=%s step=%s elapsed_seconds=%.3f',
                    model, look['id'], step, time.monotonic() - started)
        return content

    async def _save_look_image(self, look: dict, content: bytes) -> str:
        asset_id = new_id()
        relative_path = await asyncio.to_thread(save_image, self.config, look['project_id'], asset_id, content)
        with self.db.connect(write=True) as conn:
            conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at,source_asset_id) '
                         "VALUES (?,?,?,'styled',?,?)", (asset_id, look['project_id'], relative_path, utc_now(), look['source_asset_id']))
        return asset_id

    async def _edit_candidate_region(self, candidate: dict, model: str) -> bytes:
        snapshot = json.loads(candidate['regional_edit_snapshot'])
        if snapshot.get('operation') == 'face_fix':
            return await self._edit_candidate_face(snapshot, model)
        kind = snapshot['annotation_kind']
        with self.db.connect() as conn:
            source = self._asset_file(conn, snapshot['source_asset_id'])
            annotation = self._asset_file(conn, snapshot['annotation_asset_id']) if kind != 'text' else None
            reference_id = snapshot.get('reference_asset_id')
            reference = self._asset_file(conn, reference_id) if reference_id else None
        if source is None or (kind != 'text' and annotation is None) or (reference_id and reference is None):
            raise GeneratorError(OutcomeKind.REJECTED, '原图或标记文件缺失，无法局部编辑', error_code='reference_missing')
        return await self._regional_edit_image(source, annotation, snapshot['prompt'], model, snapshot['aspect_ratio'],
                                               kind, {'provider': snapshot['provider']}, reference)

    async def _edit_candidate_face(self, snapshot: dict, model: str) -> bytes:
        with self.db.connect() as conn:
            source = self._asset_file(conn, snapshot['source_asset_id'])
            reference = self._asset_file(conn, snapshot['reference_asset_id'])
        if source is None or reference is None:
            raise GeneratorError(OutcomeKind.REJECTED, '候选图或原始裁剪照片缺失，无法修脸', error_code='reference_missing')
        picture, faces = await asyncio.to_thread(self._face_fix_candidates, source)
        if len(faces) != 1:
            raise GeneratorError(OutcomeKind.REJECTED, '候选图需要有一张清晰的单人人脸，无法确认修脸位置',
                                 error_code='face_not_found')
        try:
            region = await asyncio.to_thread(face_edit_region, picture, faces, 0, self._face_parser)
        except FaceParseError as error:
            raise GeneratorError(OutcomeKind.REJECTED, str(error), error_code=error.code) from error
        if region.getbbox() is None:
            raise GeneratorError(OutcomeKind.REJECTED, '无法分离清晰的脸部区域，请换一张候选图', error_code='face_not_found')
        crop = await asyncio.to_thread(prepare_crop_edit, picture, region)
        with tempfile.TemporaryDirectory(prefix='vowframe-styling-face-') as folder:
            clean, marked = Path(folder) / 'crop.png', Path(folder) / 'crop-marked.png'
            clean.write_bytes(crop.clean)
            marked.write_bytes(crop.marked)
            extra = {'provider': snapshot['provider'], 'resolution': snapshot['resolution']}
            if snapshot.get('gpt_quality'):
                extra['quality'] = snapshot['gpt_quality']
            content = await asyncio.to_thread(self.generator.generate_image, [clean, marked, reference],
                                              snapshot['prompt'], model, snapshot['aspect_ratio'], **extra)
        try:
            await asyncio.to_thread(merge_crop_edit, picture, region, crop.box, content, face_edit=True)
        except ValueError as error:
            raise GeneratorError(OutcomeKind.REJECTED, str(error), error_code='invalid_edit_result') from error
        output = io.BytesIO()
        picture.save(output, 'PNG')
        return output.getvalue()

    async def _execute_look(self, look: dict):
        """Edit an uploaded photo into a look candidate the user asked for, kept as it comes back (V7.0).

        Looks made before V7.22 for the groom are one edit (hair and grooming); since then his front look is two, as
        the bride's, on his selected retouched photo. The bride's front look is two (V7.5): makeup, skin and
        background on the uploaded photo, then only the hair on that made-up photo; a retry after a failed hair edit
        starts from the saved made-up photo. Since V7.8 the made-up photo is the style's selected makeup candidate,
        given to the look when it is created, so the look itself is only the hair edit. Likeness scores then pick the
        most similar look of its style.
        """
        if look['angle'] != 'front':
            await self._execute_side_look(look)
            return
        model = look['model'] or self.db.get_edit_choice('look')[1]
        with self.db.connect() as conn:
            source = self._asset_file(conn, look['source_asset_id'])
            makeup = self._asset_file(conn, look['makeup_asset_id']) if look['makeup_asset_id'] else None
        if source is None:
            self._fail_look(look, 'reference_missing', '这个人的照片文件缺失或无法读取，请重新上传后重试')
            return
        if not look['regional_edit_snapshot'] and look['makeup_id'] and makeup is None:
            # Never make the makeup again here: the look's hair candidates are meant to share this one.
            self._fail_look(look, 'reference_missing', '这套造型用的妆容图片缺失，请重新生成妆容后再做发型')
            return
        try:
            if look['regional_edit_snapshot']:
                content = await self._edit_candidate_region(look, model)
            elif look['hair_prompt']:
                if makeup is None:
                    content = await self._look_edit(look, [source], look['prompt'], model, 'makeup')
                    makeup_id = await self._save_look_image(look, content)
                    with self.db.connect(write=True) as conn:
                        conn.execute('UPDATE looks SET makeup_asset_id=?,makeup_face_score=NULL WHERE id=?', (makeup_id, look['id']))
                        makeup = self._asset_file(conn, makeup_id)
                content = await self._look_edit(look, [makeup], look['hair_prompt'], model, 'hair')
            else:
                content = await self._look_edit(look, [source], look['prompt'], model, 'look')
        except GeneratorError as error:
            self._candidate_edit_failed('looks', look, error)
            return
        except OSError:
            logger.exception('Look storage failed for look %s', look['id'])
            self._fail_look(look, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}')
            return
        except Exception:
            logger.exception('Unexpected look failure for look %s', look['id'])
            self._fail_look(look, 'generation_failed', '造型生成失败，请稍后重试')
            return
        try:
            asset_id = await self._save_look_image(look, content)
            now = utc_now()
            with self.db.connect(write=True) as conn:
                conn.execute("UPDATE looks SET status='ready',image_asset_id=?,model=?,error_code=NULL,error_message=NULL,"
                             "face_score=NULL,finished_at=? WHERE id=? AND status='running'", (asset_id, model, now, look['id']))
                conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (now, look['project_id']))
                ready = conn.execute("SELECT * FROM looks WHERE id=? AND status='ready'", (look['id'],)).fetchone()
                project = conn.execute('SELECT * FROM projects WHERE id=?', (look['project_id'],)).fetchone()
                if ready is not None:
                    auto_select(conn, project, ready)
                    sync_makeup_looks(conn, project, ready)
                    self._queue_face_score(conn, 'looks', look['id'])
            self._rate_limit_counts.pop(self._lane_key('looks', look), None)
        except OSError:
            logger.exception('Look storage failed for look %s', look['id'])
            self._fail_look(look, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}')
        except Exception:
            logger.exception('Look persistence failed for look %s', look['id'])
            self._fail_look(look, 'save_failed', '造型保存失败，请检查本地数据后重试')

    async def _execute_side_look(self, look: dict):
        """A side look the user asked for in the look step (V7.30): one edit of the side photo with the prompt stored
        when it was queued (the same edit a shot makes when it needs one, V5.0)."""
        model = look['model'] or self.db.get_edit_choice('look')[1]
        with self.db.connect() as conn:
            key = side_look_key(conn, look['parent_look_id'], look['angle'], look['source_asset_id'])
        async with self._styling_locks.setdefault(key, asyncio.Lock()):
            with self.db.connect(write=True) as conn:
                made = find_side_look(conn, look['parent_look_id'], look['angle'], look['source_asset_id'])
                if made is not None and self._asset_file(conn, made) is not None:
                    # A shot made it while this one was queued: use that image, no second paid edit.
                    conn.execute("UPDATE looks SET status='ready',image_asset_id=?,finished_at=? WHERE id=? AND status='running'",
                                 (made, utc_now(), look['id']))
                    self._queue_face_score(conn, 'looks', look['id'])
                    return
                # V7.46: the side photo alone, styled by the prompt stored when it was queued.
                paths = [self._asset_file(conn, look['source_asset_id'])]
            if None in paths:
                self._fail_look(look, 'reference_missing', '侧脸照的文件缺失，请重新上传后再试')
                return
            try:
                content = await self._edit_side_look(paths, look['prompt'], model, f"look_id={look['id']} angle={look['angle']}",
                                                     look['prompt_language'])
            except GeneratorError as error:
                self._candidate_edit_failed('looks', look, error)
                return
            except Exception:
                logger.exception('Unexpected side look failure for look %s', look['id'])
                self._fail_look(look, 'generation_failed', '侧面造型生成失败，请稍后重试')
                return
            try:
                asset_id = new_id()
                relative_path = await asyncio.to_thread(save_image, self.config, look['project_id'], asset_id, content)
                now = utc_now()
                with self.db.connect(write=True) as conn:
                    conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at,source_asset_id) '
                                 "VALUES (?,?,?,'styled',?,?)", (asset_id, look['project_id'], relative_path, now, look['source_asset_id']))
                    conn.execute("UPDATE looks SET status='ready',image_asset_id=?,model=?,error_code=NULL,error_message=NULL,"
                                 "face_score=NULL,finished_at=? WHERE id=? AND status='running'", (asset_id, model, now, look['id']))
                    conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (now, look['project_id']))
                    self._queue_face_score(conn, 'looks', look['id'])
                self._rate_limit_counts.pop(self._lane_key('looks', look), None)
            except Exception:
                logger.exception('Side look persistence failed for look %s', look['id'])
                self._fail_look(look, 'save_failed', '侧面造型保存失败，请检查本地数据后重试')

    async def _edit_side_look(self, paths: list, prompt: str, model: str, context: str, language: str) -> bytes:
        """Edit a side photo into its front look's styling (V5.0), from words only since V7.46."""
        prompt = await self._localized_edit_prompt(prompt, language, '侧面造型', source_language='mixed')
        started = time.monotonic()
        logger.info('Side look request started model=%s %s', model, context)
        provider = self.db.get_edit_provider('look')
        content = await asyncio.to_thread(self.stylist.generate_image, paths, prompt, model, STYLING_ASPECT_RATIO,
                                          **({'provider': provider} if provider else {}))
        self._size_warning(content, model, STYLING_ASPECT_RATIO, f'{context} side_look')
        logger.info('Side look request succeeded model=%s %s elapsed_seconds=%.3f', model, context, time.monotonic() - started)
        return content

    def _candidate_edit_failed(self, table: str, row: dict, error: GeneratorError):
        """A refused or lost edit of a look or makeup candidate: queued again after a rate limit, else failed."""
        logger.warning('Generator outcome %s for %s %s', error.kind, table, row['id'])
        if error.kind == OutcomeKind.RATE_LIMITED:
            self._back_off(self._lane_key(table, row), error.retry_after)
            with self.db.connect(write=True) as conn:
                conn.execute(f"UPDATE {table} SET status='waiting' WHERE id=? AND status='running'", (row['id'],))
            return
        self._fail_look(row, error.error_code, error.message,
                        status='interrupted' if error.kind == OutcomeKind.UNKNOWN_OUTCOME else 'failed', table=table)

    def _fail_look(self, look: dict, code: str, message: str, *, status: str = 'failed', table: str = 'looks'):
        with self.db.connect(write=True) as conn:
            conn.execute(f"UPDATE {table} SET status=?,error_code=?,error_message=?,finished_at=? WHERE id=? AND status='running'",
                         (status, code, message, utc_now(), look['id']))
            conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (utc_now(), look['project_id']))

    async def _execute_makeup(self, makeup: dict):
        """Edit the bride's uploaded photo into a makeup candidate for one style, hair unchanged (V7.8), or the
        groom's into a retouched photo for every style (V7.22); the most similar one of its group is then picked
        unless the user picked one."""
        model = makeup['model'] or self.db.get_edit_choice('makeup')[1]
        with self.db.connect() as conn:
            source = self._asset_file(conn, makeup['source_asset_id'])
        if source is None:
            who = '新娘' if makeup['role'] == 'bride' else '新郎'
            self._fail_look(makeup, 'reference_missing', f'{who}的照片文件缺失或无法读取，请重新上传后重试', table='makeups')
            return
        try:
            if makeup['regional_edit_snapshot']:
                content = await self._edit_candidate_region(makeup, model)
            else:
                content = await self._makeup_edit(makeup, source, model)
            asset_id = await self._save_look_image(makeup, content)
            now = utc_now()
            with self.db.connect(write=True) as conn:
                conn.execute("UPDATE makeups SET status='ready',image_asset_id=?,model=?,error_code=NULL,error_message=NULL,"
                             "face_score=NULL,finished_at=? WHERE id=? AND status='running'", (asset_id, model, now, makeup['id']))
                conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (now, makeup['project_id']))
                ready = conn.execute("SELECT * FROM makeups WHERE id=? AND status='ready'", (makeup['id'],)).fetchone()
                project = conn.execute('SELECT * FROM projects WHERE id=?', (makeup['project_id'],)).fetchone()
                if ready is not None:
                    auto_select_makeup(conn, project, ready)
                    self._queue_face_score(conn, 'makeups', makeup['id'])
            self._rate_limit_counts.pop(self._lane_key('makeups', makeup), None)
        except GeneratorError as error:
            self._candidate_edit_failed('makeups', makeup, error)
        except OSError:
            logger.exception('Makeup storage failed for makeup %s', makeup['id'])
            self._fail_look(makeup, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}', table='makeups')
        except Exception:
            logger.exception('Unexpected makeup failure for makeup %s', makeup['id'])
            self._fail_look(makeup, 'generation_failed', '妆容生成失败，请稍后重试', table='makeups')

    async def _makeup_edit(self, makeup: dict, source: Path, model: str) -> bytes:
        """The makeup or retouch edit of the uploaded photo. A prompt of V7.277 on gets the light reference as its
        second picture and a dark photo lifted first (photo_prep.exposure_corrected); older prompts replay as sent."""
        if not uses_light_reference(makeup['prompt']):
            return await self._look_edit(makeup, [source], makeup['prompt'], model, 'makeup', kind='makeup')
        lifted = await asyncio.to_thread(exposure_corrected, source.read_bytes())
        temp = self.config.temp_dir / f"{makeup['id']}-exposure.jpg"
        if lifted is not None:
            self.config.temp_dir.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(temp.write_bytes, lifted)
        try:
            return await self._look_edit(makeup, [temp if lifted is not None else source, LIGHT_REFERENCE],
                                         makeup['prompt'], model, 'makeup', kind='makeup')
        finally:
            temp.unlink(missing_ok=True)

    async def _execute_makeup_scoring(self, makeup_ids: list[str]):
        """Likeness of each makeup candidate to the uploaded photo; the scores pick the most similar makeup of its
        style unless the user picked one."""
        try:
            items, scored = [], []
            with self.db.connect() as conn:
                for makeup_id in makeup_ids:
                    makeup = conn.execute('SELECT * FROM makeups WHERE id=?', (makeup_id,)).fetchone()
                    source = self._asset_file(conn, makeup['source_asset_id']) if makeup else None
                    target = self._asset_file(conn, makeup['image_asset_id']) if makeup and makeup['image_asset_id'] else None
                    if source is not None and target is not None:
                        items.append(ScoreItem(source, source, target))
                        scored.append((makeup_id, makeup['role']))
            if not items:
                return
            scores = await self._score_with_models(items)
            with self.db.connect(write=True) as conn:
                for index, (makeup_id, role) in enumerate(scored):
                    # One person per picture, compared with their own upload: see single_person_score.
                    value = single_person_score(scores['arcface'][index], role)
                    lvface_value = single_person_score(scores['lvface'][index], role)
                    # A look that skipped the hair step is this very picture, so it takes the score too.
                    own_picture = 'makeup_id=? AND hair_skipped=1 AND regional_edit_snapshot IS NULL'
                    if value is not None:
                        conn.execute('UPDATE makeups SET face_score=? WHERE id=? AND face_score IS NULL', (value, makeup_id))
                        conn.execute('UPDATE looks SET makeup_face_score=? WHERE makeup_id=? AND makeup_face_score IS NULL',
                                     (value, makeup_id))
                        conn.execute(f'UPDATE looks SET face_score=? WHERE {own_picture} AND face_score IS NULL',
                                     (value, makeup_id))
                    if lvface_value is not None:
                        conn.execute('UPDATE makeups SET lvface_face_score=? WHERE id=? AND lvface_face_score IS NULL',
                                     (lvface_value, makeup_id))
                        # Looks made on it before it was scored show its score too.
                        conn.execute('UPDATE looks SET lvface_makeup_face_score=? WHERE makeup_id=? '
                                     'AND lvface_makeup_face_score IS NULL', (lvface_value, makeup_id))
                        conn.execute(f'UPDATE looks SET lvface_face_score=? WHERE {own_picture} AND lvface_face_score IS NULL',
                                     (lvface_value, makeup_id))
                for makeup_id, _role in scored:
                    makeup = conn.execute('SELECT * FROM makeups WHERE id=?', (makeup_id,)).fetchone()
                    project = conn.execute('SELECT * FROM projects WHERE id=?', (makeup['project_id'],)).fetchone()
                    if project is not None:
                        auto_select_makeup(conn, project, makeup)
        except Exception:
            logger.warning('Makeup scoring failed for %s makeups', len(makeup_ids), exc_info=True)
        finally:
            self._finish_face_scoring('makeups', makeup_ids)

    async def _execute_look_scoring(self, look_ids: list[str]):
        """Likeness of each look (and of a bride look's made-up step, V7.5) to the uploaded photo it was made from;
        the scores then pick the most similar look of its style unless the user picked one. A side look (V7.45) is
        compared with the side photo it was made from and only shows its score."""
        try:
            items, scored = [], []
            with self.db.connect() as conn:
                for look_id in look_ids:
                    look = conn.execute('SELECT * FROM looks WHERE id=?', (look_id,)).fetchone()
                    if look is None or look['image_asset_id'] is None:
                        continue
                    source = self._asset_file(conn, look['source_asset_id'])
                    for column, asset_id in (('face_score', look['image_asset_id']), ('makeup_face_score', look['makeup_asset_id'])):
                        # A look made on a makeup candidate (V7.8) gets that candidate's score instead.
                        if column == 'makeup_face_score' and look['makeup_id']:
                            continue
                        target = self._asset_file(conn, asset_id) if asset_id else None
                        if source is not None and target is not None:
                            # One person per picture: the other role finds no face of its gender and stays empty.
                            items.append(ScoreItem(source, source, target))
                            scored.append((look_id, look['role'], column))
            if not items:
                return
            scores = await self._score_with_models(items)
            with self.db.connect(write=True) as conn:
                lv_columns = {'face_score': 'lvface_face_score', 'makeup_face_score': 'lvface_makeup_face_score'}
                for index, (look_id, role, column) in enumerate(scored):
                    value = single_person_score(scores['arcface'][index], role)
                    lvface_value = single_person_score(scores['lvface'][index], role)
                    if value is not None:
                        conn.execute(f'UPDATE looks SET {column}=? WHERE id=? AND {column} IS NULL', (value, look_id))
                    if lvface_value is not None:
                        lv_column = lv_columns[column]
                        conn.execute(f'UPDATE looks SET {lv_column}=? WHERE id=? AND {lv_column} IS NULL',
                                     (lvface_value, look_id))
                for look_id in dict.fromkeys(look_id for look_id, _role, _column in scored):
                    look = conn.execute('SELECT * FROM looks WHERE id=?', (look_id,)).fetchone()
                    if look is None or look['angle'] != 'front':
                        continue  # a side look (V7.45) is only shown its score; it is not a candidate to pick
                    conn.execute(
                        'UPDATE looks SET face_score=COALESCE(face_score,?),lvface_face_score=COALESCE(lvface_face_score,?) '
                        "WHERE project_id=? AND angle='front' AND image_asset_id=? AND id<>?",
                        (look['face_score'], look['lvface_face_score'], look['project_id'], look['image_asset_id'], look_id),
                    )
                    project = conn.execute('SELECT * FROM projects WHERE id=?', (look['project_id'],)).fetchone()
                    if project is not None and not look['synced_candidate']:
                        auto_select(conn, project, look)
        except Exception:
            logger.warning('Look scoring failed for %s looks', len(look_ids), exc_info=True)
        finally:
            self._finish_face_scoring('looks', look_ids)

    async def _score_with_models(self, items: list[ScoreItem]) -> dict[str, list[dict | None]]:
        scorer = getattr(self.swapper, 'score_models', None)
        if scorer is not None:
            return await asyncio.to_thread(scorer, items)
        arcface = await asyncio.to_thread(self.swapper.score, items)
        return {'arcface': arcface, 'lvface': [None] * len(items)}

    def _asset_file(self, conn, asset_id: str):
        """Path of an image asset's file; None when the asset or its file is missing."""
        row = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
        path = asset_path(self.config, row['file_path']) if row else None
        return path if path is not None and path.is_file() else None

    async def _execute_face_swap(self, task: dict):
        try:
            if not await self._prepare_groom_swap(task):
                return
            with self.db.connect() as conn:
                references = json.loads(task['reference_image_ids'])
                if not isinstance(references, list) or len(references) < 2 or not references[0] or not references[1]:
                    raise FileNotFoundError('Face-swap references are incomplete')
                # [bride front, groom front, bride left, bride right, groom left, groom right]; tasks from before
                # side photos carry only the two fronts.
                references = references + [None] * (6 - len(references))
                paths = []
                for asset_id in references[:6]:
                    if asset_id is None:
                        paths.append(None)
                        continue
                    row = conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
                    if row is None:
                        raise FileNotFoundError(f'Reference asset missing: {asset_id}')
                    path = asset_path(self.config, row['file_path'])
                    if not path.is_file():
                        raise FileNotFoundError(path)
                    paths.append(path)
                bride = FaceSources(paths[0], paths[2], paths[3])
                groom = FaceSources(paths[1], paths[4], paths[5])
                source_version = conn.execute(
                    'SELECT image_asset_id FROM photo_versions WHERE id=? AND photo_slot_id=?',
                    (task['source_version_id'], task['target_slot_id']),
                ).fetchone()
                if source_version is None:
                    raise FileNotFoundError('Face-swap source version is missing')
                target_asset = conn.execute(
                    'SELECT file_path FROM image_assets WHERE id=?', (source_version['image_asset_id'],)
                ).fetchone()
                target_path = asset_path(self.config, target_asset['file_path']) if target_asset else None
                if target_path is None or not target_path.is_file():
                    raise FileNotFoundError('Face-swap target image is missing')
        except Exception:
            logger.warning('Face-swap inputs unavailable for task %s', task['id'])
            self._fail(task, 'reference_missing', '参考照片文件缺失或无法读取，请重新上传后重试')
            return

        try:
            started = time.monotonic()
            swap_snapshot = json.loads(task['model_config_snapshot'])
            weight = swap_snapshot['weight']
            # V7.13: the groom only, after the bride's AI face fix; both people otherwise.
            roles = tuple(swap_snapshot.get('roles') or ('bride', 'groom'))
            result = await asyncio.to_thread(self.swapper.swap, bride, groom, target_path, weight, roles)
            content = result.content
            if not content:
                raise FaceSwapError('face_swap_failed')
            # Which model each face got is only known after measuring it; keep it on the task.
            with self.db.connect(write=True) as conn:
                conn.execute('UPDATE generation_tasks SET model_config_snapshot=? WHERE id=?',
                             (face_swap_applied_snapshot(task['model_config_snapshot'], result.faces), task['id']))
            logger.info('Face-swap succeeded task_id=%s elapsed_seconds=%.3f', task['id'], time.monotonic() - started)
        except FaceSwapError as exc:
            self._handle_face_swap_error(task, exc)
            return
        except Exception:
            logger.exception('Unexpected face-swap failure for task %s', task['id'])
            self._handle_face_swap_error(task, FaceSwapError('face_swap_failed'))
            return
        try:
            asset_id = new_id()
            relative_path = await asyncio.to_thread(save_image, self.config, task['project_id'], asset_id, content)
            # The swap measures likeness against its own fronts, the looks; since V7.127 a picture's score is against the
            # uploaded photos, so the swapped picture is scored like any other (and its source, if not yet).
            self._commit_result(task, asset_id, relative_path)
        except TaskStopped:
            logger.info('Result discarded for stopped task %s', task['id'])
        except OSError:
            self._fail(task, 'storage_error', '图片保存失败，请检查存储空间及目录权限', hold=False)
        except Exception:
            logger.exception('Face-swap result persistence failed for task %s', task['id'])
            self._fail(task, 'save_failed', '换脸结果保存失败，请稍后重试', hold=False)

    async def _execute_face_fix(self, task: dict):
        """Edit the source version. New face fixes use face crops; legacy fixes keep their recorded editing path."""
        snapshot = self._snapshot(task)
        model = snapshot.get('model') or self.db.get_default_model() or DEFAULT_MODEL
        mode = task['regenerate_mode']
        local_faces = mode == 'face_fix' and snapshot.get('edit_scope') == 'crop'
        marked_faces = mode == 'face_fix' and snapshot.get('edit_scope') == 'markup'
        what = {'hand_fix': '修手', 'wash': '洗图', 'regional_edit': '局部编辑', 'makeup': '化妆'}.get(mode, 'AI 修脸')
        resolution = snapshot.get('resolution')
        try:
            with self.db.connect() as conn:
                references = json.loads(task['reference_image_ids'])
                # A one-person fix (V7.13 the bride, V7.29 either) sends only that person's look; both stay recorded
                # for the likeness scores. A hand fix or wash sends none: the references only score the result.
                wanted = [] if mode in ('hand_fix', 'wash', 'regional_edit', 'makeup') else [references[('bride', 'groom').index(role)] for role in fix_roles(snapshot)]
                count = len(wanted)
                photos = [self._asset_file(conn, asset_id) for asset_id in wanted]
                source_version = conn.execute('SELECT image_asset_id FROM photo_versions WHERE id=? AND photo_slot_id=?',
                                              (task['source_version_id'], task['target_slot_id'])).fetchone()
                target_path = self._asset_file(conn, source_version['image_asset_id']) if source_version else None
                # V7.120: a 'text' edit has no mark.
                marked = mode == 'regional_edit' and snapshot['annotation_kind'] != 'text'
                annotation_path = self._asset_file(conn, snapshot['annotation_asset_id']) if marked else None
                reference_id = snapshot.get('reference_asset_id') if mode == 'regional_edit' else None
                reference_path = self._asset_file(conn, reference_id) if reference_id else None
            if reference_id and reference_path is None:
                raise FileNotFoundError('Edit reference picture is missing')
            if target_path is None or len(photos) < count or None in photos:
                raise FileNotFoundError('Face-fix inputs are incomplete')
            if marked and annotation_path is None:
                raise FileNotFoundError('Annotation is missing')
        except Exception:
            logger.warning('Face-fix inputs unavailable for task %s', task['id'])
            self._fail(task, 'reference_missing', '参考照片文件缺失或无法读取，请重新上传后重试')
            return
        try:
            started = time.monotonic()
            logger.info('Face-fix request started model=%s task_id=%s mode=%s', model, task['id'], mode)
            aspect_ratio = snapshot.get('aspect_ratio') or self.config.aspect_ratio
            extra = {'resolution': resolution} if resolution else {}
            if snapshot.get('provider'):
                extra['provider'] = snapshot['provider']  # V7.27: the service chosen for this kind of edit
            if snapshot.get('gpt_quality'):
                extra['quality'] = snapshot['gpt_quality']  # 2026-11-16: the GPT tier recorded with the task
            # V7.79: a wash keeps the prompt written for its picture; washes before it have none and use V7.26's.
            prompt = task['prompt'] if mode in ('wash', 'makeup') and task['prompt'] else fix_prompt(mode, snapshot)
            if local_faces:
                content = await self._local_face_fix(task, target_path, dict(zip(fix_roles(snapshot), photos)), model, extra)
            elif marked_faces:
                content = await self._marked_face_fix(task, target_path,
                                                      dict(zip(fix_roles(snapshot), photos)), model, snapshot, extra)
            elif mode == 'regional_edit':
                content = await self._regional_edit_image(target_path, annotation_path, task['prompt'], model,
                                                          aspect_ratio, snapshot['annotation_kind'], extra, reference_path)
            else:
                content = await asyncio.to_thread(self.generator.generate_image, [target_path, *photos], prompt,
                                                  model, aspect_ratio, **extra)
            # V7.135: whole-picture edits push the colours toward magenta; put the source's colour balance back.
            if mode in COLOR_RESTORE_MODES and not local_faces:
                content = await asyncio.to_thread(restore_colors, target_path, content)
            # Auto-sized regional edits did not request the normal generation dimensions.
            size_warning = None if mode == 'regional_edit' or local_faces else self._size_warning(
                content, model, aspect_ratio, f"task_id={task['id']}", resolution)
            logger.info('Face-fix request succeeded model=%s task_id=%s elapsed_seconds=%.3f',
                        model, task['id'], time.monotonic() - started)
        except GeneratorError as error:
            self._handle_generator_error(task, error)
            return
        except TaskStopped:
            logger.info('Local face fix stopped task_id=%s', task['id'])
            return
        except FaceParseError as error:
            self._fail(task, error.code, error.message)
            return
        except Exception:
            logger.exception('Unexpected face-fix failure for task %s', task['id'])
            self._fail(task, 'face_fix_failed', f'{what}失败，已保留原图，请稍后重试')
            return
        try:
            asset_id = new_id()
            relative_path = await asyncio.to_thread(save_image, self.config, task['project_id'], asset_id, content)
            self._commit_result(task, asset_id, relative_path, size_warning=size_warning)
            self._rate_limit_counts.pop(self._lane_key('generation_tasks', task), None)
        except TaskStopped:
            logger.info('Result discarded for stopped task %s', task['id'])
        except OSError:
            logger.exception('Face-fix storage failed for task %s', task['id'])
            self._fail(task, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}', hold=True)
        except Exception:
            logger.exception('Face-fix result persistence failed for task %s', task['id'])
            self._fail(task, 'save_failed', f'{what}结果保存失败，请检查本地数据后重试', hold=True)

    async def _execute_grade(self, task: dict):
        """V7.146: a film-look colour grade of the source version, done here with a lookup table; no model."""
        try:
            grade = self._snapshot(task)['grade']
            with self.db.connect() as conn:
                source = conn.execute('SELECT image_asset_id FROM photo_versions WHERE id=? AND photo_slot_id=?',
                                      (task['source_version_id'], task['target_slot_id'])).fetchone()
                path = self._asset_file(conn, source['image_asset_id']) if source else None
            if path is None:
                raise FileNotFoundError('Grade source is missing')
        except Exception:
            logger.warning('Grade inputs unavailable for task %s', task['id'])
            self._fail(task, 'reference_missing', '原图文件缺失或无法读取，暂时无法调色')
            return
        try:
            content = await asyncio.to_thread(grade_file, path, grade)
        except Exception:
            logger.exception('Grade failed for task %s', task['id'])
            self._fail(task, 'grade_failed', '调色失败，已保留原图，请稍后重试')
            return
        try:
            asset_id = new_id()
            relative_path = await asyncio.to_thread(save_image, self.config, task['project_id'], asset_id, content)
            self._commit_result(task, asset_id, relative_path, size_warning=None)
        except TaskStopped:
            logger.info('Result discarded for stopped task %s', task['id'])
        except OSError:
            logger.exception('Grade storage failed for task %s', task['id'])
            self._fail(task, 'storage_error', f'图片保存失败，请检查存储空间及目录权限：{self.config.data_dir}', hold=True)

    async def _regional_edit_image(self, source: Path, annotation: Path | None, instruction: str, model: str,
                                   aspect_ratio: str, kind: str, extra: dict, reference: Path | None = None) -> bytes:
        if kind == 'crop':
            return await self._crop_edit(instruction, source, annotation, model, extra.get('provider'), reference)
        if kind == 'text' or (kind == 'reference' and model not in MARKUP_MODELS):
            content = await self._whole_picture_edit(instruction, source, annotation, model, aspect_ratio, extra, reference)
        else:
            content = await asyncio.to_thread(self.generator.generate_image, [source, *([reference] if reference else [])],
                                               regional_edit_prompt(instruction, kind, reference is not None),
                                               model, aspect_ratio, edit=RegionalEdit(annotation, kind), **extra)
        try:
            return await asyncio.to_thread(png_result, content)
        except ValueError as exc:
            raise GeneratorError(OutcomeKind.REJECTED, str(exc), error_code='invalid_edit_result') from None

    async def _whole_picture_edit(self, instruction: str, source: Path, annotation: Path | None, model: str,
                                  aspect_ratio: str, extra: dict, reference: Path | None = None) -> bytes:
        """V7.120: the whole picture as plain pictures, for any model: the clean picture, then (with a mark) the same
        picture with the red mark drawn on it. The whole edited picture comes back as the new version."""
        kind = 'text' if annotation is None else 'reference'
        with tempfile.TemporaryDirectory(prefix='vowframe-edit-') as folder:
            images = [source]
            if annotation is not None:
                try:
                    _, data, _ = await asyncio.to_thread(annotated_reference, source, annotation.read_bytes())
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    raise GeneratorError(OutcomeKind.REJECTED, '无法创建带圈参考图，请检查原图和标记后重试',
                                         error_code='invalid_annotation') from exc
                images.append(Path(folder) / 'marked.png')
                images[1].write_bytes(data)
            if reference is not None:
                images.append(reference)  # the user's reference picture is always the last input
            return await asyncio.to_thread(self.generator.generate_image, images,
                                           regional_edit_prompt(instruction, kind, reference is not None),
                                           model, aspect_ratio, **extra)

    def _face_fix_candidates(self, source: Path):
        with Image.open(source) as original:
            picture = ImageOps.exif_transpose(original).convert('RGB')
        faces = detect_photo_faces(picture)
        eligible = [face for face in faces if min(face.width, face.height) >= MIN_EDIT_FACE_SIDE]
        return picture, eligible[:MAX_FACE_CANDIDATES]

    async def _local_face_fix(self, task: dict, source: Path, references: dict[str, Path], model: str, extra: dict) -> bytes:
        picture, faces = await asyncio.to_thread(self._face_fix_candidates, source)
        if not faces:
            raise GeneratorError(OutcomeKind.REJECTED, '没有定位到清晰的人脸，已保留原图', error_code='face_not_found')
        if self.director is None:
            raise GeneratorError(OutcomeKind.REJECTED, '未配置人脸匹配服务，已保留原图', error_code='face_match_failed')
        with tempfile.TemporaryDirectory(prefix='vowframe-face-fix-') as folder:
            workspace = Path(folder)
            candidates = await asyncio.to_thread(face_candidate_images, picture, faces, workspace)
            try:
                matches = await asyncio.to_thread(self.director.match_faces, references, candidates)
            except DirectorFailed as error:
                raise GeneratorError(OutcomeKind.REJECTED, f'人脸匹配失败。{error}。已保留原图', error_code='face_match_failed') from error
            if (len(matches) != min(len(faces), len(references)) or len(set(matches.values())) != len(matches)
                    or not matches.keys() <= references.keys()
                    or any(type(index) is not int or not 0 <= index < len(faces) for index in matches.values())):
                raise GeneratorError(OutcomeKind.REJECTED, '无法确认每位新人的脸，已保留原图', error_code='face_match_failed')
            references = {role: reference for role, reference in references.items() if role in matches}
            regions = {role: await asyncio.to_thread(face_edit_region, picture, faces, matches[role], self._face_parser)
                       for role in references}
            if any(region.getbbox() is None for region in regions.values()):
                raise GeneratorError(OutcomeKind.REJECTED, '无法分离清晰的脸部区域，已保留原图', error_code='face_not_found')
            clean, marked = workspace / 'crop.png', workspace / 'crop-marked.png'
            result = picture.copy()
            for index, (role, reference) in enumerate(references.items()):
                crop = await asyncio.to_thread(prepare_crop_edit, picture, regions[role])
                clean.write_bytes(crop.clean)
                marked.write_bytes(crop.marked)
                with self.db.connect() as conn:
                    current = conn.execute('SELECT status FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()
                if current is None or current['status'] != 'running':
                    raise TaskStopped(task['id'])
                await asyncio.to_thread(self._save_face_fix_inputs, task, role, crop.clean, crop.marked, reference.stem)
                try:
                    content = await asyncio.to_thread(self.generator.generate_image, [clean, marked, reference],
                                                      local_face_fix_prompt(), model, '1:1', **{**extra, 'resolution': '1K'})
                except GeneratorError as error:
                    if index and error.kind in (OutcomeKind.NOT_SENT, OutcomeKind.RATE_LIMITED):
                        raise GeneratorError(OutcomeKind.REJECTED, '第二张脸未完成，已保留原图。重试可能再次收取第一张脸的修图费用',
                                             error_code=error.error_code) from error
                    raise
                try:
                    await asyncio.to_thread(merge_crop_edit, result, regions[role], crop.box, content, face_edit=True)
                except ValueError as error:
                    raise GeneratorError(OutcomeKind.REJECTED, str(error), error_code='invalid_edit_result') from error
            output = workspace / 'result.png'
            await asyncio.to_thread(result.save, output, 'PNG')
            return output.read_bytes()

    def _save_face_fix_inputs(self, task: dict, role: str, clean: bytes, marked: bytes, reference_asset_id: str):
        clean_id, marked_id = new_id(), new_id()
        clean_path = save_image(self.config, task['project_id'], clean_id, clean)
        marked_path = save_image(self.config, task['project_id'], marked_id, marked)
        now = utc_now()
        try:
            with self.db.connect(write=True) as conn:
                row = conn.execute('SELECT model_config_snapshot FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()
                if row is None:
                    raise FileNotFoundError('Face-fix task no longer exists')
                snapshot = json.loads(row['model_config_snapshot'])
                inputs = snapshot.setdefault('face_fix_inputs', [])
                inputs.append({'role': role, 'clean_asset_id': clean_id, 'marked_asset_id': marked_id,
                               'reference_asset_id': reference_asset_id})
                for asset_id, relative_path in ((clean_id, clean_path), (marked_id, marked_path)):
                    conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at) VALUES (?,?,?,?,?)',
                                 (asset_id, task['project_id'], relative_path, 'face_fix_input', now))
                conn.execute('UPDATE generation_tasks SET model_config_snapshot=? WHERE id=?',
                             (json.dumps(snapshot, ensure_ascii=False), task['id']))
        except Exception:
            for relative_path in (clean_path, marked_path):
                try:
                    asset_path(self.config, relative_path).unlink(missing_ok=True)
                except OSError:
                    logger.exception('Face-fix input cleanup failed for task %s', task['id'])
            raise

    async def _marked_face_fix(self, task: dict, source: Path, references: dict[str, Path], model: str,
                               snapshot: dict, extra: dict) -> bytes:
        picture, faces = await asyncio.to_thread(self._face_fix_candidates, source)
        if not faces:
            raise GeneratorError(OutcomeKind.REJECTED, '没有定位到清晰的人脸，已保留原图', error_code='face_not_found')
        if self.director is None:
            raise GeneratorError(OutcomeKind.REJECTED, '未配置人脸匹配服务，已保留原图', error_code='face_match_failed')
        with tempfile.TemporaryDirectory(prefix='vowframe-face-markup-') as folder:
            workspace = Path(folder)
            candidates = await asyncio.to_thread(face_candidate_images, picture, faces, workspace)
            try:
                matches = await asyncio.to_thread(self.director.match_faces, references, candidates)
            except DirectorFailed as error:
                raise GeneratorError(OutcomeKind.REJECTED, f'人脸匹配失败。{error}。已保留原图', error_code='face_match_failed') from error
            if (len(matches) != min(len(faces), len(references)) or len(set(matches.values())) != len(matches)
                    or not matches.keys() <= references.keys()
                    or any(type(index) is not int or not 0 <= index < len(faces) for index in matches.values())):
                raise GeneratorError(OutcomeKind.REJECTED, '无法确认每位新人的脸，已保留原图', error_code='face_match_failed')
            selected_references = {role: reference for role, reference in references.items() if role in matches}
            if not selected_references:
                raise GeneratorError(OutcomeKind.REJECTED, '无法确认要修正的人脸，已保留原图', error_code='face_match_failed')
            regions = [await asyncio.to_thread(face_edit_region, picture, faces, matches[role], self._face_parser)
                       for role in selected_references]
            if any(region.getbbox() is None for region in regions):
                raise GeneratorError(OutcomeKind.REJECTED, '无法分离清晰的脸部区域，已保留原图', error_code='face_not_found')
            markup = workspace / 'face-markup.png'
            await asyncio.to_thread(save_face_markup, picture, regions, markup)
            with self.db.connect() as conn:
                current = conn.execute('SELECT status FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()
            if current is None or current['status'] != 'running':
                raise TaskStopped(task['id'])
            images = [source, *selected_references.values()]
            edit = RegionalEdit(markup, 'markup')
            return await asyncio.to_thread(
                self.generator.generate_image, images, marked_face_fix_prompt(snapshot), model,
                snapshot.get('aspect_ratio') or self.config.aspect_ratio, **{**extra, 'edit': edit},
            )

    async def _crop_edit(self, instruction: str, source: Path, annotation: Path, model: str, provider: str | None,
                         reference: Path | None = None) -> bytes:
        """V7.79: edit the enlarged marked area (a 1024x1024 square, '1:1' at 1K) and lay only the marked area back."""
        try:
            crop = await asyncio.to_thread(crop_edit_inputs, source, annotation)
        except (OSError, ValueError) as exc:
            raise GeneratorError(OutcomeKind.REJECTED, '无法裁出标记区域，请重新打开编辑器标记', error_code='invalid_annotation') from exc
        with tempfile.TemporaryDirectory(prefix='vowframe-crop-') as folder:
            clean, marked = Path(folder) / 'crop.png', Path(folder) / 'crop-marked.png'
            clean.write_bytes(crop.clean)
            marked.write_bytes(crop.marked)
            extra = {'provider': provider} if provider else {}
            content = await asyncio.to_thread(self.generator.generate_image, [clean, marked, *([reference] if reference else [])],
                                              crop_edit_prompt(instruction, reference is not None),
                                              model, '1:1', resolution='1K', **extra)
        try:
            return await asyncio.to_thread(paste_crop_result, source, annotation, crop.box, content)
        except ValueError as exc:
            raise GeneratorError(OutcomeKind.REJECTED, str(exc), error_code='invalid_edit_result') from None

    def _handle_face_swap_error(self, task: dict, error: FaceSwapError):
        logger.warning('Face-swap task %s failed with %s', task['id'], error.error_code)
        if error.error_code == 'face_swap_failed' and task['auto_retry_count'] < 2:
            with self.db.connect(write=True) as conn:
                conn.execute(
                    "UPDATE generation_tasks SET status='waiting',auto_retry_count=auto_retry_count+1,error_code=?,error_message=?,started_at=NULL,finished_at=NULL WHERE id=? AND status='running'",
                    (error.error_code, error.message, task['id']),
                )
            return
        self._fail(task, error.error_code, error.message, hold=False)

    def _auto_face_fix_plan(self, task: dict) -> tuple[list[str], list[str]] | None:
        """What to queue after this task (V7.29, per person): (people the AI face fix corrects, people FaceFusion
        swaps), or None when nothing automatic applies. The AI fix goes first and FaceFusion after it."""
        if task['regenerate_mode'] in ('face_swap', 'face_fix', 'hand_fix', 'wash', 'grade', 'regional_edit', 'makeup') or task['moment_shot_size'] == DETAIL_SHOT:
            return None  # never fix a fix; detail shots have no faces
        if task['moment_shot_size'] and is_faceless_shot(task['prompt']):
            return None  # back views and silhouettes show no faces; a manual fix is still available
        methods = self.db.get_auto_face_fix_roles()
        ai = [role for role in ('bride', 'groom') if methods[role] == 'ai']
        # The swap needs FaceFusion; the AI fix does not (V7.2).
        swap = [role for role in ('bride', 'groom') if methods[role] == 'facefusion'] if self.swapper.status['available'] else []
        return (ai, swap) if ai or swap else None

    async def _execute_scoring(self, version_ids: list[str]):
        try:
            items, scored, first = [], [], set()
            with self.db.connect() as conn:
                for version_id in version_ids:
                    row = conn.execute(
                        'SELECT asset.file_path,task.reference_image_ids,version.face_scores FROM photo_versions version '
                        'JOIN image_assets asset ON asset.id=version.image_asset_id '
                        'JOIN generation_tasks task ON task.id=version.generation_task_id '
                        "WHERE version.id=? AND (version.face_scores IS NULL OR version.face_scores_basis IS NULL "
                        "OR version.face_scores_basis<>'upload')",
                        (version_id,),
                    ).fetchone()
                    if row is None:
                        continue  # already scored, or deleted while waiting
                    if row['face_scores'] is None:
                        first.add(version_id)
                    # Every task keeps [bride front, groom front] first: the looks the picture was made from, or the
                    # uploaded photos before looks existed. V7.127 (user: 样片和成片的相似度改成最开始的单人正面照):
                    # a picture is compared with the uploaded photos behind them, how alike it is to the person, as the
                    # makeup and look candidates are (V7.33-V7.126 compared it with the looks).
                    references = [uploaded_asset_id(conn, asset_id) for asset_id in json.loads(row['reference_image_ids'])[:2]]
                    paths = [conn.execute('SELECT file_path FROM image_assets WHERE id=?', (asset_id,)).fetchone()
                             for asset_id in references]
                    if len(paths) < 2 or None in paths:
                        continue
                    bride, groom, target = (asset_path(self.config, item['file_path']) for item in (*paths, row))
                    if bride.is_file() and groom.is_file() and target.is_file():
                        items.append(ScoreItem(bride, groom, target))
                        scored.append(version_id)
            if items:
                scores = await self._score_with_models(items)
                with self.db.connect(write=True) as conn:
                    for version_id, value, lvface_value in zip(scored, scores['arcface'], scores['lvface']):
                        if value is not None:
                            lvface_json = json.dumps(lvface_value) if lvface_value is not None else None
                            conn.execute("UPDATE photo_versions SET face_scores=?,lvface_scores=?,face_scores_basis='upload' WHERE id=?",
                                         (json.dumps(value), lvface_json, version_id))
            with self.db.connect(write=True) as conn:
                # Only a first score judges a fix: scores measured again (V7.127) never undo a decision made before.
                for version_id in version_ids:
                    if version_id in first:
                        self._accept_face_fix(conn, version_id)
        except Exception:
            # A score is only shown to help judge the picture; never retried in a loop, the next start tries again.
            logger.warning('Face scoring failed for %s versions', len(version_ids), exc_info=True)
        finally:
            self._finish_face_scoring('photo_versions', version_ids)

    async def _prepare_groom_swap(self, task: dict) -> bool:
        """Judge a one-person AI fix in the face lane before FaceFusion swaps the other person (V7.13 the groom after
        the bride; V7.29 either way round). The swap is already a persisted task, so scoring cannot leave the batch
        completed, escape cancellation or lose the follow-up on restart."""
        snapshot = self._snapshot(task)
        if not snapshot.get('roles'):
            return True  # a swap of both people is never a follow-up of a one-person fix
        with self.db.connect() as conn:
            fix = conn.execute(
                'SELECT source.source_version_id,source.model_config_snapshot FROM photo_versions version '
                'JOIN generation_tasks source ON source.id=version.generation_task_id '
                "WHERE version.id=? AND version.photo_slot_id=? AND source.regenerate_mode='face_fix'",
                (task['source_version_id'], task['target_slot_id'])).fetchone()
        allowed_sources = {task['source_version_id']}
        if fix is not None and json.loads(fix['model_config_snapshot']).get('roles'):
            allowed_sources.add(fix['source_version_id'])
            await self._execute_scoring([fix['source_version_id'], task['source_version_id']])
        with self.db.connect(write=True) as conn:
            current = conn.execute('SELECT status FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()
            if current is None or current['status'] != 'running':
                return False
            slot = conn.execute('SELECT current_version_id FROM photo_slots WHERE id=?', (task['target_slot_id'],)).fetchone()
            if slot is None or slot['current_version_id'] not in allowed_sources:
                conn.execute("UPDATE generation_tasks SET status='cancelled',error_code='source_changed',"
                             'error_message=?,finished_at=? WHERE id=?',
                             ('作品已切换到其他版本，已取消这次自动换脸', utc_now(), task['id']))
                return False
            task['source_version_id'] = slot['current_version_id']
            conn.execute('UPDATE generation_tasks SET source_version_id=? WHERE id=?',
                         (task['source_version_id'], task['id']))
        return True

    def _queue_groom_swap(self, conn, version_id: str) -> bool:
        """Persist FaceFusion's follow-up (V7.13 the groom, V7.29 whoever chose it) in the same transaction as the AI
        fix that finished. Its input is judged in the face lane before swapping; queued once, in the fix's batch,
        respecting a batch pause."""
        row = conn.execute(
            'SELECT version.photo_slot_id,task.id AS task_id,task.batch_id,task.source_version_id,task.model_config_snapshot '
            'FROM photo_versions version JOIN generation_tasks task ON task.id=version.generation_task_id '
            "WHERE version.id=? AND task.regenerate_mode='face_fix'", (version_id,)).fetchone()
        if row is None:
            return False
        snapshot = json.loads(row['model_config_snapshot'])
        swap_roles = follow_up_swap_roles(snapshot)
        if not swap_roles or snapshot.get('groom_swap_queued') or not self.swapper.status['available']:
            return False
        slot = conn.execute('SELECT project_id,kind,current_version_id FROM photo_slots WHERE id=?', (row['photo_slot_id'],)).fetchone()
        if slot is None or slot['current_version_id'] not in (version_id, row['source_version_id']):
            return False  # the slot moved on (restored, regenerated): nothing to add the groom to
        shot = conn.execute(
            'SELECT task.* FROM photo_versions version JOIN generation_tasks task ON task.id=version.generation_task_id '
            'WHERE version.id=?', (row['source_version_id'],)).fetchone()
        project = conn.execute('SELECT * FROM projects WHERE id=?', (slot['project_id'],)).fetchone()
        if shot is None or project is None:
            return False
        paused = conn.execute('SELECT paused_at FROM generation_batches WHERE id=?', (row['batch_id'],)).fetchone()['paused_at']
        conn.execute(
            'INSERT INTO generation_tasks (id,project_id,batch_id,target_slot_id,status,reference_image_ids,'
            'style_id,pose_id,moment_title,moment_shot_size,prompt,model_config_snapshot,regenerate_mode,'
            "source_version_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,'',?,'face_swap',?,?)",
            (new_id(), slot['project_id'], row['batch_id'], row['photo_slot_id'], 'held' if paused else 'waiting',
             json.dumps(task_face_swap_reference_ids(conn, project, self._snapshot(dict(shot)), json.loads(shot['reference_image_ids']))),
             shot['style_id'], shot['pose_id'], shot['moment_title'], shot['moment_shot_size'],
             face_swap_snapshot(self.swapper.status['mode'], FACE_SWAP_WEIGHT, tuple(swap_roles)),
             slot['current_version_id'], utc_now()))
        snapshot['groom_swap_queued'] = True
        conn.execute('UPDATE generation_tasks SET model_config_snapshot=? WHERE id=?',
                     (json.dumps(snapshot, ensure_ascii=False), row['task_id']))
        self._wake.set()
        return True

    def _accept_face_fix(self, conn, version_id: str):
        """An AI face fix that made either person less like their look (V7.33; their uploaded photo before) does not
        replace the picture it fixed (V7.5): the slot goes back to the original, and the fix stays in the version history. A hand fix
        (V7.25) is judged the same way: it must not change the faces. A wash is not (V7.79, the user: 洗完图没法正常对比，还要去看
        历史版本): it stays the current version with its scores shown, so the 洗图 · 对比 chip compares it with the picture
        before, and the user keeps or restores."""
        row = conn.execute(
            'SELECT version.photo_slot_id,version.face_scores,task.id AS task_id,task.source_version_id,'
            'task.model_config_snapshot FROM photo_versions version JOIN generation_tasks task '
            "ON task.id=version.generation_task_id WHERE version.id=? AND task.regenerate_mode IN ('face_fix','hand_fix')",
            (version_id,)).fetchone()
        if row is None or not row['source_version_id']:
            return
        source = conn.execute('SELECT face_scores FROM photo_versions WHERE id=?', (row['source_version_id'],)).fetchone()
        before = json.loads(source['face_scores']) if source and source['face_scores'] else None
        after = json.loads(row['face_scores']) if row['face_scores'] else None
        if before is None or after is None:
            return  # nothing to compare: the fix stays
        # A bride-only fix (V7.13) is judged on her alone: FaceFusion swaps the groom afterwards.
        roles = json.loads(row['model_config_snapshot']).get('roles') or ('bride', 'groom')
        worse = [role for role in roles if before.get(role) is not None
                 and (after.get(role) is None or after[role] < before[role] - FACE_FIX_TOLERANCE)]
        if not worse:
            return
        changed = conn.execute('UPDATE photo_slots SET current_version_id=? WHERE id=? AND current_version_id=?',
                               (row['source_version_id'], row['photo_slot_id'], version_id)).rowcount
        if changed:
            snapshot = json.loads(row['model_config_snapshot'])
            snapshot['kept_original'] = worse
            conn.execute('UPDATE generation_tasks SET model_config_snapshot=? WHERE id=?',
                         (json.dumps(snapshot, ensure_ascii=False), row['task_id']))
            logger.info('Fix made %s less alike; kept the original version slot_id=%s', '/'.join(worse), row['photo_slot_id'])

    def _commit_result(self, task: dict, asset_id: str, relative_path: str,
                       size_warning: str | None = None):
        now = utc_now()
        version_id = new_id()
        plan = self._auto_face_fix_plan(task)
        follow_up = None if plan is None else 'face_fix' if plan[0] else 'face_swap'
        with self.db.connect(write=True) as conn:
            current = conn.execute('SELECT status FROM generation_tasks WHERE id=?', (task['id'],)).fetchone()
            if current is None or current['status'] != 'running':
                # Stopped by the user (or the project deleted) while the request was out: drop the file.
                asset_path(self.config, relative_path).unlink(missing_ok=True)
                raise TaskStopped(task['id'])
            slot_kind = conn.execute('SELECT kind FROM photo_slots WHERE id=?', (task['target_slot_id'],)).fetchone()['kind']
            # Like a manual swap, an automatic one uses the project's current photos, side photos included.
            project = conn.execute('SELECT * FROM projects WHERE id=?', (task['project_id'],)).fetchone()
            # A follow-up of a paused batch waits for it to continue (V7.12).
            follow_up_status = 'held' if conn.execute(
                'SELECT paused_at FROM generation_batches WHERE id=?', (task['batch_id'],)).fetchone()['paused_at'] else 'waiting'
            number = conn.execute(
                'SELECT COALESCE(MAX(version_number),0)+1 FROM photo_versions WHERE photo_slot_id=?',
                (task['target_slot_id'],),
            ).fetchone()[0]
            asset_type = 'preview' if task['pose_id'] is None and task['moment_title'] is None else 'photo'
            conn.execute('INSERT INTO image_assets (id,project_id,file_path,asset_type,created_at) VALUES (?,?,?,?,?)',
                         (asset_id, task['project_id'], relative_path, asset_type, now))
            if task['regenerate_mode'] == 'face_swap' and task['source_version_id']:
                # A swap keeps its source's pixels, and with them what is wrong with its size.
                source = conn.execute('SELECT size_warning FROM photo_versions WHERE id=?', (task['source_version_id'],)).fetchone()
                size_warning = source['size_warning'] if source else None
            conn.execute('INSERT INTO photo_versions (id,photo_slot_id,image_asset_id,generation_task_id,version_number,'
                         'created_at,size_warning) VALUES (?,?,?,?,?,?,?)',
                         (version_id, task['target_slot_id'], asset_id, task['id'], number, now, size_warning))
            pose_name = task['moment_title'] or (POSE_BY_ID.get(task['pose_id'], {}).get('name') if task['pose_id'] else None)
            update = 'UPDATE photo_slots SET current_version_id=?,pose_id=?,pose_name=?,shot_size=? WHERE id=?'
            values = (version_id, task['pose_id'], pose_name, task['moment_shot_size'], task['target_slot_id'])
            if task['regenerate_mode'] == 'regional_edit':
                # Restoring another version while an edit is running must not be undone by its late result.
                update += ' AND current_version_id=?'
                values += (task['source_version_id'],)
            conn.execute(update, values)
            conn.execute(
                "UPDATE generation_tasks SET status='completed', output_asset_id=?, finished_at=?, "
                'error_code=NULL,error_message=NULL WHERE id=?', (asset_id, now, task['id']),
            )
            if follow_up == 'face_fix':
                fix_provider, fix_model = self.db.get_edit_choice('face')
                # Same transaction as the new version, like the swap below.
                conn.execute(
                    'INSERT INTO generation_tasks (id,project_id,batch_id,target_slot_id,status,reference_image_ids,'
                    'style_id,pose_id,moment_title,moment_shot_size,prompt,model_config_snapshot,regenerate_mode,'
                    "source_version_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,'',?,'face_fix',?,?)",
                    (new_id(), task['project_id'], task['batch_id'], task['target_slot_id'], follow_up_status,
                     json.dumps(json.loads(task['reference_image_ids'])[:2]),
                     task['style_id'], task['pose_id'], task['moment_title'], task['moment_shot_size'],
                     face_fix_snapshot(fix_model, self._snapshot(task).get('aspect_ratio') or self.config.aspect_ratio,
                                       roles=plan[0], swap_roles=plan[1], provider=fix_provider,
                                       quality=self.db.gpt_quality_for(fix_model)),
                     version_id, now),
                )
            elif follow_up == 'face_swap':
                # Same transaction as the new version: the swap is queued exactly when the original exists.
                # It joins the task's batch, so the batch finishes only after the swapped image is ready.
                conn.execute(
                    'INSERT INTO generation_tasks (id,project_id,batch_id,target_slot_id,status,reference_image_ids,'
                    'style_id,pose_id,moment_title,moment_shot_size,prompt,model_config_snapshot,regenerate_mode,'
                    "source_version_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,'',?,'face_swap',?,?)",
                    (new_id(), task['project_id'], task['batch_id'], task['target_slot_id'], follow_up_status,
                     json.dumps(task_face_swap_reference_ids(conn, project, self._snapshot(task),
                                                            json.loads(task['reference_image_ids']))),
                     task['style_id'], task['pose_id'],
                     task['moment_title'], task['moment_shot_size'],
                     face_swap_snapshot(self.swapper.status['mode'], FACE_SWAP_WEIGHT,
                                        tuple(plan[1]) if len(plan[1]) == 1 else None), version_id, now),
                )
            if task['regenerate_mode'] == 'face_fix':
                self._queue_groom_swap(conn, version_id)
            conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (now, task['project_id']))
            if task['moment_shot_size'] != DETAIL_SHOT:
                # V7.127: every picture is scored here against the uploaded photos, a swap's too (its own scores were
                # against the looks).
                self._queue_face_score(conn, 'photo_versions', version_id)
                if task['regenerate_mode'] == 'face_swap' and task['source_version_id'] and conn.execute(
                        'SELECT 1 FROM photo_versions WHERE id=? AND face_scores IS NULL', (task['source_version_id'],)).fetchone():
                    self._queue_face_score(conn, 'photo_versions', task['source_version_id'])  # to compare the two

    def _fail(self, task: dict, code: str, message: str, *, hold: bool = False, status: str = 'failed'):
        with self.db.connect(write=True) as conn:
            conn.execute(
                'UPDATE generation_tasks SET status=?,error_code=?,error_message=?,finished_at=? '
                "WHERE id=? AND status='running'", (status, code, message, utc_now(), task['id']),
            )
            if hold:
                conn.execute("UPDATE generation_tasks SET status='held' WHERE batch_id=? AND status='waiting' AND (regenerate_mode IS NULL OR regenerate_mode<>'face_swap')",
                             (task['batch_id'],))
            conn.execute('UPDATE projects SET updated_at=? WHERE id=?', (utc_now(), task['project_id']))

    def _handle_generator_error(self, task: dict, error: GeneratorError):
        logger.warning('Generator outcome %s for task %s', error.kind, task['id'])
        if error.kind == OutcomeKind.NOT_SENT and task['auto_retry_count'] < 2:
            with self.db.connect(write=True) as conn:
                conn.execute(
                    "UPDATE generation_tasks SET status='waiting',auto_retry_count=auto_retry_count+1, "
                    "error_code=?,error_message=?,started_at=NULL WHERE id=? AND status='running'",
                    (error.error_code, error.message, task['id']),
                )
            return
        if error.kind == OutcomeKind.RATE_LIMITED:
            self._back_off(self._lane_key('generation_tasks', task), error.retry_after)
            with self.db.connect(write=True) as conn:
                conn.execute(
                    "UPDATE generation_tasks SET status='waiting',error_code=?,error_message=?,started_at=NULL "
                    "WHERE id=? AND status='running'", (error.error_code, error.message, task['id']),
                )
            return
        self._fail(task, error.error_code, error.message,
                   hold=error.kind == OutcomeKind.AUTH_OR_QUOTA,
                   status='interrupted' if error.kind == OutcomeKind.UNKNOWN_OUTCOME else 'failed')
