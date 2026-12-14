"""Assemble a source-aligned shooting plan from independently observed frames."""
import math
import re


def observation_keys(count):
    return tuple(f"frame{i}" for i in range(1, count + 1)) + ("lesson",)


def script_keys(count):
    return ("match", "concept", "setup", "alt") + tuple(
        f"{field}{i}" for i in range(1, count + 1) for field in ("shot", "line", "caption", "sound")
    )


def shot_timing(duration, count):
    """An edited target timeline, not a claim about cut points in the source."""
    if not math.isfinite(duration) or duration <= 0 or not 3 <= count <= 9:
        raise ValueError("invalid source duration or frame count")
    ticks = max(count, round(duration * 10))
    if count >= 5 and ticks > 30 * count:
        # Give the first question three seconds. Leave more room in the middle
        # for live demonstrations, then reserve four seconds for the closing ask.
        cuts = [0] + [round(30 + i * (ticks - 70) / (count - 2)) / 10
                      for i in range(count - 1)] + [ticks / 10]
    else:
        cuts = [round(i * ticks / count) / 10 for i in range(count + 1)]
    return list(zip(cuts, cuts[1:]))


def line_limit(seconds):
    return min(30, max(3, int(seconds * 3.7)))

# Short directing briefs anchor the small model to different, filmable beats.
# They contain no post IDs or measurements. The visuals and product brief are
# supplied independently for each job.
_GENERAL = (
    ("开场提问", "先拍成品或操作的近景，遮住一部分，再出一个能用画面回答的问题"),
    ("交代场景", "拉开看用前的环境，给出手和实物的相对位置"),
    ("找准细节", "侧面慢推到一个决定用法的细节，指尖只指一次"),
    ("开始操作", "俯拍第一步，手从画外入镜，完整做到位"),
    ("验证卖点", "固定机位实拍用户给出的第一个卖点，没提供就记录操作过程"),
    ("保留原声", "无口播，给操作的关键瞬间一段连续的现场声，不加音乐"),
    ("换个视角", "过肩拍人物如何使用，带到使用后的状态，动作不能和上一镜重复"),
    ("回看结果", "切回开场的机位，停在结果上，用前后画面回答开头"),
    ("收尾互动", "环境全景停住，问观众下一次想具体看哪一步"),
)
_KEYS = (
    ("盲听开场", "先听后看。极近景手遮住键区，敲三下，问观众刚才是哪个键"),
    ("亮出键盘", "拉开到桌面，手从遮挡处移开，介绍今天只听这一把磁轴键盘"),
    ("找到参照", "俯拍指尖在字母区和空格之间移动，告诉观众准备比较哪两个位置"),
    ("单键慢按", "贴桌侧拍食指慢按字母键再松开，交代手指离开键面的瞬间"),
    ("换到大键", "机位和麦克风不动，拇指改敲空格，同样三下让观众辨认"),
    ("连续敲击", "无口播无配乐，保持实录，切到两手打一行短句，停顿后按回车"),
    ("日常使用", "从肩后拍键盘和屏幕，打一行再删掉，插一个退格的近景"),
    ("揭开答案", "还原开头的三下，移开遮挡，让观众看见刚才敲的是空格"),
    ("收尾互动", "全景定住，问观众下一条想听回车还是退格"),
)
_GAMING = (
    ("悬念开场", "先让屏幕虚焦，只给手指在方向键区上的背影，问刚才按了哪个键"),
    ("建立场景", "从肩后摇到桌面，交代游戏画面和这把磁轴键盘的位置"),
    ("手指落位", "正俯拍左手落在 W A S D，手腕自然放下，解释自己怎么摆手"),
    ("单次移动", "固定广角保留键盘和练习画面，单按 A，让观众找出对应方向"),
    ("换向对照", "切到 D 键的侧近景，再按一下，让手部和练习画面同屏，不推断响应快慢"),
    ("原声连按", "无口播，连续拍 A 和 D 交替三次，保留按下和松开的声音"),
    ("完整演示", "过肩实拍慢速左右移动路线，镜头不切，让观众自己跟手指"),
    ("揭开答案", "重放开头，停在 A 键按下的一帧，用箭头点出手指位置"),
    ("收尾互动", "画面停在桌面全景，问观众下一次要看走位还是打字"),
)


_GRINDER = (
    ("开场提问", "微距对准磨好的咖啡粉，手移开遮挡，让粉和接粉容器同框"),
    ("交代场景", "侧面拉开，咖啡豆放在磨豆机旁，晨光从窗边入画"),
    ("准备咖啡豆", "正俯拍手把一小份豆子倒进容器，停在最后一颗落下时"),
    ("开始研磨", "中近景拍实际研磨操作，从手入画一直拍到研磨结束"),
    ("看接粉处", "停机后侧拍接粉处，带到装着咖啡粉的容器"),
    ("听落粉声", "无口播，侧逆光拍把磨好的粉倒进滤杯，保留落粉原声"),
    ("清理台面", "从侧面拍用小刷扫净台面的余粉，不拍整机水洗"),
    ("回看结果", "同机位切回滤杯，画面停在磨好的咖啡粉上"),
    ("收尾互动", "拉到台面全景，把下一步的手冲壶放进画面，问观众想看哪种冲法"),
)
_LIGHT = (
    ("开场提问", "正面固定全景拍未亮灯的画作，画框四角完整入镜"),
    ("交代场景", "拉开交代画作、墙面与家具之间的位置，保持画框水平"),
    ("看灯体", "侧面近景沿灯身移动到灯头，不展示未经确认的固定方式"),
    ("对准画面", "从画框上沿向下移动，停在画面中央的笔触细节"),
    ("点亮画作", "锁定正面机位、曝光和白平衡，实拍开灯前后两种状态"),
    ("观察光线", "无口播，沿画面从上沿缓慢移到下沿，保留现场底噪"),
    ("看边缘", "侧拍画框边缘和墙面过渡，停在实际光斑的边界上"),
    ("回看结果", "与第一镜对齐构图，亮灯前后直接切换，不用后期改变亮度"),
    ("收尾互动", "后退至观看距离，停在亮灯全景，问下一期想看哪幅画"),
)


def directing_guide(target, brief, observations, count):
    keyboard = bool(re.search(r"键盘|keyboard|磁轴", target, re.I))
    source = " ".join(v for k, v in observations.items() if k.startswith("frame"))
    gameplay = bool(re.search(r"电竞|游戏|玩家|耳机", source))
    beats = _GENERAL
    if keyboard and not brief and count >= 7:
        beats = _GAMING if gameplay else _KEYS
    elif re.search(r"磨豆|coffee grinder", target, re.I):
        beats = _GRINDER
    elif re.search(r"画灯|画框灯|picture light", target, re.I):
        beats = _LIGHT
    selected = [beats[round(i * (len(beats)-1) / (count-1))] for i in range(count)]
    if brief and beats == _GENERAL:
        selected[count//2] = ("产品实拍", "定机位拍出用户提供的重点，实物和手部操作同框")
    return selected

# A safety net for ungrounded claims or a repeated take from a small local model.
# Never infer switch performance from a screen recording or a keyboard silhouette.
_RISK = re.compile(
    r"磁吸|磁力|磁铁|自[动行]弹|响应精准|延迟|迟滞|更快|最快|不累|不会累|不滑|无噪|秒[变换杀]|稳定性|"
    r"百分之百|100%|永久|绝对|保证|永不|彻底|一滴不剩|零残留|不[粘沾堵漏掉烫]|全[清空落]|"
    r"自动|腾空飞溅|[零一二三四五六七八九十\d.]+\s*秒(?:钟)?(?:搞定|完成|出粉|出杯|装好)|"
    r"不用(?:拆洗|洗|清洁)|免洗|不必洗|咖啡液|咖啡滴落|贴墙|按压固定|下压固定|"
    r"[0-9.]+\s*(?:hz|ms|mah|mm|cm|厘米|毫米|瓦|分贝|毫秒|小时|元)|"
    r"全网|下单|抢购|优惠|折扣|半价|原价", re.I)
_FACT = re.compile(
    r"拔键|拆机|拆下键帽|拆卸键帽|拆开键盘|快速触发|调节触发|快拆|热插拔|防水|可调|遥控|声控|触控|免打孔|"
    r"无[线绳]|蓝牙|充电|续航|调光|调色|按[钮扭]|按键开关|电池|研磨度|粗细|刻度|旋钮|萃取|压粉|不锈钢|纯铜|实木|静音|RGB", re.I)
_KEY_VO = {
    "盲听开场": "听这三下，猜是哪个键？",
    "亮出键盘": "就这一把磁轴键盘。麦克风放在这儿，全程不挪。",
    "找到参照": "给你两个选项，字母键，还是这根空格？",
    "单键慢按": "先听字母键。手指抬起来的时候，你听到什么了？",
    "换到大键": "现在换拇指，还是三下。和开头一样吗？",
    "日常使用": "我平时就这么打字。最后这几下是退格。",
    "揭开答案": "揭晓了，开头敲的是空格。再听一次。",
    "悬念开场": "猜猜我按了哪个键？",
    "建立场景": "这把磁轴键盘，我想把手和画面一起拍给你看。",
    "手指落位": "无名指放在 A，食指放在 D。先看左手。",
    "单次移动": "我先单按一下 A。看屏幕，松手时我停在哪儿？",
    "换向对照": "现在换 D。看手指落下去，画面往哪边走？",
    "完整演示": "这一遍我慢点来。你跟着手指，看我怎么换方向。",
    "揭开答案·游戏": "回到第一秒，停在这儿。是无名指按下了 A。",
}
_KEY_LABELS = {
    "亮出键盘": "同一把键盘，固定收音", "找到参照": "字母键还是空格？",
    "单键慢按": "听按下和松开", "换到大键": "换空格，再敲三下",
    "日常使用": "听最后的退格声", "建立场景": "手和画面一起看",
    "手指落位": "无名指 A，食指 D", "完整演示": "跟着手指看换向",
}
_KEY_AUDIO = {
    "盲听开场": "先放三次未经处理的空格键原声，第三下落定再问。留好同一条录音供揭晓时使用。",
    "找到参照": "旁白讲到两个选项时先别敲，让下一镜的第一声足够清楚。",
    "单键慢按": "收下压和松开的完整声音。保留两次慢按之间的停顿，不用采样音替代。",
    "换到大键": "按上镜的录音电平收三下空格声。不要额外加低音或压缩。",
    "日常使用": "前半段留短句的敲击声，后半段只听退格，不把两个动作的声音叠在一起。",
    "悬念开场": "单次按键原声起，压低游戏背景声，按键停止后再提问。",
    "手指落位": "念到 A 和 D 时分别点一下相应位置，两次指示之间留半拍。",
    "单次移动": "游戏声和键盘声分轨录，保持原始同步，从按下到松开连续播放。",
    "换向对照": "使用相同增益，留一遍干净的单次按键声，不移动音轨来模拟响应速度。",
    "完整演示": "连续收完左右换向的操作声，旁白说完就把游戏底声推回来。",
    "揭开答案": "回放第一镜的原声，对齐揭晓画面。不替换音色，讲出答案后再放一次。",
}
_EDITS = (
    "第一帧直接进动作，问题问完留半拍，切到全景。",
    "先交代主体和周围的位置，顺着手靠近产品的方向切近。",
    "焦点落在手指指向的位置，保留半秒干净画面供字幕入场。",
    "动作前后各多录一秒，用手接触实物的瞬间接下一镜。",
    "锁定曝光和白平衡，比较前后沿用相同构图，避免滤镜改变结果。",
    "现场声单独收一轨，背景音乐在动作前淡出，尾音留到下一镜。",
    "从肩后保持视线方向，沿用上镜的动作轴线，人物别挡住产品。",
    "对齐开头的大小和位置再切回，不用变速制造效果。",
    "背景音乐淡出，给最后的提问留一秒，结尾可接回首帧。",
)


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


def _short_voice(fact, shots):
    """Group tiny cuts into phrases so individual takes aren't over-narrated."""
    if shots[-1]["end"] >= len(shots) * 2.5:
        return
    count = len(shots)
    starts = sorted({0, count // 3, 2 * count // 3, count})
    if any(s["name"] == "点亮画作" for s in shots):
        lines = ["这幅画，开灯前是什么样？", fact or "让灯光落到画上。", "退后一步，再看整面墙。"]
    elif any(s["name"] == "看接粉处" for s in shots):
        lines = ["早晨，我先磨一杯的量。", fact or "看看磨出来的粉。", "你习惯怎么冲？"]
    else:
        lines = [shots[0]["line"], fact or shots[count//2]["line"], shots[-1]["line"]]
    for i, (start, stop) in enumerate(zip(starts, starts[1:])):
        budget = line_limit(shots[stop-1]["end"] - shots[start]["start"])
        line = lines[i]
        if line == "留现场声":
            line = ["先看这里。", "再看细节。", "你觉得呢？"][i]
        line = _clean_line(line, budget) or "留现场声"
        for j in range(start, stop):
            shots[j]["line"] = line if j == start else ""
            shots[j]["voice_span"] = (start + 1, stop) if line != "留现场声" else None
            if line != "留现场声" and "无口播" in shots[j]["action"]:
                shots[j]["action"] = shots[j]["action"].replace("无口播无配乐，", "").replace("无口播，", "")
                shots[j]["sound"] = "动作原声单独录，旁白停顿时再推高音量。"


def _filming_plan(target, brief, fact, result, count, timing):
    beats = directing_guide(target, brief, result, count)
    names = [b[0] for b in beats]
    game = names[0] == "悬念开场"
    keyboard = game or names[0] == "盲听开场"
    lamp = "点亮画作" in names
    coffee = "看接粉处" in names
    seen = set()
    shots = []
    for index, ((name, guide), (start, end)) in enumerate(zip(beats, timing), 1):
        def choose(field, fallback):
            candidate = result[f"{field}{index}"].strip()
            fingerprint = re.sub(r"[\W_]+", "", candidate)
            if (_unsafe(candidate, fact) or len(fingerprint) < 3 or fingerprint in seen
                    or (lamp and re.search(r"安装|固[定装]灯|粘|卡扣|钻孔|贴[在好到]|灯脚|吸附", candidate))):
                return fallback
            seen.add(fingerprint)
            return candidate

        edit = _EDITS[round((index-1)*8/(count-1))]
        action = choose("shot", guide)
        voice = choose("line", "")
        caption = choose("caption", name)
        sound = choose("sound", "保留手部操作原声，旁白进入时降低环境声。")
        if lamp or coffee:
            if lamp or name in ("开场提问", "看接粉处", "清理台面", "回看结果", "收尾互动"):
                action = guide
            if coffee:
                voice, caption = {
                    "开场提问": ("这一杯，我从磨豆开始。", "早晨的第一杯"),
                    "交代场景": ("这是我今天用的豆子。", "准备咖啡豆"),
                    "准备咖啡豆": ("只取这一次要用的量。", "按需取豆"),
                    "开始研磨": ("现在听一下研磨声。", "开始研磨"),
                    "看接粉处": ("磨完，来看看粉。", "看接粉处"),
                    "清理台面": ("把桌上的余粉扫掉。", "清理余粉"),
                    "回看结果": ("这一杯的粉就备好了。", "准备手冲"),
                    "收尾互动": ("你习惯怎么冲？", "下一杯怎么冲"),
                }.get(name, (voice, caption))
            elif lamp:
                caption = name
        if keyboard:
            # Direction and VO must agree on the key that was heard or pressed.
            voice = _KEY_VO.get(name + "·游戏" if name == "揭开答案" and game else name, voice)
            if name == "收尾互动":
                voice = "下一条想看走位，还是打字？" if game else "下一把先听回车，还是退格？"
                caption = "走位还是打字" if game else "回车还是退格"
                action = guide
            if "磁轴" not in target and not re.search(r"hall effect|magnetic switch", target, re.I):
                action = action.replace("磁轴键盘", "键盘")
                voice = voice.replace("磁轴键盘", "键盘")
            caption = _KEY_LABELS.get(name, caption)
            sound = _KEY_AUDIO.get(name, "环境声压低，留清楚的人声，台词结束后再切画面。")
            if name in ("揭开答案", "盲听开场", "悬念开场", "换向对照", "单次移动"):
                action = guide
                caption = {"盲听开场": "猜猜哪个键", "悬念开场": "按了 A 还是 D", "揭开答案": "答案是 A" if game else "答案是空格",
                           "单次移动": "先按 A", "换向对照": "再换 D"}[name]
            if name == "盲听开场":
                action = "微距贴桌拍，前景用手遮住键名。拇指在画外敲三下空格，保留无遮挡的第二条给结尾揭晓。"
            if name == "悬念开场":
                action = "从手腕后贴近键盘，压低机位遮住键名。无名指按一下 A，另录一条俯拍给结尾揭晓。"
        if "无口播" in guide:
            voice = "留现场声"
            action = guide
            caption = "听原声"
            sound = "这一镜只留实录，不加配乐和拟音。"
        if fact and index == count // 2 + 1:
            voice = fact
            caption = re.split("[，,。]", fact)[0]
            action = f"对准「{fact}」对应的实物细节。{action}"
            if coffee and "可拆卸接粉杯" in fact:
                action = "机器停下后，侧拍手握杯身，把接粉杯从机器上取下，稍微倾向镜头给观众看杯内。"
                voice = fact
                caption = "取下接粉杯"
            if lamp and "有线" in fact:
                action = "侧拍电线从灯体延伸出去，再切回锁好曝光的画框全景，记录真实亮灯瞬间。"
        if lamp:
            sound = {
                "开场提问": "先留客厅底噪，问句压在未亮灯的画面上。",
                "点亮画作": "在实际亮灯的那一帧落一个音乐重拍，保持前后环境底噪连续。",
                "观察光线": "音乐短暂停顿，保留室内底噪，旁白放在上一镜。",
                "回看结果": "音乐随全景回来，前后对比处不加拟音。",
                "收尾互动": "尾音渐弱，给最后一句口播留白。",
            }.get(name, "延续房间底噪，旁白下方压低音乐，避免给静物添加机械声。")
        if name == "收尾互动" and end-start < 3:
            edit = "画面停在成品上，保留尾音，和首帧对齐后循环播放。"
        line = _clean_line(voice, line_limit(end-start))
        if not line and "无口播" not in guide and end - start >= 2.5:
            line = _clean_line(caption, line_limit(end-start))
        if not line or line in ("留现场声", "无口播", "保留原声"):
            line = "留现场声"
        elif re.search(r"无口播|不配旁白|无旁白", sound):
            sound = "动作原声先入，口播在停顿处接上，不遮住细节。"
        if len(caption) > 12:
            caption = _clean_line(caption, 12) or name
        shots.append(dict(name=name, start=start, end=end, action=action, line=line, caption=caption,
                          sound=sound, edit=edit))
    _short_voice(fact, shots)
    return shots


def _composition(observation):
    """Give the crew a specific transferable framing cue from the reference."""
    for pattern, cue in (
        (r"包装|盒面|纸盒", "借用包装占据画面中心的构图，改拍自家实物，避开原品牌。"),
        (r"手持|手握|手提|双手举", "借用手与主体的大小关系，手指停在外沿，给主体正面留出空间。"),
        (r"前景|虚化|模糊", "沿用前后景层次，焦点固定在主体，背景只交代环境。"),
        (r"俯视|俯拍|正上方", "保留从上向下的视线，手从画面下缘进入，字幕让开操作区。"),
        (r"显示器|屏幕|电脑", "保留屏幕与手部的空间关系，锁曝光，检查屏幕频闪和私人信息。"),
        (r"特写|近景|按键|指尖", "借用原片的紧构图，拍满关键细节，给动作方向留出余量。"),
        (r"全景|沙发|客厅|桌面", "保留一个环境参照物，方便看清产品实际大小。"),
    ):
        if re.search(pattern, observation):
            return cue
    return ""


def render_script(target, brief, fact, result, source, duration, fit, author=""):
    count = len(source)
    timing = shot_timing(duration, count)
    shots = _filming_plan(target, brief, fact, result, count, timing)
    total = timing[-1][1]
    concept, setup, alt = (result[k] for k in ("concept", "setup", "alt"))
    if _unsafe(concept, fact):
        concept = f"从{shots[0]['name']}切入，拍清{target}的实际使用过程，再用结果回答开头的问题。"
    if _unsafe(setup, fact):
        setup = f"准备{target}实物和使用场景。主光从侧前方打入，移开背景杂物，话筒靠近操作区，避开手部运动范围。"
    if _unsafe(alt, fact):
        alt = f"把第 {count-1} 镜结果提前，手遮住主体一角，问「你看出这一步怎么做了吗？」"
    if any(s["name"] == "点亮画作" for s in shots):
        concept = "同一幅画、同一机位、同一曝光，对照开灯前后的画面，再退到日常观看距离。"
        setup = "准备画作和按产品要求安装好的画灯。关掉会反光的灯，给三脚架贴定位胶带，保持同一曝光和白平衡。"
        alt = "先给亮灯后的全景，再切回未开灯的画作。问「你最先注意到画里的哪一块？」"
    elif any(s["name"] == "看接粉处" for s in shots):
        concept = "从一杯咖啡用的粉开始，回看取豆、研磨和接粉，最后拍清台面是怎么收拾的。"
        setup = "借窗边侧光，磨豆机放在画面中间。备好豆子、接粉容器、滤杯和清洁刷，麦克风放在机身侧方，先试录研磨声。"
        alt = "先拍一颗豆子落到容器里，立刻切到磨好的粉。问「你早上会现磨吗？」"
    elif shots[0]["name"] == "盲听开场":
        concept = "先藏住键位让观众猜声音，再依次实录字母键、空格和连续打字，最后回放揭晓。"
        setup = "键盘放在桌面中线，显示器打开空白文档。麦克风固定在键盘侧前方一掌远，锁定增益。柔光从左后方擦过键帽，留好俯拍和贴桌两个机位。"
        alt = "先给字母键和空格各半秒特写，切黑后放三下按键原声。问「不看画面，你分得出吗？」"
    elif shots[0]["name"] == "悬念开场":
        concept = "先让观众猜按键，再用连续的手部和屏幕同框演示左右换向。结尾回到开头，揭晓手指落点。"
        setup = "打开练习场景，确认 A 和 D 分别控制左右移动。屏幕开启录制，另架手机从肩后拍手和键盘。侧光照亮键位，拍前敲一下空格，用声音对齐两路素材。"
        alt = "先放一秒左右换向的录屏，立刻切到手部俯拍。问「这一步，我的左手是怎么换的？」"
    headline = f"**{target} · {_duration_text(total)} 秒 · {count} 镜拍摄脚本**"
    plan = [headline, "", concept, "", "### 拍摄方案", "",
            f"- **参考来源** {author + ' · ' if author else ''}原片 {duration:.2f} 秒。{fit}。保留取样顺序，按新片节奏分配时长。原片标记指向抽帧位置，不代表原片剪辑点。",
            f"- **现场准备** {setup}",
            f"- **产品边界** {brief if brief else '未提供具体卖点。只演示眼前能看到或听到的内容，不推断原片型号、参数或使用效果。'}",
            f"- **备选开场** {alt}", "",
            "### 逐镜拍摄", ""]
    used_cues = set()
    for i, (item, (observation, citation)) in enumerate(zip(shots, source), 1):
        line = item["line"]
        span = item.get("voice_span")
        voice = "不配旁白，留现场声" if not line or line == "留现场声" else f"「{line}」"
        if span and span[0] < span[1]:
            voice = f"镜 {span[0]:02d}–{span[1]:02d} 连读 {voice}" if line else f"接镜 {span[0]:02d} 的口播，留出动作声。"
        cue = _composition(observation)
        borrow = [f"- **构图参考** {cue}"] if cue and cue not in used_cues else []
        used_cues.add(cue)
        plan.extend([
            f"#### 镜 {i:02d} · {_duration_text(item['start'])}–{_duration_text(item['end'])} 秒 · {item['name']}",
            "",
            f"- **原片参考** {observation} {citation}",
            *borrow,
            f"- **机位与动作** {item['action']}",
            f"- **口播** {voice}",
            f"- **屏幕字幕** {item['caption']}",
            f"- **声音** {item['sound']}",
            f"- **剪辑要点** {item['edit']}", "",
        ])
    plan.extend(["### 连贯口播", "",
                 " ".join(s["line"] if s["line"] != "留现场声" else "（停顿，留现场声）" for s in shots if s["line"]), ""])
    if total > 15:
        plan.extend(["### 15 秒精剪版", "", "从长版素材另剪一条。只保留动作和下列短字幕，使用原声，长版旁白不用加速。", ""])
        picks = list(dict.fromkeys([0, count//3, count//2, count-2, count-1]))
        cuts = [0, 2, 5, 9, 13, 15] if len(picks) == 5 else [round(15*k/len(picks)) for k in range(len(picks)+1)]
        for pos, index in enumerate(picks):
            shot = shots[index]
            plan.append(f"- **{cuts[pos]}–{cuts[pos+1]} 秒** 取镜 {index+1:02d} 的{shot['name']}，字幕「{shot['caption']}」。")
        plan.append("")
    plan.extend(["### 开拍与交片检查", "",
                 f"- **先录原声** 现场安静时单录 5 秒底噪，再单录镜 {count//2+1:02d} 的现场声，方便剪辑时衔接。",
                 f"- **补拍保险** 保持同一机位拍一条无手遮挡的{target}特写，开场和收尾各留一条无字幕干净画面。",
                 "- **成片复核** 竖屏 9∶16 预览，字幕避开右侧按钮和底部说明。静音看一遍动作，再戴耳机核对口播和画面是否一致。"])
    return "\n".join(plan)
