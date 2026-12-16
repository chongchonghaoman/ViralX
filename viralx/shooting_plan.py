"""Assemble a shooting script in the order of a single reference video."""
import math
import re

from . import tutorial_plan


def observation_keys(count):
    return tuple(f"frame{i}" for i in range(1, count + 1)) + ("lesson",)


def script_keys(count, has_speech=False):
    fields = ("name", "shot", "line", "caption", "sound")
    if has_speech:
        fields = ("name", "gist", "shot", "line", "caption", "sound")
    return ("match", "setup") + tuple(
        f"{field}{i}" for i in range(1, count + 1)
        for field in fields
    )


def reference_groups(duration, cuts, maximum=9):
    """Keep opening/closing shots intact. Group interior cuts without losing them."""
    ends = sorted(set(t for t in cuts if 0 < t < duration))
    if len(ends) < 2:
        return []
    groups = [[start, end] for start, end in zip([0.] + ends, ends + [duration])]
    # Merge the shortest adjacent interior pair, retaining the original PTS list.
    while len(groups) > maximum:
        index = min(range(1, len(groups) - 2), key=lambda i: groups[i + 1][-1] - groups[i][0])
        groups[index:index + 2] = [groups[index] + groups[index + 1][1:]]
    return groups


def shot_timing(duration, count, starts=None):
    """Use source group boundaries or measured PTS. Never reserve a hook or CTA."""
    if not math.isfinite(duration) or duration <= 0 or not 3 <= count <= 32:
        raise ValueError("invalid source duration or frame count")
    ticks = max(count, round(duration * 10))
    if starts is not None and len(starts) == count:
        cuts = [0] + [round(t * 10) for t in starts[1:]] + [ticks]
        if all(a < b for a, b in zip(cuts, cuts[1:])):
            return [(a / 10, b / 10) for a, b in zip(cuts, cuts[1:])]
    cuts = [round(i * ticks / count) / 10 for i in range(count + 1)]
    return list(zip(cuts, cuts[1:]))


def line_limit(seconds):
    return min(34, max(3, int(seconds * 3.8)))


# Never infer switch performance from a screen recording or a keyboard silhouette.
_RISK = re.compile(
    r"磁吸|磁力|磁铁|自[动行]弹|响应精准|延迟|迟滞|更快|最快|不累|不会累|不滑|无噪|秒[变换杀]|稳定性|"
    r"百分之百|100%|永久|绝对|保证|永不|彻底|一滴不剩|零残留|不[粘沾堵漏掉烫]|全[清空落]|"
    r"自动|腾空飞溅|[零一二三四五六七八九十\d.]+\s*秒(?:钟)?(?:搞定|完成|出粉|出杯|装好)|"
    r"不用(?:拆洗|洗|清洁)|免洗|不必洗|咖啡液|咖啡滴落|贴墙|按压固定|下压固定|"
    r"[0-9.]+\s*(?:hz|ms|mah|mm|cm|厘米|毫米|瓦|分贝|毫秒|小时|元)|"
    r"真爱|顺滑|顺畅|不卡|很稳|真稳|挺稳|快又准|快准狠|高效|精准|易用|舒服|舒适|不输|超顺|省力|挺好|好用|贴心|刚好合适|没得挑|离不开|高端|光滑|轻盈|沉浸|精致|手感|踏实|真香|一粒不剩|轻松|特别棒|不费[劲力]|耐用|丝滑|流畅|全网|下单|抢购|优惠|折扣|半价|原价", re.I)
_FACT = re.compile(
    r"磁轴鼠标|磁轴开关|磁轴耳机|磁轴手柄|换掉|换上|替换掉|替换成|拆掉|拆下|拆装|改造|装上|改成|换成|"
    r"塑料|锌壳|铝壳|碳纤维|铝合金|合金|硅胶|材质|轻便|方便携带|随身携带|省力|更方便|更好|更优|更强|"
    r"[A-Za-z]{2,}[A-Za-z0-9._-]*|\d+(?:\.\d+)?%?|旗舰|顶级|升级|性能|表现优异|强大|省空间|自定义|调校|换色|反应|响应|"
    r"轻巧|便携|轻量|磁性|锌合金|专属|金属|透明外壳|白键|黑键|白色|黑色|灰色|红色|侧键|触发|复位|换件|改装|更换|替换|原厂|型号|"
    r"悬空展示|固定安装|稳固|贴灯|启动|开机|电源键|定时|配件|拆装|拔键|拆机|拆下键帽|拆卸键帽|拆开键盘|快速触发|调节触发|快拆|热插拔|防水|可调|遥控|声控|触控|免打孔|"
    r"无[线绳]|蓝牙|充电|续航|调光|调色|按[钮扭]|按键开关|电池|研磨度|粗细|刻度|旋钮|萃取|压粉|不锈钢|纯铜|实木|静音|RGB", re.I)


def _unsafe(text, fact):
    return bool(_RISK.search(text) or any(token.casefold() not in fact.casefold()
                                         for token in _FACT.findall(text)))


def _duration_text(value):
    return f"{value:.1f}".removesuffix(".0")


def _clean_line(value, limit):
    value = re.sub(r"^(?:口播|旁白|台词|字幕)[：: ]*", "", value.strip("「」“”\" "))
    # Cut at a phrase boundary only. Don't turn half a sentence into a claim.
    if len(value) <= limit:
        return value
    first = re.split(r"[，,！!。？?、]", value)[0]
    return first if 3 <= len(first) <= limit else ""


# Claims must come from the product brief. Actions and objects must come from
# this source group. A keyboard alone never implies a game or a sound quiz.
_NEW_PLOT = re.compile(
    r"简介|链接|欢迎留言|关注|购买|指引结束|结尾引导|性能|持械|猜猜|盲听|猜[一哪我]|揭晓|答案[是就]|悬念|评论区|关注我|你觉得|你会选|你喜欢|"
    r"点赞|点个赞|购买|点击链接|下单|私信|快来|记得收藏|更丝滑|超好用|可选优化|优化建议|原片(?:说|音|原声)")
_VISUAL_CUES = (
    r"游戏|练习场", r"手柄|控制器", r"换向|左右移动|方向键", r"空格", r"退格",
    r"包装|盒|外箱|开箱", r"开箱|打开", r"打字|敲击|敲打|键入|击键|按键|按压|按下|手指按|手按",
    r"暗光|夜间", r"压下研磨|研磨声", r"计数器|滴答", r"清理|残粉|清空|倒空|清洁", r"手柄|把手", r"旋转|转动|轻转", r"灯头|调节", r"开始研磨|研磨声",
    r"麦克风入镜|麦克风和|绿植|植物", r"轴体|开关", r"鼠标", r"走廊", r"接粉|出粉", r"另一只|换手",
    r"倒入|倒出|倾倒", r"灯亮|亮灯|点亮|发光|亮着|亮起|光照|灯光|光线照",
    r"关灯|熄灭|熄灯", r"拆卸|拆开|拔出|拆下|拆机|拔键",
)


def _aligned(text, observed, fact):
    if not text or _unsafe(text, fact) or _NEW_PLOT.search(text):
        return False
    return all(not re.search(p, text) or re.search(p, observed) for p in _VISUAL_CUES)


def _grounded_line(line, observed, fact):
    """An original testimonial is not evidence for our own product."""
    if not _aligned(line, observed, fact) or line in ("留现场声", "无口播", "未采集", "无台词"):
        return ""
    if re.search(r"比.{0,10}更|更[加优好方便轻稳强]|提升|优于|改善|改进|改良|升级|优化|方便|轻便|体验", line):
        return ""
    # Require the proposed operation and the product capability independently.
    # Describing a replacement in the source subtitles alone is insufficient.
    if re.search(r"换[掉上成]|更换|替换|拆[下装开掉]|拔[下出]|装上|改装", line):
        if not re.search(r"换[掉上成]|更换|替换|拆[下装开掉]|拔[下出]|装上|改装", observed):
            return ""
    return line


def _framing(obs):
    for pattern, name, instruction in (
        (r"全黑|黑场|黑屏", "黑场", "画面切黑，保持这一段的时长。"),
        (r"键盘.*上方操作|双手在.*键盘上操作", "双手就位", "把键盘平放在桌面，双手从下缘入画，指尖停在原片的键位区域。"),
        (r"灯.*亮|亮着的灯", "亮灯入画", "正面拍亮着的灯和手的位置，沿用原片里灯体与背景的大小关系。"),
        (r"萃取|咖啡入杯", "咖啡入杯", "近景保留出液口和杯口的距离，焦点落在杯沿。沿用原片的咖啡机场景，区分咖啡机和磨豆机。"),
        (r"粉碗|压粉器", "粉碗近景", "贴近桌面拍手与粉碗，焦点落在接触点。用单独的冲煮器具完成原片动作。"),
        (r"出粉口|接粉", "杯口就位", "侧面拍杯口和出粉位置，手放在杯侧，画面让出接粉的空间。"),
        (r"墙画上方装有灯|灯在画框上", "画灯全景", "正对墙面，保留灯体、画框和沙发的高低关系，画框边缘与画面平行。"),
        (r"手指按|手按键|手按.*键盘", "手指落键", "侧上方近拍手指和键面，保留手指落点与周围键位，前后取景范围与原片一致。"),
        (r"手握鼠标", "鼠标近景", "对准手和鼠标，照原片保留桌沿和显示器的位置，前臂从同一侧入画。"),
        (r"侧边|边框", "侧边近景", "以侧边为焦平面，按原片手的位置托住实物，拍清边框和背景之间的轮廓。"),
        (r"包装|盒面|纸盒|盒子", "包装入画", "用自家包装对齐画面中的盒面角度和占比，手停在边缘，正面朝向保持一致。"),
        (r"拆卸|拆机|拆开|内部结构|拆下|拔键", "结构细节", "维持手部和实物的相对位置，镜头对准对应外沿。未确认能拆的部位保持原样。"),
        (r"打字|敲击|敲打|键入", "手部打字", "照着原片的手腕高度和键盘角度架机，连贯打完一段，手指落点始终留在画内。"),
        (r"手[托持握拿].{0,5}键盘|托举.{0,12}键盘", "手持键盘", "按原片握住键盘外沿，正面朝向镜头，保留键盘和桌面之间的距离。"),
        (r"手持|手握|手托|手扶|双手举|拿着|双手持", "手持近景", "按画面中手与实物的比例取景，握住对应边缘，手腕朝向和背景留白照原片摆放。"),
        (r"人物|男子|女子|男人|女人|人像", "人物入画", "对齐人物眼睛高度和肩线，照原片保留手势、视线方向与身后环境的比例。"),
        (r"俯视|俯拍|俯角|正上方", "俯拍细节", "从上方按相同俯角取景，让实物两端与画面边缘的间距和原片一致。"),
        (r"特写|近景|指尖", "局部特写", "贴近主体，照原片裁去画外部分，焦点落在相同的细节位置，背景保留虚实关系。"),
        (r"全景|沙发|客厅|桌面|墙面", "环境全景", "对齐背景边线与主体在画面中的高度，按原片保留四周环境和留白比例。"),
    ):
        if re.search(pattern, obs):
            return name, instruction
    return "主体取景", "以这一帧为准，对齐主体中心和上下边缘，沿用相同拍摄距离和背景层次。"


def _adaptation(observed, fact):
    """Translate unconfirmed operations into the closest filmable shot."""
    for pattern, name, cue, voice in (
        (r"刀盘|扳手|螺栓", "部件位置", "近景对准自家机身的对应位置，保留原片手部与机身的比例。用完整实物拍外观，不拆机。", "从机身这一侧看。"),
        (r"拆卸|拆开|拆下|拔键|拆机|内部结构|罐装|机械轴体", "局部结构", "同角度对准自家产品的可见细节，手指停在外沿，焦点从手指落到接缝，不拆装或加配件。", "把这里拉近看。"),
        (r"遥控", "手势指向", "保留手和背景的距离。前景换成空手指向产品，后景位置与原片一致。", "看手指的位置。"),
        (r"贴于|贴靠|贴在|粘贴|贴墙", "位置对齐", "保持原片手指与背景边缘的相对位置，靠近实物示意位置。固定方式以自家产品为准。", "先对齐这个位置。"),
        (r"可调|调光|调色|旋钮|触控|刻度|侧键", "侧面细节", "对准自家实物的相同位置，手指沿外缘示意，只展示可见结构。", "再看侧面这一处。"),
    ):
        if re.search(pattern, observed) and not re.search(pattern, fact):
            return name, cue, voice
    return None


def _spoken_focus(text, observed, target, previous=""):
    """Keep a verifiable topic when the original talks about unsupported specs.

    These are local, evidence-triggered substitutions. No shot is inserted,
    moved, or given dialogue just because of its number or product category.
    """
    def mentions(pattern):
        return re.search(pattern, text, re.I)

    if mentions(r"\b(here.s how|how to)\b") and mentions("best.*keyboard") and "键盘" in target:
        return "原片从一把游戏键盘引出后续演示。", "看这把。", "这把键盘"
    if mentions(r"how .*straf|怎么.*(?:换向|横移)") and "键盘" in target:
        return "原作者提问，游戏角色是怎么左右移动的。", "怎么换向的？", "左右换向"
    if "键盘" in target and mentions(r"\b[a-z] key\b|pressing [a-z]\b|[A-Za-z]键"):
        keys = re.findall(r"(?:pressing\s+([A-Z])\b|\b([A-Z])\s+key\b|([A-Z])键)", text)
        if len(keys) == 1 and mentions(r"switch|换到|切换"):
            keys = re.findall(r"pressing\s+([A-Z])\b", previous)[-1:] + keys
        ordered = list(dict.fromkeys("".join(key) for key in keys))
        if len(ordered) == 2:
            a, b = ordered
            if mentions(r"reset point|复位"):
                return f"原片讲解松开 {a} 键再按 {b} 键的过程。", f"看手指，先松开 {a}，再按下 {b}。", "松开再按"
            if mentions(r"switch|换到|切换"):
                return f"原片演示从 {a} 键切换到 {b} 键。", f"我先按 {a}，接着换到 {b}。", f"从 {a} 换到 {b}"
    if mentions(r"replace|replac(?:ing|ed)|更换|换掉") and mentions(r"case|switch|外壳|轴体"):
        line = ("顺着键盘边缘看，这里是外壳和键面相接的地方。" if "键盘" in observed
                else "把这里拉近，看看两边是怎么接在一起的。")
        return "原作者讲解更换部件的步骤。", line, "外沿与细节"
    if mentions(r"keycap|键帽") and "键盘" in target and mentions(r"match|setup|搭配"):
        return "原作者在比较键帽和整套桌面的搭配。", "放回桌上，看看键帽和桌搭放在一起的样子。", "键帽与桌搭"
    if mentions(r"comment|留言|评论") and not mentions(r"buy|购买"):
        return "原作者请观众评价刚才的变化。", "听完这段，你觉得怎么样？" if "打字" in observed else "你觉得怎么样？", "听听实录" if "打字" in observed else "实拍对照"
    if mentions(r"link in my bio|主页链接|简介链接"):
        return "原片引导观众去主页了解产品。", "想了解更多，可以看产品介绍。", "了解产品详情"
    if mentions(r"rapid trigger|快速触发") and "键盘" in target:
        return "原片介绍快速触发功能。", "我拿这把键盘，给你看一下手指是怎么换键的。", "操作示意"
    if mentions(r"other features|还有什么功能") and "键盘" in target:
        return "原片从按键演示转到其他功能。", "除了这几个键，再看看侧面。", "再看侧面"
    if mentions(r"actuation|触发点") and "键盘" in target:
        return "原片介绍按键触发设置。", "从这个角度，能看清手指放在哪儿。", "手指位置"
    if mentions(r"desk space|桌面空间"):
        return "原作者说明产品占用的桌面空间。", "放到桌上，旁边这些位置都能看清。", "桌面占位"
    return None


def _ambience(obs):
    for pattern, instruction in (
        (r"打字|敲击", "麦克风固定在键盘侧方，实录整段敲击，切换画面时保留原有节奏。"),
        (r"手指按|手按|按压", "话筒收近，单独录下手指接触与离开的声音，按画面同步。"),
        (r"手握鼠标", "麦克风放在桌沿，单独收鼠标接触桌面的声音。"),
        (r"杯|接粉", "话筒放在杯侧，保留杯子与台面的接触声。"),
        (r"手部未|没有手|手未", "收一条干净的室内底声，前后保持同一电平。"),
        (r"手|拿|握", "话筒靠近手部，收下拿放实物时的现场声。"),
    ):
        if re.search(pattern, obs):
            return instruction
    return "固定话筒位置，收一条与画面等长的环境声。"


def _optional_notes(source):
    """One or two shooting refinements, never an alternate script."""
    notes = []
    for pattern, suggestion in (
        (r"显示器|屏幕", "试录两秒检查屏幕横纹。若有闪烁，只调快门，机位保持不动。"),
        (r"包装|盒面|玻璃|反光|金属", "如果表面反光盖住细节，把柔光往侧面移，保留原来的取景角度。"),
        (r"灯光|灯体|亮着|照亮|点亮", "亮部发白时，先按最亮处锁定曝光，再拍同一组画面。"),
        (r"打字|敲击|按压", "操作声被桌面震动盖住时，给麦克风加一层软垫，保持原来的距离。"),
        (r"手部|手持|手握|手指|双手", "手容易挡住主体时，先在画外标好手腕落点，按原来的方向入画。"),
        (r"特写|近景|细节", "近拍容易跑焦，开拍前先在要看的细节处锁焦。"),
    ):
        for index, (observation, _) in enumerate(source, 1):
            if re.search(pattern, observation) and index not in {i for i, _ in notes}:
                notes.append((index, suggestion))
                break
        if len(notes) == 2:
            break
    return sorted(notes)


def _visual_product_detail(observed, fact):
    # Use brief details only at a source position that can actually show them.
    for pattern, required, name, line in (
        (r"接粉|出粉口", "可拆卸接粉杯", "接粉杯就位", "我把接粉杯对准出粉口。"),
        (r"画.{0,6}灯|亮着的灯|照亮", "暖白光", "画面上的暖白光", "这是暖白光落在画上的样子。"),
    ):
        if required in fact and re.search(pattern, observed):
            return name, line
    return None


def _filming_plan(target, fact, result, source, timing):
    transcript = result.get("transcript", [])
    shots = []
    for index, ((observed, _), (start, end)) in enumerate(zip(source, timing), 1):
        def field(key):
            return result.get(f"{key}{index}", "").strip("「」“”\" ")

        first, _, last = observed.partition(" → ")
        default_name, default_action = _framing(first)
        replacement = _adaptation(first, fact)
        same = index > 1 and observed == source[index - 2][0]
        spoken = transcript[index - 1] if transcript else ""
        gist = field("gist") if spoken else ""
        if gist in ("未采集", "无字幕", "留现场声"):
            gist = ""
        name = field("name").rstrip("。")
        if len(name) > 11 or not _aligned(name, observed, fact):
            name = default_name
        if re.search(r"(?:手握|手持|手托).*键盘", first) and "结构特性" in name:
            name = "手持键盘"
        action = re.sub(r"^机位[：: ]*", "", field("shot")).replace("；", "。")
        if len(action) < 18 or not _aligned(action, observed, fact) or (
                not last and re.search("切至|再切|切到|切尾|切回|段尾|淡出", action)):
            action = default_action
        caption = _clean_line(field("caption"), 12)
        line = _grounded_line(field("line"), observed, fact)
        if not _aligned(caption, observed, fact):
            caption = name
        if replacement:
            name, action, line = replacement
            caption = name
        if last:
            tail_swap = _adaptation(last, fact)
            if tail_swap:
                action = default_action + "段尾改拍" + tail_swap[0] + "。" + tail_swap[1]
            elif not re.search("再切|切至|切到|切尾|随后|接着|转至|段尾|切回|末帧", action):
                _, cue = _framing(last)
                action = action.rstrip("。") + "。段尾" + (
                    "沿用同一取景，与末帧的主体位置对齐。" if cue == default_action else cue)
        if same:
            action = "接上镜，沿用同一机位和主体位置。" + (replacement[1] if replacement else default_action)
            name, caption = shots[-1]["name"], shots[-1]["caption"]
        sound = field("sound")
        if (replacement or not _aligned(sound, observed, fact)
                or re.search(r"说|人声|台词|配音|朗读|轻声|无声|音效|无噪|无杂|旁白|无现场声|左右声道|耳麦|贴唇|嘴前|\+", sound)
                or len(sound) < 9):
            sound = _ambience(observed)
        detail = _visual_product_detail(observed, fact)
        if detail and not transcript and not replacement and not same and not any(
                s["caption"] == detail[0] for s in shots):
            caption, line = detail
        prior = transcript[index - 2] if transcript and index > 1 else ""
        focus = _spoken_focus(spoken, observed, target, prior) if spoken else None
        if focus:
            gist, new_line, new_caption = focus
            # Preserve specific authorized actions if the original and the brief agree.
            if not line or not any(token.strip() and token in line for token in _FACT.findall(fact)):
                line, caption = new_line, new_caption
        if not line and spoken and not same:
            # A description of our own action is safer than borrowing a claim.
            if "侧边" in observed:
                line = "先看侧面这条边，再把它放到桌上。"
            elif "打字" in observed:
                line = "接下来听一段实际打字的声音。"
            elif "鼠标" in observed and "键盘" in observed:
                line = "这是我把键盘和鼠标摆在一起的样子。"
            elif "键盘" in first and "键盘" in target:
                line = "现在把键盘放回桌上。" if "桌面" in observed else "看我的手放在哪儿。"
        if (transcript and not spoken) or (not transcript and (replacement or same or end - start < 2)):
            line = ""
        if not focus and re.search(r"[?？]", line) and not re.search(r"[?？]|how |why |what |吗|怎么", spoken, re.I):
            line = ""
        if re.search(r"全黑|黑场|黑屏", first):
            name, caption, line, action = "黑场", "画面转黑", "", default_action
        if not transcript and ("萃取" in observed or "粉碗" in observed):
            name = caption = default_name
            line = ""
        line = _clean_line(line, line_limit(end - start))
        if result.get("match") == "not_visible" and default_name != "黑场":
            name, caption, line = "取景对照", "外观实拍", ""
            framing = re.search(r"俯拍|俯角|平视|仰拍|特写|近景|中景|全景|侧面|正面", first)
            if framing:
                name = framing[0] + "对照"
            action = f"按原片主体的大小和位置摆放{target}，沿用景别、背景和取景方向。仅拍自家实物外观。"
            if re.search("手持|手握|手托|双手", first):
                action += "保留手部入画的位置和朝向。"
            sound = "录制这一处的环境声，保持现场收音。"
        if line and any(s["line"] == line for s in shots):
            line = ""
        if line and not re.search(r"[。？！?!…]$", line):
            line += "。"
        shots.append(dict(name=name, action=action, line=line, caption=caption, sound=sound,
                          gist=gist, start=start, end=end))
    return shots


def _edit_notes(index, groups, shots):
    if groups:
        cuts = groups[index][1:-1]
        if cuts:
            marks = "、".join(f"{cut:.2f}" for cut in cuts)
            return f"段内参考切点（原片秒数）为 {marks}。首尾按上方画面拍，中间各切点对照原片复核。"
        if index == len(shots) - 1:
            return "保留这一段原有时长和最后的画面，按原片位置收尾。"
        return "这段未检出内部切点。保留连续画面，到本段末再切下一镜。"
    return "按这次取样的先后顺序接画面，实际切点回看原片确认。"


def render_script(target, brief, fact, result, source, duration, fit, author="", *, times=None, groups=None):
    count = len(source)
    starts = [g[0] for g in groups] if groups else times
    timing = shot_timing(duration, count, starts)
    screen = bool(result.get("screen_steps"))
    shots = (tutorial_plan.compose(result["screen_steps"], timing, source, target, brief)
             if screen else _filming_plan(target, target + " " + fact, result, source, timing))
    seconds = _duration_text(timing[-1][1])
    setup = ("用演示账号录屏，隐藏通知和私人资料。先录一遍完整操作，再按下方时间点配音。"
             if screen else result["setup"])
    if not screen and (not _aligned(setup, " ".join(o for o, _ in source), fact) or len(setup) > 90):
        setup = f"准备自家的{target}，先对齐首帧的视角、主体大小和背景，再按下列顺序摆位。"
    route = []
    for shot in shots:
        beat = "打字实录" if re.search("打字|敲击|持续输入", shot["name"]) else shot["name"]
        if not route or route[-1] != beat:
            route.append(beat)
    if len(route) > 5:
        route = [route[i] for i in (0, 1, len(route)//2, -2, -1)]
    intro = " → ".join(route)
    visual = (f"自动检测到 {sum(len(g) - 1 for g in groups)} 个画面段，按原顺序编为 {count} 组。"
              "切点为估计值，时间标记指向实际抽帧。" if groups else
              "按实际取样时间分段，段落起止不代表原片切点。")
    audio = ("有时间字幕的段落保留原意，未覆盖处留现场声。" if result.get("transcript") else
             "未取得分时字幕，口播只依据画面和产品资料拟写。")
    original = result.get("source_duration", duration)
    product = f"本片实拍{target}。{brief or '只换成自家实物与出镜人。原片的品牌、参数和未确认的功能不沿用。'}"
    if screen:
        visual = f"按讲解停顿与画面切点编为 {count} 组。每组标出原片取样时间，组间不一定需要切画面。"
        product = f"录制{target}的实际操作。{brief or '示例内容换成自己的素材，涉及其他应用时保留工具切换过程。'}"
    if result.get("local_asr"):
        audio = "依据本机语音识别分段改写，专名和按钮请对照原片复核。"
    if result.get("silent_screen"):
        audio = "未取得可用转写，以下为录屏草稿，原片讲解待核对。"
        visual = "按画面取样分组，无法从静态画面确认操作先后。"
    if original > duration:
        visual += f"已略去 {seconds} 秒后的平台尾卡。"
    plan = [f"**{target} · {seconds} 秒 · {count} 镜拍摄脚本**", "", intro, "",
            "### 拍摄方案", "",
            f"- **参考来源** {author + ' · ' if author else ''}原片 {original:.2f} 秒。{fit}。",
            f"- **时间对照** {visual}",
            f"- **现场准备** {setup}",
            f"- **产品替换** {product}",
            f"- **口播与声音** {audio}口播、屏幕字幕和收音说明均供本次拍摄使用。", "",
            "### 逐镜拍摄", ""]
    for pos, (item, (observation, citation)) in enumerate(zip(shots, source)):
        voice = f"「{item['line']}」" if item["line"] else ("停顿，留出看清画面的时间" if screen else "留现场声")
        if result.get("silent_screen"):
            voice = "待核对原声"
        plan.extend([
            f"#### 镜 {pos+1:02d} · {_duration_text(item['start'])}–{_duration_text(item['end'])} 秒 · {item['name']}",
            "", f"- **原片参考** {observation} {citation}",
        ])
        if item["gist"]:
            plan.append(f"- **原片字幕大意** {item['gist']} [TK:transcript]")
        plan.extend([
            f"- **机位与动作** {item['action']}",
            f"- **口播** {voice}",
            f"- **屏幕字幕** {item['caption']}",
            f"- **声音** {item['sound']}",
            f"- **剪辑要点** {tutorial_plan.edit_note(groups[pos], pos == count - 1) if screen and groups else _edit_notes(pos, groups, shots)}", "",
        ])
    lines = []
    for item in shots:
        line = item["line"] or ("（停顿）" if screen else "（留现场声）")
        if not lines or line != lines[-1]:
            lines.append(line)
    if result.get("silent_screen"):
        lines = ["未取得可用的分时转写，暂不生成连贯口播。"]
    checks = ([f"- **画面对照** 对齐每一步的操作区与结果，录屏成片约 {seconds} 秒。",
               "- **产品核对** 用当前版本实录，确认入口、按钮与口播一致，遮住账号、文件名和私人消息。"]
              if screen else [f"- **画面对照** 按镜号对齐原片和实拍画面。核对首尾构图、手势和景别，成片约 {seconds} 秒。",
                              "- **产品核对** 逐条核对自家实物与台词。只使用自己拍摄的画面、录音和已确认的产品信息。"])
    plan.extend(["### 连贯口播", "", " ".join(lines), "",
                 "### 开拍与交片检查", "",
                 *checks,
                 "- **字幕核对** 竖屏预览，检查字幕是否遮住操作位置，按时间轴核对字幕与动作。"])
    notes = tutorial_plan.optional_notes(source) if screen else _optional_notes(source)
    if notes:
        plan.extend(["", "### 可选优化", ""])
        for number, note in notes:
            plan.extend([f"> **镜 {number:02d}** {note}", ""])
    return "\n".join(plan).rstrip()
