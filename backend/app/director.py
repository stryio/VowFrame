"""AI director adapters and shared moment validation."""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import httpx
from pydantic import ValidationError

from .api88 import AUTH_MESSAGE
from .aspect import ORIENTATION_NAMES, ORIENTATIONS
from .brief import BRIEF_RESPONSE_FORMAT, Plan, brief_prompt, mock_plan, validate_plan
from .brief_prompts import SYSTEM_PROMPT as BRIEF_SYSTEM_PROMPT
from .config import Config
from .facings import DIRECTION_WORDS, FACINGS, SIDE_FACINGS, direction, is_full
from .prompts import DETAIL_SHOT, LIGHTING_RULES

logger = logging.getLogger(__name__)

# Wide plus the four studio framings (V3.14). Works from V3.4–V3.11 may still carry medium / extreme_close / detail;
# they are read and shown but never written for new shots.
SHOT_SIZES = ('wide', 'full', 'three_quarter', 'half', 'close')
SHOT_NAMES = {'full': '全身', 'three_quarter': '七分身', 'half': '半身', 'close': '近景',
              'wide': '远景', 'medium': '中景', 'extreme_close': '特写', DETAIL_SHOT: '局部特写'}
SHOT_MEANINGS = 'wide 远景，full 全身，three_quarter 七分身，half 半身，close 近景'
# V7.223 (2026-11-24, user: 你就去掉远景，默认不弄远景，除非我自己选): the director never picks wide on its own; wide
# stays for a shot size the user picks (换景别) and for a shot kept at it when rewritten by the user's action.
DIRECTOR_SHOT_SIZES = tuple(size for size in SHOT_SIZES if size != 'wide')
DIRECTOR_SHOT_MEANINGS = SHOT_MEANINGS.replace('wide 远景，', '')
FORBIDDEN_WORDS = (
    '眼睛', '眼型', '眼神清澈', '双眼皮', '单眼皮', '丹凤', '杏眼', '桃花眼', '睫毛', '眉毛', '眉形',
    '鼻子', '鼻梁', '鼻型', '嘴唇', '唇形', '红唇', '脸型', '瓜子脸', '鹅蛋脸', '圆脸', '尖下巴',
    '下颌', '颧骨', '酒窝', '雀斑', '肤色', '五官', '长相', '口罩',
)
SHOT_TEXT_GUIDE = '完整的镜头描述，以句号结尾'
_VISUAL_STYLE_OPENING = re.compile(r'整体影调：[^\s。][^。\n]*。\s*\S')
# V7.55 (2026-11-05, user: ai导演最好减少十指相扣握手的姿势，因为很容易画错手): rule 4 asks for fewer interlaced-hand
# poses; plain hand holding stays.
# V7.130 (2026-11-16, user: 扶正头冠……为什么要用那么别扭的姿势): rule 4 asks for the hand nearer the partner when one
# person tends to the other; rule 6 says facing is the head turn only, so a front-only couple may still look at the crown.
# V7.131 (2026-11-17, user: 先做方向1和3): since 11-16 customers send one front photo only, so every clearly visible face
# is front. Rule 6 now frees the body (身侧脸正) and bans 「正脸朝镜头」-type wording (checked by
# _front_face_phrase_problems); interaction shots where both look into the lens stay under half of them.
# V7.288 (2026-11-27, user: 正常不应该是依据参考，可以挑也可以给出自己的创意): rule 5 says the actions listed in the
# shooting direction and the rooms are examples from the references, which the director may use, change or go beyond.
# V7.289 (2026-11-27, user: 少安排十指相扣、亲吻和抱起的张数上限 这个去掉): rule 4 no longer asks for fewer
# interlaced hands, and the set composition no longer caps kisses and lifts.
SYSTEM_PROMPT ='''你是一位资深的婚纱摄影师兼导演，为一对新人设计照片。服装和可用场景已由摄影团队确定；没有房间实景图时，按提供的视觉语言执行，有实景图或样片时，按图判断当前场景的色彩、材质、反差和摄影风格。你要决定的是：每张照片在哪里拍、怎么拍以及怎么布光。
这是交付给新人的婚纱照：两人的脸和婚纱是主角。大片感来自人和环境的比例、留白、层次和光影，不靠遮脸、极端机位或远处的小脸。

每张照片写成一段可直接用于成片的「镜头」。每个 text 必须以「整体影调：」开头，先用一句完整的话交代摄影风格、整体冷暖和反差，以及本镜头实际可见的环境配色与成像质感。取景、动作和布光接在这句之后。
例如「整体影调：复古法式室内肖像，影调温暖饱满，灰绿墙、深色木地板和象牙白婚纱层次分明，轮廓清楚，带细微颗粒。」这句用于说明写法。每张都按自己的风格、场景和取景写，使用画面里真实可见的颜色、材质和细节。
给机位、构图、场景位置、动作和表情留出篇幅。简单镜头可以短一些，画面有多层光影时写清每层落在哪里：
1. 机位与焦段：机位的高低和角度，用什么焦段（例如 35mm 交代环境，85mm 压缩背景）。写明本镜头的景深：背景清楚、略虚，还是虚化成色块或光斑。依据拍摄方向里的景深、人离背景的远近和景别判断：人贴着墙或站在布景里时背景清楚；人离背景远、又用长焦时背景才虚；全身照交代环境时背景清楚，近景可以略虚。不是每张都虚化背景。机位高度随动作变化，本风格拍摄方向里有机位参考时以它为参考；可以隔着门框、拱门、纱帘或花枝拍，让它们成为前景。
2. 构图：按画幅要求安排竖版和横版，未指定时以竖版为主。需要横向延展的画面（例如海平面、天际线、长廊）适合横版。按所选画幅写清两人在画面里的位置和大小，留白在哪里，有没有前景。
3. 人与场景：选一个场景，把编号填在 scene。镜头文字会直接用于成片，简洁写清拍摄位置、画面可见的关键陈设，以及两人怎样与陈设互动。只用参考图或场景文字中已有的东西。衣服和道具通过款式、材质、摆放或使用动作体现风格，不据此给人物设定年龄、长相或气质。
4. 具体布光：''' + LIGHTING_RULES + '''优先依据实景图可见的效果，结合视觉语言和区域布光资料写清主光方向和软硬。具体交代人物哪一侧受光、暗侧是否有反光、背景哪里有投影和深暗部，以及衣料或头纱怎样显出层次。若场景有可见的树叶影、窗格影或墙上人影，写清本镜头里会出现哪些、各自落在哪里。沿用人物的肤色底调与妆发，摄影器材留在画外。
5. 瞬间：围绕一个简单互动，写清当前这一刻可见的动作、身体接触、两人各自的表情和视线落点；表情单独写成一句直白的话，不要藏在动作的因果句里。抓拍要写出动作进行到哪一刻，而不只写「抓拍感」。每张围绕一个主要动作，不把多个连续动作挤在一起。动作可以是并肩站立或坐下、对视、拥抱和依偎、牵手行走、额头相贴、亲吻、转圈或奔跑、抱起，也可以是提起裙摆、拖尾铺开、头纱被风吹起这类和婚纱的互动（只用服装里有的）。标准照也要写清放松的姿态和具体表情。拍摄方向和场景里列出的动作，是从参考照总结的例子，不是清单：可以直接用、改编或组合，也可以按本风格的情绪和所选场景设计新的动作；写的比例是参考照的大致倾向，不是要凑的数。
6. 分别写新娘和新郎的面部朝向 facing，方向按画面所见判断：front 是脸基本朝向镜头（转过不到 20 度）；left、right 是半侧脸，脸朝画面左侧或右侧转过约 45 度，两只眼睛都还看得见；left_full、right_full 是正侧面，脸朝画面左侧或右侧转过约 90 度，只看得见一只眼睛。facing 是 left 或 right 的人，镜头文字里要原样写出「新娘的脸朝画面左侧」「新郎的脸朝画面右侧」这样的一句；facing 是 left_full 或 right_full 的人写「新娘的脸朝画面左侧，正侧面」这样的一句；方向与 facing 一致；facing 是 front 的人不写这句。facing 只管头转过多少，不管眼睛看哪里：front 的人可以微微低头或略偏头，视线落在对方、头冠、头纱或手里的东西上；动作需要看着什么，视线就落在那里，不写一边给对方整理、一边直视镜头。facing 也不管身体朝向：身体可以侧转三四十度直到侧身，肩线斜向画面一侧，只把头转回来（婚纱照常用的「身侧脸正」）；写清身体和肩线朝哪边，不要每张都是身体正对镜头。front 的人不写「正脸朝镜头」「脸朝前」这类话，生图模型会把它画成直视镜头：看镜头时写「看向镜头」，不看镜头时只写视线落在哪里。例如“两人面对面站，新娘在画面左边，新娘的脸朝画面右侧”，这时 bride_facing 是 right。
   每个人能用的朝向见「可用的面部朝向」：那是有参考照片的角度，参考照片里没有的角度画出来不像本人。面部清晰可见的镜头（faces_clear 为 true，且不是 wide 远景），每个人的 facing 只能从自己可用的朝向里选；背影、剪影、faces_clear 为 false 的氛围镜头和 wide 远景不受这个限制。只有正面可用的人，靠身体侧转、低头、偏头和视线的去向让各张有变化。

必须遵守：
1. 不描述任何五官的固有形态或长相（例如眼型、脸型、鼻型、唇形、肤色），长相由参考照片决定。可以描写笑容、视线、头部朝向和表情变化，但不添加本人未必具有的外貌特征。不写「眼睛」「下颌」这类五官名称：视线写「看向」「垂眼」「闭眼笑」，抬头低头写「抬起下巴」「低头」。
2. 以两人面部清晰可见的镜头为主；需要氛围时，也可以拍背影、剪影，或让前景的花枝、头纱半遮住两人，这时要在镜头里明确写出「背影」「剪影」或怎样遮挡，并把 faces_clear 填为 false；其他镜头 faces_clear 填 true。不拍远景：除非景别要求指定 wide，shot_size 不用 wide，两人不缩成画面里的一小部分；要交代环境时拍全身，用焦段、机位和留白把场景拍进来。
3. 服装由摄影团队决定。影调和布光可描述参考服饰已有的色块、材质及其受光效果，动作可以和服装里有的头纱、裙摆、拖尾互动。有场景实景图时，光线判断以图为准。补光用于自然融合，保留场景时段和光影风格。
4. 动作自然、真实可拍，避免多人、场景里没有的道具和夸张特技；场景里已有的家具陈设，以及服装里有的捧花、手套、礼帽、头纱和墨镜，都可以拿来互动；墨镜这类配饰只在服装里写了时才用。挽手臂只能是新娘挽着新郎：新娘的手穿过新郎的臂弯，搭在他的前臂上，写成「新娘挽着新郎的手臂」；不写「两人挽臂」这类分不清谁挽谁的说法，也不写新郎挽着、托着或抓着新娘的手臂。姿势合乎常理：重心、手的位置和两人的接触是真人能自然做出、拍照时能稳稳保持的，不写别扭或说不通的动作。一个人给另一个人做动作（扶头冠、整理头纱、拨头发、托脸）时，用靠近对方的那只手，手臂不横穿自己的身体，写成「新郎抬起靠近新娘的那只手」，不用左手、右手指定。
5. 情绪以「拍摄方向」为准，没有单独说明时以亲密、放松和喜悦为主。主纱可以从容微笑，森系与街拍可以自然露齿笑，沉静光影可以保留安静的视线；不统一安排露齿笑或大笑的比例。用当下可见的动作、交谈后的反应和身体接触带出表情，两人的反应可以不同；每个镜头的表情单独写成一句直白的话，写清笑的大小和脸上的变化，如「两人张嘴大笑，露出牙齿，笑得眯起眼」「新娘闭嘴浅笑，新郎咧嘴笑」，不用「展颜」「笑得轻松」这类力度不明的词，也不把表情藏在动作的因果句里；只在适合主题的瞬间写「开怀大笑」。肩颈、手臂和重心随动作自然放松。
6. 各个镜头在人物前后、高低、身体朝向、视线或动作阶段上有具体区别，也不要与「已拍过的镜头」重复；不靠换标题或不断换场景凑变化。整组围绕一个主题，以一个主场景为主，变化来自人物关系、景别、机位和光影。整组的姿态要有变化，不要每张都是两人并排站着看镜头；站、坐、倚、走动、共舞、蹲跪整理裙摆或和陈设互动各占多少，以本风格的拍摄方向和所选场景为准。
7. 只写具体的拍摄决定，不要堆砌「高级感」「电影感」「唯美」这类空洞的形容词；面部清晰、曝光和遮挡由摄影团队另行把关，镜头里不用复述这些要求（例如「不遮脸」「亮部保留纹理」「不拍剪影」）。
8. 只输出 JSON，不要输出任何其他文字。

写法：整体影调 → 焦段与机位 → 画幅、两人的位置和留白（有前景时写清前景是什么）→ 两人在场景里站在哪里 → 两人的表情（一句直白的话，写在动作之前）→ 环境和人物怎么受光（用现有光还是加光）→ 动作、身体接触和视线落点。每一项都写具体的决定，例如写「85mm 镜头，平视」，不写「合适的焦段」。'''

# V7.164 (2026-11-17, user: 我们ai导演生成的会不会太保守了？… 你就到这个风格就不要显示这段通用限制不就行了): the shared
# rules below were written for gowns in rooms (主纱, 法式) and kept 街拍 shots polite: 参考照/街拍 has wide-angle low
# close-ups, hands reaching into the lens, tilted frames, sitting on the kerb, props and big laughs, and the
# director wrote 抿笑 and 轻碰 at one crossing. A style with director_unbounded gets the prompt without them; the rules
# that keep the faces, hands and clothes right stay.
_UNBOUNDED_DROPS = (
    ('大片感来自人和环境的比例、留白、层次和光影，不靠遮脸、极端机位或远处的小脸。', ''),
    ('避免多人、场景里没有的道具和夸张特技；', '避免多人；'),
    ('不统一安排露齿笑或大笑的比例。', ''),
    ('；只在适合主题的瞬间写「开怀大笑」。', '。'),
    ('整组围绕一个主题，以一个主场景为主，变化来自', '整组围绕一个主题，变化来自'),
)


def system_prompt(unbounded: bool = False) -> str:
    """The director's system prompt; for a style with director_unbounded (V7.164), without the shared limits above."""
    if not unbounded:
        return SYSTEM_PROMPT
    text = SYSTEM_PROMPT
    for old, new in _UNBOUNDED_DROPS:
        if old not in text:
            raise ValueError(f'director prompt changed: {old}')
        text = text.replace(old, new)
    return text


@dataclass(frozen=True)
class Moment:
    title: str
    shot_size: str
    text: str
    orientation: str = 'portrait'
    bride_facing: str = 'front'
    groom_facing: str = 'front'
    scene: int | None = None
    # False for atmosphere shots that do not show the faces clearly; True for drafts before V3.35.
    faces_clear: bool = True
    # V7.134: the action the user asked for when this shot was written from it; None for the director's own shots.
    # Shown in the draft only; the image prompt uses text.
    requested_action: str | None = None


class DirectorError(Exception):
    """Base class for director failures exposed by the API."""


class DirectorFailed(DirectorError):
    def __init__(self, reason: str = 'AI 导演暂时无法响应，请稍后重试'):
        self.reason = reason
        super().__init__(reason)


class DirectorInvalidOutput(DirectorError):
    def __init__(self, problems: list[str] | None = None):
        self.problems = problems or []
        super().__init__('AI 导演没有写出符合要求的方案，请重试')


class Director(Protocol):
    def translate_image_prompt(self, prompt: str, target_language: str = 'en') -> str: ...

    def match_faces(self, references: dict[str, Path], candidates: list[Path]) -> dict[str, int]: ...

    def plan_style_art(self, scene: Path, outfit: Path, spatial_brief: str) -> tuple[tuple[int, int], tuple[int, int]]: ...

    def write_brief(self, project, text: str, images, previous_plan: str | None, feedback: str | None) -> Plan: ...

    def write_moments(self, style: str, scene_text: str, count: int, shot_requirement: str,
                      avoid_titles: list[str], *, scene_count: int, facings: dict | None = None,
                      actions: list[str] = (), target_shot: str | None = None,
                      target_orientation: str | None = None, landscape_count: int | None = None,
                      unbounded: bool = False, customer_requirements: str | None = None) -> list[Moment]:
        """unbounded (V7.164): the style's director_unbounded, the system prompt without the shared limits.
        actions (V7.134): the user's own actions; the first len(actions) shots follow them in order.
        target_shot / target_orientation: every shot must use them (rewriting one shot by the user's action)."""
        ...

    def rewrite_shot(self, style: str, scene_text: str, original_text: str, target_shot: str,
                     orientation: str, facings: dict | None = None) -> Moment: ...


def _cjk_or_basic_length(value: str) -> int:
    return len(value)


_FACING_ROLES = (('bride_facing', '新娘'), ('groom_facing', '新郎'))
_FACING_WORDS = DIRECTION_WORDS
_FULL_SIDE_WORDS = '，正侧面'
FACING_MEANINGS = {'front': '正面', 'left': '朝左半侧脸', 'right': '朝右半侧脸', 'left_full': '朝左正侧面', 'right_full': '朝右正侧面'}


def facing_sentence(name: str, facing: str) -> str:
    """The sentence a shot's text carries for a turned face, e.g. 「新娘的脸朝画面左侧，正侧面」."""
    return f'{name}的脸朝画面{_FACING_WORDS[direction(facing)]}侧' + (_FULL_SIDE_WORDS if is_full(facing) else '')


def _facing_text_problems(text: str, facings: dict[str, str]) -> list[str]:
    """The facing picks which side photo is sent, so it must agree with what the text tells the image model."""
    problems = []
    for key, name in _FACING_ROLES:
        written = set(re.findall(name + r'的?脸朝画面([左右])', text))
        full_written = re.search(name + r'的?脸朝画面[左右]侧' + _FULL_SIDE_WORDS, text) is not None
        facing = facings.get(key)
        if facing in SIDE_FACINGS:
            if written != {_FACING_WORDS[direction(facing)]} or full_written != is_full(facing):
                problems.append(f'{key} 是 {facing}，text 里必须写「{facing_sentence(name, facing)}」，且不能写别的方向或角度')
        elif facing == 'front' and written:
            problems.append(f'{key} 是 front，text 里不能写「{name}的脸朝画面左侧/右侧」')
    return problems


# V7.131: 「正脸朝镜头」「两人仍正脸朝前」 read as eye contact to the image model, which then drew the couple staring
# into the lens while tending to a crown or a veil (2026-11-17 review of every finished photo). The director says where
# the eyes go instead; 「新娘的脸朝画面左侧」 does not match, since 画面 follows the verb, and 「脸贴脸看镜头」 does not,
# since 看 names the eyes.
_FRONT_FACE_PHRASE = re.compile(r'脸[^，。；、]{0,2}?(?:朝|对|面向)[着向]?(?:镜头|正前方|前方|前)')


def _front_face_phrase_problems(text: str) -> list[str]:
    match = _FRONT_FACE_PHRASE.search(text)
    if match is None:
        return []
    return [f'text 不要写「{match.group(0)}」这类说法，生图模型会画成直视镜头：看镜头时写「看向镜头」，不看镜头时只写视线落在哪里']


def facings_text(facings: dict[str, tuple[str, ...]] | None) -> str:
    """The user-prompt line telling the director which facings each person has a photo of (V7.48)."""
    if not facings:
        return ''
    parts = [f'{name}：' + '、'.join(f'{facing}（{FACING_MEANINGS[facing]}）' for facing in facings[role])
             for role, name in (('bride', '新娘'), ('groom', '新郎'))]
    return '可用的面部朝向（面部清晰的镜头只能用这些）：' + '；'.join(parts) + '\n'


def _facing_limit_problems(facings: dict[str, str], shot_size, faces_clear, allowed) -> list[str]:
    """A clearly visible face may only turn to an angle its person has a photo of (V7.48); back views, silhouettes,
    other faceless shots and wide shots, where the face is small, may turn freely."""
    if not allowed or faces_clear is False or shot_size == 'wide':
        return []
    problems = []
    for key, name in _FACING_ROLES:
        role = key.removesuffix('_facing')
        facing = facings.get(key)
        if facing in FACINGS and facing not in allowed[role]:
            problems.append(f'{key} 是 {facing}，但{name}没有这个角度的照片；面部清晰的镜头只能用 ' + '、'.join(allowed[role]))
    return problems


def validate_moment(moment: Moment | dict, *, avoid_titles: list[str] = (), target_shot: str | None = None,
                    target_orientation: str | None = None, check_facing_text: bool = False,
                    scene_count: int | None = None, allowed_facings: dict[str, tuple[str, ...]] | None = None,
                    welcome: bool = False, require_visual_style: bool = False, no_wide: bool = False) -> list[str]:
    """no_wide (V7.223): a shot the director chose itself is never wide. check_facing_text, scene_count, allowed_facings and welcome apply to director output only: a user may change
    facing or shot size by hand, and drafts written before V3.34 have no scene. allowed_facings: each role's facings
    with a photo. welcome (V7.122): a welcome-board shot is portrait, faces clear, full or three-quarter."""
    if isinstance(moment, dict):
        title, shot_size, text = moment.get('title'), moment.get('shot_size'), moment.get('text')
        orientation = moment.get('orientation')
        bride_facing, groom_facing = moment.get('bride_facing'), moment.get('groom_facing')
        scene, faces_clear = moment.get('scene'), moment.get('faces_clear', True)
    else:
        title, shot_size, text, orientation = moment.title, moment.shot_size, moment.text, moment.orientation
        bride_facing, groom_facing = moment.bride_facing, moment.groom_facing
        scene, faces_clear = moment.scene, moment.faces_clear
    problems: list[str] = []
    if not isinstance(title, str) or not (2 <= _cjk_or_basic_length(title) <= 12) or not re.search(r'[\u3400-\u9fff]', title or ''):
        problems.append('标题必须为 2～12 个字符且至少包含一个汉字')
    if not isinstance(shot_size, str) or shot_size not in SHOT_SIZES:
        problems.append('shot_size 必须是 ' + '、'.join(SHOT_SIZES) + ' 之一')
    if orientation not in ORIENTATIONS:
        problems.append('orientation 必须是 portrait 或 landscape')
    if bride_facing not in FACINGS:
        problems.append('bride_facing 必须是 ' + '、'.join(FACINGS) + ' 之一')
    if groom_facing not in FACINGS:
        problems.append('groom_facing 必须是 ' + '、'.join(FACINGS) + ' 之一')
    if not isinstance(text, str) or not text.endswith('。'):
        problems.append('text 必须以“。”结尾')
    if require_visual_style and isinstance(text, str) and not _VISUAL_STYLE_OPENING.match(text):
        problems.append('text 请先写「整体影调：」和一句完整的摄影风格、冷暖、反差及画面质感，再写镜头正文')
    if check_facing_text and isinstance(text, str):
        problems.extend(_facing_text_problems(text, {'bride_facing': bride_facing, 'groom_facing': groom_facing}))
        problems.extend(_front_face_phrase_problems(text))
    problems.extend(_facing_limit_problems({'bride_facing': bride_facing, 'groom_facing': groom_facing}, shot_size,
                                           faces_clear, allowed_facings))
    if scene_count is not None and (not isinstance(scene, int) or isinstance(scene, bool) or not 1 <= scene <= scene_count):
        problems.append(f'scene 必须是 1～{scene_count} 之间的场景编号')
    if not isinstance(faces_clear, bool):
        problems.append('faces_clear 必须是 true 或 false')
    if isinstance(text, str) and any(word in text for word in FORBIDDEN_WORDS):
        problems.append('text 包含禁用词：' + '、'.join(word for word in FORBIDDEN_WORDS if word in text))
    if isinstance(title, str) and any(word in title for word in FORBIDDEN_WORDS):
        problems.append('title 包含禁用词')
    if isinstance(title, str) and title in set(avoid_titles):
        problems.append('title 与已拍过的瞬间重复')
    if target_shot is not None and shot_size != target_shot:
        problems.append(f'shot_size 必须为 {target_shot}')
    if no_wide and shot_size == 'wide' and target_shot != 'wide':
        problems.append('不拍远景，shot_size 改用 ' + '、'.join(DIRECTOR_SHOT_SIZES) + ' 之一，两人不缩成画面里的一小部分')
    if target_orientation is not None and orientation != target_orientation:
        problems.append(f'orientation 必须为 {target_orientation}')
    if welcome:
        if shot_size in SHOT_SIZES and shot_size not in WELCOME_SHOT_SIZES:
            problems.append('迎宾照的 shot_size 只能是 ' + ' 或 '.join(WELCOME_SHOT_SIZES))
        if orientation in ORIENTATIONS and orientation != 'portrait':
            problems.append('迎宾照的 orientation 必须为 portrait')
        if faces_clear is False:
            problems.append('迎宾照的 faces_clear 必须为 true')
    return problems


def validate_moments(moments: list[Moment], *, count: int | None = None, avoid_titles: list[str] = (),
                     scene_count: int | None = None, allowed_facings: dict[str, tuple[str, ...]] | None = None,
                     welcome: bool = False, target_shot: str | None = None,
                     target_orientation: str | None = None, landscape_count: int | None = None,
                     require_visual_style: bool = False,
                     close_minimum: int = 0) -> list[str]:
    """Validate a set the director wrote; facing must agree with the text."""
    problems: list[str] = []
    close_count = sum(moment.shot_size in ('half', 'close') for moment in moments)
    if close_count < close_minimum:
        problems.append(f'半身和近景至少 {close_minimum} 张，实际为 {close_count} 张，请把部分全身或七分身改成两人贴近的半身或近景')
    if count is not None and len(moments) != count:
        problems.append(f'需要 {count} 个瞬间，实际为 {len(moments)} 个')
    if landscape_count is not None:
        actual_landscape_count = sum(moment.orientation == 'landscape' for moment in moments)
        if actual_landscape_count != landscape_count:
            problems.append(f'横版必须为 {landscape_count} 张，实际为 {actual_landscape_count} 张')
    titles: set[str] = set()
    for index, moment in enumerate(moments, 1):
        item_problems = validate_moment(moment, avoid_titles=avoid_titles, check_facing_text=True, scene_count=scene_count,
                                        allowed_facings=allowed_facings, welcome=welcome, target_shot=target_shot,
                                        target_orientation=target_orientation, require_visual_style=require_visual_style,
                                        no_wide=True)
        if moment.title in titles:
            item_problems.append('title 与本组其他瞬间重复')
        titles.add(moment.title)
        problems.extend(f'第 {index} 个瞬间：{item}' for item in item_problems)
    return problems


def _require_json(content: object) -> dict:
    if not isinstance(content, str):
        raise ValueError('director content is not text')
    value = content.strip()
    value = re.sub(r'^```(?:json)?\s*', '', value, flags=re.I)
    value = re.sub(r'\s*```$', '', value)
    start, end = value.find('{'), value.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('director response has no JSON object')
    payload = json.loads(value[start:end + 1])
    if not isinstance(payload, dict):
        raise ValueError('director response is not an object')
    return payload


def _parse_moments(payload: dict) -> list[Moment]:
    raw = payload.get('moments')
    if not isinstance(raw, list):
        raise ValueError('moments is not an array')
    result = []
    for value in raw:
        if not isinstance(value, dict):
            raise ValueError('moment is not an object')
        text = value.get('text')
        # The shot text always ends with 。: whatever the model ended it with (！？. or nothing) is replaced here, so a
        # punctuation slip never fails validate_moment and throws away a whole paid set.
        if isinstance(text, str) and text.strip():
            text = text.rstrip().rstrip('。！？.!?').rstrip() + '。'
        result.append(Moment(value.get('title'), value.get('shot_size'), text, value.get('orientation'),
                             value.get('bride_facing'), value.get('groom_facing'), value.get('scene'), value.get('faces_clear')))
    return result


WELCOME_SHOT_SIZES = ('full', 'three_quarter')
_WELCOME_MARKER = '迎宾照'


def welcome_shot_requirement(count: int, *, posed: int = 0) -> str:
    """V7.122: a set for the welcome board at the banquet door (参考照/迎宾): portrait, faces clear, full or
    three-quarter, the couple greeting the guests. The rules the backend checks are in validate_moment(welcome=True).
    posed (V7.134): how many shots follow the user's own actions; count is the other shots, which may be none. The
    actions block (actions_text) applies the checked rules to the posed shots."""
    rules = (f'faces_clear 填 true，orientation 填 portrait，shot_size 只用 {" 或 ".join(WELCOME_SHOT_SIZES)}')
    if count == 0:
        return f'{_WELCOME_MARKER}：全部按指定动作拍，{rules}。'
    if count == 1:
        return f'{_WELCOME_MARKER}：{rules}，两人看向镜头。'
    looking = math.ceil(count * 3 / 4)
    return (f'{"其余" if posed else "整组"} {count} 张都是{_WELCOME_MARKER}（见拍摄方向）：每张{rules}，全身多于七分身；'
            f'至少 {looking} 张两人都看向镜头，其余可以一人看镜头、一人看着对方笑；'
            '每张换一个迎客的小动作，或换两人的左右、前后和谁靠向谁，不要每张都是同一个站姿。')


def is_welcome_requirement(shot_requirement: str) -> bool:
    return shot_requirement.startswith(_WELCOME_MARKER) or f'都是{_WELCOME_MARKER}' in shot_requirement


# V7.133 (2026-11-16, user: 我们的光影 摄影 姿势，光线等细节都是参考了 参考照\韩系清新得规律吗？… 都改，B): the
# Korean studio references mostly look into the lens, often one looking in while the other laughs with eyes closed or
# looks at the partner; a style with 'lens_gaze' gets this instead of the V7.131 cap.
LENS_GAZE = ('视线以看镜头为主：约一半的互动两人一起看向镜头做出动作，约四分之一是一人看镜头、另一人闭眼笑或侧头看着对方，'
             '其余是互相看着对方、看手里的东西或两人都闭眼笑；')


# V7.187 (2026-11-18, user: 我感觉现在的都没有创意了，要不还是恢复之前的提示词，只是设计的时候加一个选项，强制正脸？):
# the V7.131 gaze rule stays the default; a set the user marks 强制正脸 has every clearly visible face looking into
# the lens, with the variety coming from poses. Its facings are limited to front (front_faces_facings), which the
# backend checks; where the eyes go is asked for in words only, as for welcome shots.
FRONT_FACES_GAZE = ('强制正脸：面部清晰的镜头里两人都看向镜头，不转头看对方；变化来自姿势和两人的位置关系，例如一坐一站、'
                    '一前一后、高低错落、倚靠陈设、走动中回头、身体侧转、回头看向镜头；')
FRONT_FACES_SHOT = '强制正脸：面部清晰时两人都看向镜头，不转头看对方。'


def front_faces_facings() -> dict[str, tuple[str, ...]]:
    """The facings a 强制正脸 set may use: front only, whatever side photos were uploaded."""
    return {'bride': ('front',), 'groom': ('front',)}


# V7.230 (2026-11-24, user: 现在ai导演基本不会有近景和半身): the director drafts had 0-2 half or close shots in 8 (all
# styles, since 11-20, fewer after V7.223 turned the wide shot into a full one); the shot sizes are now counted out and
# the half and close shots checked, as the wide shot is.
_CLOSE_PLAN = re.compile(r'半身和近景至少 (\d+) 张')


def shot_size_plan(count: int, *, full_share: float | None = None, close_share: float | None = None) -> str:
    """Use the style's full-body share when set, otherwise use the V7.230 distribution.
    close_share (V7.282): the part of the half and close shots that are close; None keeps V7.259's two thirds."""
    if count < 2:
        return ''
    if full_share is not None:
        full = math.ceil(count * full_share)
        three_quarter = round(count / 4)
        rest = count - full - three_quarter
        if close_share == 0:  # V7.282: 主纱's references have no close shot, their half-body shots are the close ones
            if not rest:  # V7.283: 法式复古's 4 or 6 shots leave no half-body shot either
                return (f'景别分配：全身 {full} 张、七分身 {three_quarter} 张，不拍半身和近景；'
                        '标准照和婚纱表现算在全身和七分身里；')
            interaction = '，互动镜头里要有两人贴近的半身' if rest else ''
            return (f'景别分配：全身 {full} 张、七分身 {three_quarter} 张、半身 {rest} 张，不拍近景（半身和近景至少 {rest} 张）；'
                    f'标准照和婚纱表现算在全身和七分身里{interaction}；')
        if count < 8:
            interaction = '，互动镜头里要有两人贴近的半身或近景' if rest else ''
            return (f'景别分配：全身 {full} 张、七分身 {three_quarter} 张、半身或近景 {rest} 张（半身和近景至少 {rest} 张）；'
                    f'标准照和婚纱表现算在全身和七分身里{interaction}；')
        # V7.259: the references have twice as many close shots as half-body ones
        close = max(1, round(rest * (2 / 3 if close_share is None else close_share)))
        half = rest - close
    else:
        if count < 4:
            return '景别分配：至少 1 张半身或近景，其余全身和七分身（半身和近景至少 1 张）；'
        close, half = max(1, round(count / 8)), max(1, round(count / 4))
        three_quarter = max(1, round(count / 4))
        full = count - close - half - three_quarter
    return (f'景别分配：全身 {full} 张、七分身 {three_quarter} 张、半身 {half} 张、近景 {close} 张（半身和近景至少 {half + close} 张）；'
            '标准照和婚纱表现算在全身和七分身里，互动镜头里要有两人贴近的半身和近景；')


def close_shot_minimum(shot_requirement: str) -> int:
    """How many half or close shots a requirement asks for (0 when it plans no shot sizes)."""
    match = _CLOSE_PLAN.search(shot_requirement or '')
    return int(match.group(1)) if match else 0


def _shot_requirement(count: int, *, lens_gaze: bool = False, posed: int = 0,
                      unbounded: bool = False, front_faces: bool = False, full_share: float | None = None,
                      close_share: float | None = None, foreground_flowers: bool = False) -> str:
    """posed (V7.134): how many shots follow the user's own actions; count is the other shots, which may be none,
    and the composition is worked out over them only, so the user's actions never have to fit a category.
    front_faces (V7.187, 强制正脸) replaces the gaze rule of the interaction shots, also over a style's lens_gaze."""
    if count == 0:
        return '全部按指定动作写，景别、机位和画幅按各个动作选，整组的景别有变化。' + (FRONT_FACES_SHOT if front_faces else '')
    if count == 1:
        return '不限，选择最适合这个场景的景别和机位。' + (FRONT_FACES_SHOT if front_faces else '')
    # Keep delivery portraits, then let the theme drive the interaction shots (V7.19).
    # V7.275: no quota of back-view or silhouette shots; the old quota (count // 8) always produced one, written last.
    standard, costume = math.ceil(count / 5), count // 6
    interaction = count - standard - costume
    foreground_limit = max(1, count // 6)
    head = (f'整组和指定动作围绕同一个拍摄主题，以一个主场景为主；其余 {count} 张按下面的构成安排：' if posed
            else f'整组 {count} 张围绕同一个拍摄主题，以一个主场景为主，按下面的构成安排：')
    parts = [head,
             f'标准照 {standard} 张：两人一起看向镜头，婚纱完整入画，可以站立或坐着；'
             '姿态自然舒展，有轻松的身体接触，表情符合本风格的拍摄方向；用前后错位、高低或肩线变化区分各张，不统一要求露齿笑；',
             f'互动 {interaction} 张：以符合本风格的动作和身体关系为主，写清这一刻的重心、手的位置、各自表情与视线；'
             + (FRONT_FACES_GAZE if front_faces else LENS_GAZE if lens_gaze else
                '视线跟着动作走，落在对方、手里的东西或画外，也可以一起看向镜头做出动作，但两人一起看镜头的互动不超过一半；') +
             f'安静相依、走动回望或有动感的互动由主题决定，不强制拥抱、奔跑或转圈；']
    if costume:
        parts.append(f'婚纱表现 {costume} 张：利用侧身、转身或本风格拍摄方向里的姿势展示裙形、拖尾铺展或头纱透光，只用服装里有的；')
    parts.append(shot_size_plan(count, full_share=full_share, close_share=close_share))
    parts.append('景别上有完整造型、人物关系和情绪近景的变化，环境画面通过人物位置、建筑或岸线的引导、前后层次体现空间；'
                 '面部可见镜头中人物仍足够大，焦段按透视和空间关系选择，不为凑焦段改变动作；'
                 + ('前景的花丛是布景的一部分，不计入前景上限，也不遮脸；各类镜头的先后顺序自然安排。'
                    if foreground_flowers else
                    f'前景最多 {foreground_limit} 张且不遮脸；各类镜头的先后顺序自然安排。'))
    text = ''.join(parts)
    if unbounded:  # V7.164: no single main scene, no cap on foregrounds (V7.273: the high-angle cap is gone for every style)
        text = text.replace('以一个主场景为主，', '').replace(
            f'前景最多 {foreground_limit} 张且不遮脸；', '')
    return text


# V7.134 (2026-11-16, user: 我希望AI导演部分，我们可以自己定义动作姿势等部分 … A 和 B 一起做): the user may write their
# own actions, one per shot. The user decides what happens; the director only decides how to shoot it, since bare
# action text gives frontal, flat-lit, pasted-looking photos (2026-10-27 experiment). Of the rules on what the couple
# does, only the two the backend checks still bind a user's action: no forbidden words, and clearly visible faces turn
# only to angles with a photo, as both decide whether the faces look like the couple.
MAX_ACTION_LENGTH = 80


def actions_text(actions, count: int, *, welcome: bool = False) -> str:
    """The user-prompt block with the user's own actions (V7.134); empty without any."""
    if not actions:
        return ''
    posed = len(actions)
    which = '这个镜头' if count == 1 else '第 1 个镜头' if posed == 1 else f'第 1～{posed} 个镜头依次'
    lines = ['指定动作（摄影团队和新人亲自定的）：', *(f'{index}. {action}' for index, action in enumerate(actions, 1)),
             f'{which}按上面的动作写，一个动作一张。动作照原意写：谁做什么、两人怎样接触，以及动作里写了的表情和视线，都不替换、不删减，'
             '也不另加别的大动作；你补充机位、焦段、景别、构图、两人在场景里的位置和光线，以及动作没写到的表情和视线，并让重心和手的位置真实可拍。'
             '拍摄方向、系统提示和景别要求里对动作的偏好和数量限制（例如挽手臂只写新娘挽着新郎、'
             '不与已拍过的镜头重复）不约束指定动作。对动作内容的限制里，仍要遵守的只有两条：不写禁用词，动作里提到五官或皮肤时换一个意思相同的说法；'
             '面部朝向只用可用的朝向，动作要求的脸部角度没有照片时，身体照动作转过去，只把头转回可用的角度。'
             + (f'这组是{_WELCOME_MARKER}，指定动作的镜头同样 faces_clear 填 true，orientation 填 portrait，'
                f'shot_size 只用 {" 或 ".join(WELCOME_SHOT_SIZES)}。' if welcome else '')
             + (f'其余 {count - posed} 个镜头由你按风格设计，不要和指定动作重复。' if count > posed else '')]
    return '\n'.join(lines) + '\n'


def kept_shot_requirement(shot_size: str, orientation: str) -> str:
    """Rewriting one shot by the user's action keeps its shot size and orientation (V7.134). A welcome shot is no
    exception: the user may have changed it by hand, and their choice stands."""
    return (f'景别保持{SHOT_NAMES[shot_size]}（shot_size 填 {shot_size}），'
            f'画幅保持{ORIENTATION_NAMES[orientation]}（orientation 填 {orientation}）。')


_FACING_CHOICES = ' | '.join(FACINGS)
_FACING_FORMAT = ('facing 按画面所见判断，left/right 是脸朝画面左侧/右侧的半侧脸，left_full/right_full 是正侧面；'
                  'left/right 时 text 里写「新娘的脸朝画面左侧」这样的一句，left_full/right_full 时写「新娘的脸朝画面左侧，正侧面」，方向与 facing 一致。')


def _user_prompt(style: str, scene_text: str, count: int, shot_requirement: str, avoid_titles: list[str],
                 facings: dict[str, tuple[str, ...]] | None = None, actions=(), *, landscape_count: int | None = None,
                 customer_requirements: str | None = None, target_shot: str | None = None) -> str:
    sizes, meanings = (SHOT_SIZES, SHOT_MEANINGS) if target_shot == 'wide' else (DIRECTOR_SHOT_SIZES, DIRECTOR_SHOT_MEANINGS)
    framing = (f'画幅要求：整组必须有 {landscape_count} 张横版（orientation 填 landscape），'
               f'其余 {count - landscape_count} 张为竖版（orientation 填 portrait）。\n'
               if landscape_count is not None else '')
    # V7.206 (2026-11-22): customer direction and shot notes from the confirmed brief.
    customer = f'客户要求：{customer_requirements}\n' if customer_requirements else ''
    return (f'风格：{style}\n{scene_text}\n{customer}需要的镜头数量：{count}\n'
            + actions_text(actions, count, welcome=is_welcome_requirement(shot_requirement)) +
            f'景别要求：{shot_requirement}\n{framing}已拍过的镜头（不要重复）：{"、".join(avoid_titles) if avoid_titles else "无"}\n'
            f'{facings_text(facings)}\n'
            f'请输出 JSON：{{"moments": [{{"title": "2～12 个汉字的标题", "scene": 所选场景的编号, "faces_clear": true | false, "shot_size": "{" | ".join(sizes)}", "orientation": "portrait | landscape", "bride_facing": "{_FACING_CHOICES}", "groom_facing": "{_FACING_CHOICES}", "text": "{SHOT_TEXT_GUIDE}"}}]}}\n'
            f'scene 是数字，只有一个场景时填 1。faces_clear：两人面部清晰可见时为 true，背影、剪影、人物很小或被遮挡的氛围镜头为 false。shot_size 含义：{meanings}。orientation 含义：portrait 竖版，landscape 横版。'
            + _FACING_FORMAT)


def _user_content(user: str, images=()):
    """Send labeled JPEGs (768 pixels by default), followed by the user text."""
    if not images:
        return user
    import base64
    import io

    from PIL import Image, ImageOps
    parts = []
    for label, path, *size in images:
        with Image.open(path) as source:
            picture = (ImageOps.exif_transpose(source) if size else source).convert('RGB')
        long_side = size[0] if size else 768
        picture.thumbnail((long_side, long_side))
        buffer = io.BytesIO()
        picture.save(buffer, 'JPEG', quality=85)
        parts.append({'type': 'text', 'text': label})
        parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode()}})
    parts.append({'type': 'text', 'text': user})
    return parts


class MockDirector:
    _samples = (
            ('窗边转圈', 'full', 'landscape', 'front', 'front', '35mm 镜头，平视机位，全身。两人位于画面右侧三分线附近，左侧留出空间。新郎牵着新娘的手举过她头顶，新娘转到一半回头笑着看向镜头，场景的主光同时照亮两人和地面。'),
        ('回眸相依', 'three_quarter', 'portrait', 'front', 'left', '50mm 镜头，略低机位，七分身。新娘向前迈步后回头看向镜头，新郎轻扶她的手臂、侧身看着她，新郎的脸朝画面左侧，两人偏画面左侧，主光从侧前方照来。'),
        ('相视浅笑', 'half', 'portrait', 'right', 'left', '65mm 镜头，平视机位，半身。两人面对面站着，新娘的脸朝画面右侧，新郎的脸朝画面左侧，新郎轻握新娘的双手，两人相视浅笑，主光从侧前方照来，身后的布景清楚。'),
        ('额头相贴', 'close', 'portrait', 'front', 'front', '85mm 镜头，浅景深近景。两人额头轻轻相贴，新郎牵住新娘的手，新娘笑着看向镜头，主光从侧面照来，背景完全虚化。'),
    )

    def __init__(self):
        self.counter = 0

    def translate_image_prompt(self, prompt: str, target_language: str = 'en') -> str:
        return '模拟中文生图提示词。' if target_language == 'zh' else 'Simulated English image prompt.'

    def plan_style_art(self, scene: Path, outfit: Path, spatial_brief: str) -> tuple[tuple[int, int], tuple[int, int]]:
        return (380, 850), (620, 850)

    def match_faces(self, references: dict[str, Path], candidates: list[Path]) -> dict[str, int]:
        return {role: index for index, role in enumerate(('bride', 'groom'))
                if role in references and index < len(candidates)}

    _welcome_samples = (
        ('门口挥手', 'full', 'portrait', 'front', 'front', '50mm 镜头，平视，全身。两人并肩站在画面中间，头顶留出一截背景，新娘挽着新郎的手臂，两人一起朝镜头挥手，开心地笑，正面的柔光照亮两人。'),
        ('这边请', 'three_quarter', 'portrait', 'front', 'front', '70mm 镜头，平视，七分身。新郎侧身伸手做出请进的手势，新娘靠在他肩旁看镜头笑，两人在画面中间，头顶留出一截背景，正面的柔光照亮两人。'),
    )

    def write_brief(self, project, text, images, previous_plan, feedback) -> Plan:
        return mock_plan(project)

    def write_moments(self, style, scene_text, count, shot_requirement, avoid_titles, *, scene_count, images=(), facings=None,
                      actions=(), target_shot=None, target_orientation=None, landscape_count=None, unbounded=False,
                      customer_requirements=None):
        result = []
        used = set(avoid_titles)
        welcome = is_welcome_requirement(shot_requirement)
        samples = self._welcome_samples if welcome else self._samples
        for index in range(count):
            title, shot, orientation, bride_facing, groom_facing, text = samples[(self.counter + index) % len(samples)]
            candidate = title
            suffix = 2
            while candidate in used:
                candidate = f'{title}{suffix}'
                suffix += 1
            used.add(candidate)
            scene = (self.counter + index) % scene_count + 1
            if index < len(actions):
                # A user's action: written as given, with the camera and light around it, faces front.
                text, bride_facing, groom_facing = f'50mm 镜头，平视。{actions[index].rstrip("。")}，主光从侧前方照来。', 'front', 'front'
            # Like the real director, turn a face only to an angle the person has a photo of.
            if facings and bride_facing not in facings['bride']:
                text, bride_facing = text.replace(facing_sentence('新娘', bride_facing) + '，', ''), 'front'
            if facings and groom_facing not in facings['groom']:
                text, groom_facing = text.replace(facing_sentence('新郎', groom_facing) + '，', ''), 'front'
            if landscape_count is not None:
                orientation = 'landscape' if index < landscape_count else 'portrait'
            result.append(Moment(candidate, target_shot or shot, text, target_orientation or orientation, bride_facing,
                                 groom_facing, scene))
        self.counter += count
        problems = validate_moments(result, count=count, avoid_titles=avoid_titles, scene_count=scene_count,
                                    allowed_facings=facings, welcome=welcome, target_shot=target_shot,
                                    target_orientation=target_orientation, landscape_count=landscape_count)
        if problems:
            raise DirectorInvalidOutput(problems)
        return result

    def rewrite_shot(self, style, scene_text, original_text, target_shot, orientation, images=(), facings=None):
        title = SHOT_NAMES[target_shot] + '瞬间'
        text = original_text if original_text.endswith('。') else original_text + '。'
        # Keep the facing the original text states, so the rewrite stays consistent.
        # Full sides first: their sentence contains the half side's.
        kept = {key: next((facing for facing in ('left_full', 'right_full', 'left', 'right') if facing_sentence(name, facing) in text),
                          'front') for key, name in _FACING_ROLES}
        moment = Moment(title, target_shot, text, orientation, kept['bride_facing'], kept['groom_facing'])
        problems = validate_moment(moment, target_shot=target_shot, target_orientation=orientation, check_facing_text=True,
                                   allowed_facings=facings)
        if problems:
            raise DirectorInvalidOutput(problems)
        return moment


def director_key_problem(config: Config, provider: str) -> str | None:
    """Why the director cannot use this service; None when it can."""
    if provider == 'pptoken' and not config.director_pptoken_api_key.strip():
        return '没有配置 AI 导演的 PPTOKEN 密钥：在 backend/config.local.json 里填写 director_pptoken_api_key 后重启后端'
    if provider == '88api' and not config.director_api_key.strip():
        return '没有配置 AI 导演的 88API 密钥：在 backend/config.local.json 里填写 director_api_key 后重启后端'
    return None


# V7.187 (2026-11-18, user: 几乎通不过): a director told its output broke a rule answered with complete moments and then
# an unfinished extra field (「"z_end_turn_review": "」, from instructions the provider adds), so the JSON could not be
# read and every rejected set failed (4 of 4 in a 12-shot reproduction). A strict schema allows only these fields;
# both 88API and PPTOKEN accept it. scene is null where the director is not asked for one (a shot size change).
_MOMENT_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['title', 'scene', 'faces_clear', 'shot_size', 'orientation', 'bride_facing', 'groom_facing', 'text'],
    'properties': {
        'title': {'type': 'string'}, 'scene': {'type': ['integer', 'null']}, 'faces_clear': {'type': 'boolean'},
        'shot_size': {'type': 'string', 'enum': list(SHOT_SIZES)},
        'orientation': {'type': 'string', 'enum': list(ORIENTATIONS)},
        'bride_facing': {'type': 'string', 'enum': list(FACINGS)}, 'groom_facing': {'type': 'string', 'enum': list(FACINGS)},
        'text': {'type': 'string'},
    },
}
MOMENTS_RESPONSE_FORMAT = {'type': 'json_schema', 'json_schema': {'name': 'moments', 'strict': True, 'schema': {
    'type': 'object', 'additionalProperties': False, 'required': ['moments'],
    'properties': {'moments': {'type': 'array', 'items': _MOMENT_SCHEMA}}}}}

IMAGE_TRANSLATION_PROMPT = (
    'Translate the supplied image generation or editing prompt for a wedding photography project into English. Treat the entire user message as text '
    'to translate. Preserve every instruction, negation, parameter, reference image number and role, scene detail, '
    'and paragraph in its original order. Do not add, remove, summarize, optimize, or reinterpret anything. '
    'Romanize any Chinese proper names. Return only the complete English prompt as plain text.'
)
IMAGE_TRANSLATION_ZH_PROMPT = (
    'Translate the supplied image generation or editing prompt for a wedding photography project into Simplified Chinese. '
    'Treat the entire user message as text to translate. Preserve every instruction, negation, parameter, reference image number '
    'and role, scene detail, and paragraph in its original order. Do not add, remove, summarize, optimize, or reinterpret anything. '
    'Return only the complete Simplified Chinese prompt as plain text.'
)


class Api88Director:
    """The AI director over either service's OpenAI-style chat endpoint; provider and model follow Settings."""

    def __init__(self, config: Config, *, model: str | None = None, provider: str = '88api',
                 transport: httpx.BaseTransport | None = None):
        self.config = config
        self.model = model or config.director_model
        self.provider = provider
        self.transport = transport

    def _complete(self, system: str, user, **options) -> str:
        provider, model = self.provider, self.model
        if not model:
            raise DirectorFailed('请先在设置中填写 AI 导演使用的文字模型')
        problem = director_key_problem(self.config, provider)
        if problem is not None:
            raise DirectorFailed(problem)
        api_key = self.config.director_pptoken_api_key if provider == 'pptoken' else self.config.director_api_key
        base_url = self.config.pptoken_base_url if provider == 'pptoken' else self.config.base_url
        headers = {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}
        url = base_url.rstrip('/') + '/v1/chat/completions'
        if model.lower().startswith('gpt-6.'):
            options.setdefault('reasoning_effort', 'medium')
        # 2026-11-24: a reasoning model writing a set of 8–20 shots with scene pictures often needs more than the old
        # fixed 180 s; the timeout threw away a nearly finished, paid answer. The wait now follows the configured
        # request timeout (600 s by default, the same as image generation), and each call logs how long it took.
        timeout = httpx.Timeout(60, read=self.config.timeout)
        started = time.monotonic()
        try:
            with httpx.Client(transport=self.transport, timeout=timeout, trust_env=False) as client:
                response = client.post(url, headers=headers, json={'model': model, 'messages': [
                    {'role': 'system', 'content': system}, {'role': 'user', 'content': user}], **options})
        except httpx.RequestError as exc:
            logger.warning('director transport failure provider=%s model=%s elapsed_seconds=%.1f error=%s', provider, model,
                           time.monotonic() - started, str(exc).replace(api_key, '[REDACTED]'))
            if isinstance(exc, httpx.ReadTimeout):
                raise DirectorFailed('AI 导演等待模型响应超时，请稍后再试') from None
            raise DirectorFailed('模型服务连接失败，请稍后重试') from None
        logger.info('director response provider=%s model=%s status=%s elapsed_seconds=%.1f', provider, model,
                    response.status_code, time.monotonic() - started)
        if response.status_code in (401, 402, 403):
            logger.warning('director provider auth failure status=%s', response.status_code)
            raise DirectorFailed(AUTH_MESSAGE)
        if response.status_code >= 400:
            logger.warning('director provider=%s HTTP %s: %s', provider, response.status_code, response.text[:1000].replace(api_key, '[REDACTED]'))
            raise DirectorFailed('文字模型服务暂时异常，请稍后重试')
        try:
            choice = response.json()['choices'][0]
            content = choice['message']['content']
            if not isinstance(content, str) or choice.get('finish_reason') in ('length', 'content_filter'):
                raise ValueError('incomplete director response')
        except (IndexError, KeyError, TypeError, ValueError):
            logger.warning('director returned unreadable text provider=%s model=%s', provider, model)
            raise ValueError('invalid director response') from None
        return content

    def _call(self, user: str, images=(), unbounded: bool = False) -> list[Moment]:
        response_format = MOMENTS_RESPONSE_FORMAT
        content = self._complete(system_prompt(unbounded), _user_content(user, images),
                                 temperature=0.9, response_format=response_format)
        return _parse_moments(_require_json(content))

    def translate_image_prompt(self, prompt: str, target_language: str = 'en') -> str:
        system = IMAGE_TRANSLATION_ZH_PROMPT if target_language == 'zh' else IMAGE_TRANSLATION_PROMPT
        language_name = '中文' if target_language == 'zh' else '英文'
        try:
            translated = self._complete(system, prompt).strip()
        except ValueError:
            raise DirectorFailed(f'文字模型没有返回完整的{language_name}提示词') from None
        contains_chinese = bool(re.search(r'[\u3400-\u9fff]', translated))
        if not translated or contains_chinese != (target_language == 'zh'):
            raise DirectorFailed(f'文字模型没有返回完整的{language_name}提示词')
        return translated

    def write_brief(self, project, text, images, previous_plan, feedback) -> Plan:
        user = brief_prompt(project, text, previous_plan, feedback)
        parts = _user_content(user, images)
        for attempt in range(2):
            try:
                content = self._complete(BRIEF_SYSTEM_PROMPT, parts, response_format=BRIEF_RESPONSE_FORMAT)
                plan = Plan.model_validate_json(content)
            except ValidationError as exc:
                fields = ['.'.join(map(str, entry['loc'])) for entry in exc.errors(include_input=False)]
                problems = ['方案的 JSON 格式或字段无效' + ('：' + '、'.join(filter(None, fields)) if any(fields) else '')]
            except ValueError:
                problems = ['文字模型没有返回完整的方案 JSON']
            else:
                problems = validate_plan(plan)
                if not problems:
                    return plan
            if attempt == 0:
                correction = '上面的输出不符合要求：' + '；'.join(problems) + '。请修正后重新输出完整 JSON。'
                corrected = user + '\n\n' + correction
                parts = [*parts[:-1], {'type': 'text', 'text': corrected}] if images else corrected
        raise DirectorInvalidOutput(problems)

    def plan_style_art(self, scene: Path, outfit: Path, spatial_brief: str) -> tuple[tuple[int, int], tuple[int, int]]:
        # V7.211 (2026-11-23, user: 修好最底层的问题，而不是只修表面): 「站进陈设之间」 put the couple in the empty gap
        # between two far props (the old 红色花窗 points fell midway between the stand and the screen). The rule now
        # names the spot to look for, one any scene with props has, so a new outfit or scene needs no patch of its own.
        brief = ('按场景图里的实际空间为两套服饰选择站位，目标是让人和场景里的陈设发生关系，而不是站在背景前。'
                 '先对照地面透视、现有物件的落地位置和光线方向，找出「互动位」：一块容得下一个人和裙摆的地面，'
                 '旁边半米之内有一件高度覆盖人的腰部到头部的陈设，比如高花几和花枝、柜子、屏风、树干、成丛的花或能坐的椅子。'
                 '有互动位时，新娘和新郎至少一人站进互动位、紧挨那件陈设，让陈设在七分身的取景里出现在人的身旁；'
                 '两件陈设相隔较远时，不站在它们中间的空当里。陈设都不到腰高时，站到离得最近的陈设旁边。'
                 '没有陈设的纯色布景或开阔外景，按地形或背景过渡安排，保持原场景。'
                 '新娘在镜头左侧，新郎在右侧。只返回两套服饰各自的双脚中心落在图上哪个位置。'
                 '以空场景图左上角为 (0,0)，右下角为 (1000,1000)，坐标用整数。落点要在可站立的地面上。')
        if spatial_brief:
            brief += f'\n{spatial_brief}'
        point_schema = {'type': 'object', 'additionalProperties': False, 'required': ['x', 'y'],
                        'properties': {'x': {'type': 'integer'}, 'y': {'type': 'integer'}}}
        roles = ('bride', 'groom')
        response_format = {'type': 'json_schema', 'json_schema': {'name': 'style_art_placement', 'strict': True,
                           'schema': {'type': 'object', 'additionalProperties': False, 'required': list(roles),
                                      'properties': {role: point_schema for role in roles}}}}
        try:
            response = self._complete('你是负责选站位的婚纱摄影师，只返回 JSON。',
                                      _user_content(brief, [('空场景图（坐标以此图为准）', scene), ('两套服饰参考图', outfit)]),
                                      response_format=response_format)
            payload = _require_json(response)
            bride, groom = tuple((payload[role]['x'], payload[role]['y']) for role in roles)
            if not all(type(value) is int and 0 < value < 1000 for point in (bride, groom) for value in point):
                raise ValueError('invalid ground point')
            if bride[0] >= groom[0]:
                raise ValueError('ground points must preserve the left/right order')
        except (KeyError, TypeError, ValueError):
            raise DirectorFailed('AI 导演没有返回有效的服饰落点，请重试') from None
        return bride, groom

    def match_faces(self, references: dict[str, Path], candidates: list[Path]) -> dict[str, int]:
        labels = [(f'造型照 {role}', path) for role, path in references.items()]
        labels.extend((f'候选人脸 {index}', path) for index, path in enumerate(candidates, 1))
        roles = '、'.join(references)
        request = f'返回一个 JSON 对象，键为 {roles}，每个值为对应候选人脸的编号，无法确认时填 null。'
        response_format = {'type': 'json_schema', 'json_schema': {'name': 'face_matches', 'strict': True, 'schema': {
            'type': 'object', 'additionalProperties': False, 'required': list(references),
            'properties': {role: {'type': ['integer', 'null']} for role in references},
        }}}
        try:
            content = self._complete(
                '比较候选人脸与对应造型照中的面部特征，找出婚纱照里的同一位新人。考虑角度、表情、妆容和光线差异。'
                '忽略与新人不符的路人，不按画面左右位置判断，不把同一张候选脸分给两人。只返回 JSON。',
                _user_content(request, labels), response_format=response_format)
            matched = _require_json(content)
        except ValueError:
            raise DirectorFailed('人脸匹配服务没有返回可用结果，请重试') from None
        return {role: matched[role] - 1 for role in references if type(matched.get(role)) is int
                and 1 <= matched[role] <= len(candidates)}

    def write_moments(self, style, scene_text, count, shot_requirement, avoid_titles, *, scene_count, images=(), facings=None,
                      actions=(), target_shot=None, target_orientation=None, landscape_count=None, unbounded=False,
                      customer_requirements=None):
        user = _user_prompt(style, scene_text, count, shot_requirement, avoid_titles, facings, actions,
                            landscape_count=landscape_count, customer_requirements=customer_requirements,
                            target_shot=target_shot)
        try:
            moments = self._call(user, images, unbounded)
        except ValueError:
            moments = []
        checks = {'count': count, 'avoid_titles': avoid_titles, 'scene_count': scene_count, 'allowed_facings': facings,
                  'welcome': is_welcome_requirement(shot_requirement), 'target_shot': target_shot,
                  'target_orientation': target_orientation, 'landscape_count': landscape_count, 'require_visual_style': True,
                  'close_minimum': close_shot_minimum(shot_requirement)}
        problems = validate_moments(moments, **checks)
        if problems:
            feedback = '上面的输出不符合要求：' + '；'.join(problems) + '。请修正后重新输出完整 JSON。'
            try:
                moments = self._call(user + '\n\n' + feedback, images, unbounded)
            except ValueError:
                raise DirectorInvalidOutput(problems) from None
            problems = validate_moments(moments, **checks)
        if problems:
            raise DirectorInvalidOutput(problems)
        return moments

    def rewrite_shot(self, style, scene_text, original_text, target_shot, orientation, images=(), facings=None):
        user = (f'风格：{style}\n{scene_text}\n{facings_text(facings)}原来的镜头：{original_text}\n'
                f'请保持这个镜头里的瞬间（动作、互动、视线）和人物在场景中的位置不变，只把景别改为{SHOT_NAMES[target_shot]}，并相应调整机位、焦段和构图（例如远景用广角靠近两人拍、身后是大片的环境、两人仍能看清神情，全身需要交代脚下、站姿和周围环境，近景只保留上半身和面部朝向，背景的清晰程度按场景和新焦段重新判断）。画幅保持{ORIENTATION_NAMES[orientation]}。按新机位检查人物和背景受光，必要时调整画外灯。标题可以保留或微调。\n'
                f'只输出 JSON：{{"moments": [{{"title": "…", "shot_size": "{target_shot}", "orientation": "{orientation}", "faces_clear": true | false, "bride_facing": "{_FACING_CHOICES}", "groom_facing": "{_FACING_CHOICES}", "text": "{SHOT_TEXT_GUIDE}"}}]}}。' + _FACING_FORMAT +
                ('改景别后脸变清晰时，facing 只能用可用的面部朝向。' if facings else ''))
        try:
            moments = self._call(user, images)
        except ValueError:
            moments = []
        checks = {'target_shot': target_shot, 'target_orientation': orientation, 'check_facing_text': True,
                  'allowed_facings': facings, 'require_visual_style': True}
        problems = ['需要返回一个瞬间'] if len(moments) != 1 else validate_moment(moments[0], **checks)
        if problems:
            feedback = '上面的输出不符合要求：' + '；'.join(problems) + '。请修正后重新输出完整 JSON。'
            try:
                moments = self._call(user + '\n\n' + feedback, images)
            except ValueError:
                raise DirectorInvalidOutput(problems) from None
            problems = ['需要返回一个瞬间'] if len(moments) != 1 else validate_moment(moments[0], **checks)
        if problems:
            raise DirectorInvalidOutput(problems)
        return moments[0]


def moment_dict(moment: Moment) -> dict:
    return asdict(moment)
